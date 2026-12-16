import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.path.dirname(_HERE)
import io
import os
import sys

sys.path.insert(0, _REPO)
# 혼자 돌려도 사람이 쓰는 앱 자료 폴더를 건드리지 않게 - 시험 전용 폴더(H-A13, 12-16)
import tempfile
_test_data = tempfile.TemporaryDirectory()
os.environ["CHUPCHAT_DATA_DIR"] = _test_data.name
import updater

checks = []

# ---- _parse_version ----
checks.append(("v1.2.3 -> (1,2,3)", updater._parse_version("v1.2.3") == (1, 2, 3)))
checks.append(("버전 비교: v1.2.3 < v1.10.0", updater._parse_version("v1.2.3") < updater._parse_version("v1.10.0")))


class FakeResponse:
    def __init__(self, payload_bytes, headers=None):
        self._buf = io.BytesIO(payload_bytes)
        self.headers = headers or {}

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


import json as _json
from version import APP_VERSION


def newer_tag() -> str:
    """지금 앱 버전보다 반드시 높은 태그.

    숫자를 박아두면(예전에는 "v1.0.99"였다) 앱 버전이 그 숫자를 넘어서는 순간
    "업데이트 없음"이 정답이 되어버려서, 검사는 조용히 실패하는데 아무도 모른다.
    실제로 2.0.x가 되면서 그렇게 썩어 있었다.
    """
    major = int(APP_VERSION.split("-")[0].split(".")[0])
    return f"v{major + 1}.0.0"


NEW_TAG = newer_tag()


def make_release_json(tag, assets):
    return _json.dumps({"tag_name": tag, "assets": assets}).encode("utf-8")


orig_urlopen = updater.urllib.request.urlopen

# ---- check_for_update: 우리 저장소 그 태그의 설치 파일 + 해시가 있어야 고른다 (R-06·A20) ----
import hashlib  # noqa: E402

big_payload = b"Z" * (updater.MIN_VALID_PACKAGE_BYTES + 500_000)
BIG_SHA = hashlib.sha256(big_payload).hexdigest()
SETUP_URL = (f"https://github.com/{updater.GITHUB_REPO}/releases/download/"
             f"{NEW_TAG}/{updater.INSTALLER_ASSET_NAME}")


def answer(assets, **extra):
    def fake(req, timeout=None):
        body = {"tag_name": NEW_TAG, "assets": assets}
        body.update(extra)
        return FakeResponse(_json.dumps(body).encode("utf-8"))
    return fake


SETUP = {"name": updater.INSTALLER_ASSET_NAME, "browser_download_url": SETUP_URL,
         "digest": "sha256:" + BIG_SHA.upper()}
ZIP = {"name": updater.ASSET_NAME, "browser_download_url": "https://github.com/x/update.zip"}

updater.urllib.request.urlopen = answer([SETUP, ZIP])
result = updater.check_for_update()
checks.append(("설치 파일을 고르고 해시를 같이 넘긴다",
               result is not None and result["download_url"] == SETUP_URL
               and result.get("kind") == "installer" and result.get("sha256") == BIG_SHA))

updater.urllib.request.urlopen = answer([ZIP])
checks.append(("zip 만 있으면 자동으로 깔지 않는다(사용자 자료를 지우던 길, A20)",
               updater.check_for_update() is None))

updater.urllib.request.urlopen = answer([{k: v for k, v in SETUP.items() if k != "digest"}])
checks.append(("해시가 없는 릴리스는 받지 않는다(R-06)", updater.check_for_update() is None))

updater.urllib.request.urlopen = answer([dict(SETUP, browser_download_url="https://evil.example/FriendChat_Setup.exe")])
checks.append(("우리 저장소 주소가 아니면 받지 않는다", updater.check_for_update() is None))

updater.urllib.request.urlopen = answer([SETUP], prerelease=True)
checks.append(("시험판(prerelease) 표시가 있으면 안 받는다", updater.check_for_update() is None))


# ---- 정식 태그 꼴 vX.Y.Z 만 (H-A22, A-016 1번) ----
def tagged(tag):
    url = (f"https://github.com/{updater.GITHUB_REPO}/releases/download/"
           f"{tag}/{updater.INSTALLER_ASSET_NAME}")
    asset = dict(SETUP, browser_download_url=url)
    return lambda req, timeout=None: FakeResponse(
        _json.dumps({"tag_name": tag, "assets": [asset]}).encode("utf-8"))


_major = int(APP_VERSION.split("-")[0].split(".")[0]) + 1
for bad in (f"v{_major}.0.0.1", f"v{_major}.0.0-beta.1", f"{_major}.0.0", f"test-v{_major}.0.0",
            f"v{_major}.0", f"V{_major}.0.0", f"v{_major}.0.0 ", "v٣.0.0"):
    updater.urllib.request.urlopen = tagged(bad)
    checks.append((f"정식 꼴이 아닌 태그는 안 받는다({bad!r})", updater.check_for_update() is None))
updater.urllib.request.urlopen = tagged(f"v{_major}.10.3")
_ok = updater.check_for_update()
checks.append(("정식 꼴(vX.Y.Z) 태그는 받는다", _ok is not None and _ok["version"] == f"v{_major}.10.3"))

for broken in (b"[]", b'{"tag_name": 5, "assets": []}', b'{"tag_name": "v9.0.0", "assets": "x"}',
               '{"tag_name": "v٢.0.0", "assets": []}'.encode("utf-8")):
    updater.urllib.request.urlopen = lambda req, timeout=None, b=broken: FakeResponse(b)
    try:
        ok = updater.check_for_update() is None
    except Exception:  # noqa: BLE001
        ok = False
    checks.append((f"이상한 응답에도 죽지 않는다({broken[:30]!r})", ok))


# ---- download_update: 해시가 맞아야 남긴다 ----
class FinalResponse(FakeResponse):
    def __init__(self, payload, url, headers=None):
        super().__init__(payload, headers)
        self._url = url

    def geturl(self):
        return self._url


def fake_download(payload, final=SETUP_URL):
    return lambda req, timeout=None: FinalResponse(
        payload, final, headers={"Content-Length": str(len(payload))})


updater.urllib.request.urlopen = fake_download(big_payload)
path = updater.download_update(SETUP_URL, suffix=".exe", sha256=BIG_SHA)
checks.append(("해시가 맞으면 파일이 남고 크기가 같다",
               os.path.exists(path) and os.path.getsize(path) == len(big_payload)))
checks.append(("다운로드 확장자가 .exe 임", path.endswith(".exe")))
os.remove(path)


def refused(**kw):
    try:
        updater.download_update(**kw)
    except ValueError:
        return True
    return False


updater.urllib.request.urlopen = fake_download(big_payload[:-1] + b"Y")
checks.append(("해시가 다르면 버린다", refused(download_url=SETUP_URL, sha256=BIG_SHA)))
checks.append(("해시를 안 주면 받지 않는다", refused(download_url=SETUP_URL)))
checks.append(("https GitHub 주소가 아니면 받지 않는다",
               refused(download_url="http://x/update.exe", sha256=BIG_SHA)))
updater.urllib.request.urlopen = fake_download(big_payload, final="https://evil.example/a.exe")
checks.append(("다른 곳으로 넘겨지면 받지 않는다", refused(download_url=SETUP_URL, sha256=BIG_SHA)))

small = b"tiny"
updater.urllib.request.urlopen = fake_download(small)
checks.append(("패키지 최소 크기(20MB) 미만이면 예외 발생",
               refused(download_url=SETUP_URL, sha256=hashlib.sha256(small).hexdigest())))

updater.urllib.request.urlopen = orig_urlopen

# 설치기가 실패하면 "업데이트 완료"가 아니라 실패 표시로 다시 켠다(A24)
bat = updater.build_installer_batch(r"C:\t\setup.exe", r"C:\t\FriendChat.exe", 1234)
checks.append(("설치기 종료 코드를 기억한다", 'set "INSTALL_EXIT=%errorlevel%"' in bat))
checks.append(("성공(0)일 때만 업데이트 완료 표시로 켠다",
               'if "%INSTALL_EXIT%"=="0"' in bat and updater.UPDATE_FAILED_FLAG in bat
               and updater.POST_UPDATE_FLAG in bat))

print("\n=== 검증 결과 (updater.py onedir 재설계 단위 테스트) ===")
all_ok = True
for name, ok in checks:
    print(f"[{'OK' if ok else 'FAIL'}] {name}")
    all_ok = all_ok and ok
print("전체 통과:", all_ok)

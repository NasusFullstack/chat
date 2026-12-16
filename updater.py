"""GitHub Releases 기반 자동 업데이트.

exe로 빌드되어 실행 중일 때만 의미가 있음 (소스로 실행 중이면 git pull로 갱신하면 되므로
gui_client.py 쪽에서 sys.frozen을 확인해 이 모듈 자체를 안 부름).

--onedir 배포로 바뀌면서(설치 폴더 = exe + _internal 폴더 세트) 업데이트 단위도 파일
하나가 아니라 폴더 전체가 됨. 흐름: check_for_update()로 최신 릴리즈 태그를 확인 ->
있으면 download_update()로 업데이트 패키지(zip)를 임시 파일에 받음 -> Python에서 미리
압축을 풀어둔 뒤 apply_update_and_relaunch()가 배치 스크립트를 하나 띄우고 즉시 종료.
그 배치 스크립트가 (지금 실행 중인 프로세스가 완전히 끝나길 기다렸다가) 설치 폴더를
통째로 백업해두고 새 폴더로 바꿔치기한 뒤 다시 실행함 - 실행 중인 자기 자신의 파일들은
직접 지우거나 덮어쓸 수 없기 때문에 별도 프로세스가 필요함.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from version import APP_VERSION

GITHUB_REPO = "NasusFullstack/chat"
RELEASES_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
# 자동 업데이트는 인스톨러(FriendChat_Setup.exe)를 조용히 실행하는 방식이 기본임.
#
# 왜 zip 통째 교체가 아니라 인스톨러인가 (실측으로 확인한 근본 원인):
# 예전 방식은 설치 폴더를 통째로 move(rename)해서 바꿔치기했는데, 폴더 안 파일이 단
# 하나라도 다른 프로세스에 열려 있으면 move 전체가 "Access is denied"로 실패함. 백신
# 실시간 검사가 DLL 하나만 잡고 있어도 재시도가 전부 실패해서 패치가 영영 안 됐음
# ("설치는 되는데 업데이트만 계속 안 된다"는 증상의 정체). 같은 상황에서도 파일 단위
# 접근은 정상이라, 파일 단위로 처리하는 Inno Setup 인스톨러는 문제없이 성공함.
# 게다가 인스톨러가 zip보다 용량도 작음(압축률이 더 좋음).
INSTALLER_ASSET_NAME = "FriendChat_Setup.exe"
# 예전 zip 자산 이름. 옛 앱(≤2.7.2)이 인스톨러가 없을 때 받던 것 - 새 앱은 쓰지 않는다(A20)
ASSET_NAME = "FriendChat_GUI.zip"
CHECK_TIMEOUT_SEC = 4
DOWNLOAD_TIMEOUT_SEC = 120
# 다운로드가 이 값보다 작으면 잘렸거나(네트워크 오류) 엉뚱한 내용(HTML 오류 페이지 등)을
# 받은 것으로 보고 적용을 포기함 - PySide6를 담은 업데이트 패키지는 보통 수십MB는 나감
MIN_VALID_PACKAGE_BYTES = 20_000_000
# 교체 후 새 exe 파일 자체가 이 값보다 작으면(손상/잘림) 롤백함
MIN_VALID_EXE_BYTES = 1_000_000
# 같은 버전으로의 업데이트 "시도" 자체가 이 횟수만큼 연속되면(그 이후 성공했는지는 이
# 프로세스가 이미 종료돼서 알 수 없음 - apply_update_and_relaunch가 배치 스크립트를
# 띄우고 곧장 sys.exit함) 더 이상 자동으로 재시도하지 않음. 이게 없으면: 이 컴퓨터에서만
# 계속 실패하는 경우(백업/롤백이 뭔가에 막혀 안 되는 등) 매 실행마다 "적용 중입니다"
# 화면만 보이고 앱 자체를 절대 못 켜는 무한 루프에 갇힘 - 실제로 한 사용자가 이걸 겪음.
# 성공하면 다음 실행의 APP_VERSION이 이미 그 버전이라 더 비교할 신버전이 없어져서
# 이 카운터는 자연스럽게 의미가 없어짐(따로 성공을 감지해서 초기화할 필요가 없음)
MAX_UPDATE_ATTEMPTS = 3

# ---- 받은 파일이 진짜인가 (R-06, 12-15) ----
# GitHub 는 릴리스 자산마다 SHA-256 을 계산해 API 에 `digest: "sha256:…"` 로 준다.
# 받은 파일을 그 값과 맞춰 보고, 다르면 버린다. 값이 없는 릴리스는 자동으로 깔지 않는다.
# 받는 주소도 정해 둔다: 우리 저장소의 그 태그 그 이름(https://github.com/…/releases/download/…)
# 이고, 넘겨 가는 곳도 GitHub 파일 서버여야 한다.
_DIGEST_OK = re.compile(r"^sha256:[0-9a-fA-F]{64}$")
# 정식 자동 업데이트는 `vX.Y.Z` 꼴 태그만 받는다(H-A22, A-016 1번, 12-16).
# 정식 릴리스는 모두 이 꼴이다. 이 꼴이 아닌 것(옛 v2.0.x.y, -beta·test 판)은 사람이 직접
# 받는 판이라 저절로 깔지 않는다. `\d` 는 아랍 숫자 같은 글자도 맞으므로 0-9 로만 적는다
_RELEASE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
_DOWNLOAD_HOSTS = {"github.com", "objects.githubusercontent.com",
                   "release-assets.githubusercontent.com"}
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024


def _allowed_download(url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and (parts.hostname or "") in _DOWNLOAD_HOSTS

# 업데이트 직후 자동으로 다시 실행될 때 붙는 인자. 방금 최신 버전으로 갈아탔으므로 새로
# 뜬 앱이 업데이트 확인(네트워크 왕복, 최대 CHECK_TIMEOUT_SEC초)을 또 할 이유가 없음 -
# 이게 없으면 "패치 끝났는데 앱이 늦게 뜨는" 체감 대기가 그만큼 길어짐
POST_UPDATE_FLAG = "--post-update"
# 설치기가 실패로 끝났을 때(UAC 거절·설치 오류) 다시 켜는 표시. 예전에는 실패해도
# "업데이트 완료!"를 띄웠다(A24)
UPDATE_FAILED_FLAG = "--update-failed"


def _update_state_path() -> str:
    # 앱 데이터 폴더(설치 폴더와 같은 자리, 시험에서는 따로 돌릴 수 있다 - A23)
    import app_paths
    return os.path.join(app_paths.data_dir(), "update_attempt_state.json")


def _load_update_state() -> dict:
    path = _update_state_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("attempts", 0), int):
            return data
        return {}
    except (ValueError, OSError, RecursionError):
        return {}


def record_update_attempt(version: str) -> None:
    """실제로 apply_update_and_relaunch를 시도하기 직전에 호출함(성공/실패 여부와 무관하게
    "시도했다"는 사실만 기록 - 이 프로세스는 곧 종료되므로 결과를 알 방법이 없음).
    같은 버전이면 횟수를 올리고, 그 사이 더 새 버전이 나왔으면 그 버전 기준으로 새로 셈"""
    state = _load_update_state()
    if state.get("version") == version:
        state["attempts"] = state.get("attempts", 0) + 1
    else:
        state = {"version": version, "attempts": 1}
    try:
        with open(_update_state_path(), "w", encoding="utf-8") as f:
            json.dump(state, f)
    except OSError:
        pass


def _should_skip_update(version: str) -> bool:
    state = _load_update_state()
    return state.get("version") == version and state.get("attempts", 0) >= MAX_UPDATE_ATTEMPTS


def _parse_version(v: str) -> tuple[int, ...]:
    v = v.strip().lstrip("vV")
    parts = []
    for piece in v.split("."):
        # isdigit 은 '²'·'١' 같은 글자도 참이라 int() 에서 터진다 - 아스키 숫자만(A21)
        digits = "".join(ch for ch in piece if ch.isascii() and ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) or (0,)


def check_for_update() -> dict | None:
    """새 버전이 있으면 {"version": str, "download_url": str}를 반환, 없거나 확인 실패 시 None."""
    try:
        req = urllib.request.Request(
            RELEASES_API_URL,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "FriendChatUpdater"},
        )
        with urllib.request.urlopen(req, timeout=CHECK_TIMEOUT_SEC) as resp:
            data = json.loads(resp.read(2_000_001).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError, RecursionError):
        return None

    # 응답 모양이 이상하면 조용히 넘어간다(A21) - 시작 화면에서 터지면 앱이 안 켜진다
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    latest_tag = data.get("tag_name", "")
    assets = data.get("assets")
    if not isinstance(latest_tag, str) or not latest_tag or not isinstance(assets, list):
        return None
    if not _RELEASE_TAG.fullmatch(latest_tag):
        return None          # 정식 꼴(vX.Y.Z)이 아닌 태그 - 저절로 깔지 않는다(H-A22)
    if _parse_version(latest_tag) <= _parse_version(APP_VERSION):
        return None

    if _should_skip_update(latest_tag):
        return None

    # 인스톨러만 쓴다. 예전 zip 통째 교체는 설치 폴더(= 사용자 자료 폴더)를 .bak 으로 옮겼다가
    # 지워서 대화 기록·설정이 날아갔다(A20) - zip 만 있는 릴리스는 자동으로 깔지 않는다
    expected = (f"https://github.com/{GITHUB_REPO}/releases/download/"
                f"{urllib.parse.quote(latest_tag)}/{INSTALLER_ASSET_NAME}")
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") != INSTALLER_ASSET_NAME:
            continue
        digest = asset.get("digest")
        if asset.get("browser_download_url") != expected:
            return None          # 우리 저장소 그 태그의 파일이 아니다
        if not isinstance(digest, str) or not _DIGEST_OK.match(digest):
            return None          # 맞춰 볼 해시가 없다 - 받지 않는다(R-06)
        return {"version": latest_tag, "download_url": expected, "kind": "installer",
                "sha256": digest[len("sha256:"):].lower()}
    return None


def download_update(download_url: str, progress_cb=None, suffix: str = ".zip",
                    sha256: str = "") -> str:
    """새 버전 패키지를 임시 파일로 내려받고 그 경로를 반환. 크기가 이상하면 예외 발생.

    `sha256` 은 꼭 있어야 한다(R-06). 받은 내용의 해시가 다르면 버리고 예외를 낸다.
    """
    if not re.fullmatch(r"[0-9a-f]{64}", sha256 or ""):
        raise ValueError("맞춰 볼 해시가 없어서 받지 않습니다")
    if not _allowed_download(download_url):
        raise ValueError("허용되지 않은 다운로드 주소입니다")
    fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix="FriendChat_GUI_new_")
    os.close(fd)
    try:
        req = urllib.request.Request(download_url, headers={"User-Agent": "FriendChatUpdater"})
        hasher = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT_SEC) as resp:
            # 넘겨받은(리디렉트) 끝 주소도 GitHub 파일 서버여야 한다
            final_url = resp.geturl() if hasattr(resp, "geturl") else download_url
            if not _allowed_download(final_url or download_url):
                raise ValueError("허용되지 않은 곳으로 넘겨졌습니다")
            total = int(resp.headers.get("Content-Length", 0) or 0)
            read = 0
            with open(tmp_path, "wb") as f:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if read + len(chunk) > MAX_DOWNLOAD_BYTES:
                        raise ValueError("설치 파일이 너무 큽니다")
                    hasher.update(chunk)
                    f.write(chunk)
                    read += len(chunk)
                    if progress_cb is not None:
                        progress_cb(read, total)
        if hasher.hexdigest() != sha256:
            raise ValueError("받은 파일이 GitHub 에 올린 파일과 다릅니다(해시 불일치)")
        actual_size = os.path.getsize(tmp_path)
        if actual_size < MIN_VALID_PACKAGE_BYTES:
            raise ValueError("다운로드된 파일 크기가 비정상적으로 작습니다 (잘렸거나 오류 페이지를 받았을 수 있음)")
        # Content-Length를 서버가 알려준 경우, 실제로 받은 바이트 수가 정확히 일치하는지도
        # 확인함 - 최소 크기 기준만으로는 "충분히 크지만 중간에 끊긴" 다운로드를 못 걸러냄
        if total and actual_size != total:
            raise ValueError(f"다운로드가 중간에 끊겼습니다 (받은 크기 {actual_size} != 예상 크기 {total})")
    except Exception:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise
    return tmp_path


def _write_batch(path: str, script: str) -> None:
    """배치 파일을 UTF-8 BOM으로 저장.

    BOM은 반드시 필요하다. 설치 경로에 한글("춥채팅")이 들어가는데, BOM 없이 저장하면
    cmd가 그 한글을 cp949로 잘못 읽어 경로가 깨진다(실측: '占�' is not recognized).
    대신 cmd는 BOM을 '첫 명령의 일부'로 읽어버려서 첫 줄이 반드시 하나 깨진다 - 그래서
    스크립트 첫 줄은 깨져도 되는 더미로 두고 진짜 명령은 둘째 줄부터 시작한다
    (build_installer_batch 참고).
    """
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(script)


def update_log_path() -> str:
    """업데이트 배치가 진행 상황을 적는 파일.

    이 배치는 창 없이 돌아서 무슨 일이 있었는지 볼 방법이 없다. "패치는 됐는데 앱이
    안 켜진다"를 추측으로 고치다 두 번 헛짚었기 때문에, 어디까지 갔는지 기록을 남긴다.
    """
    return os.path.join(tempfile.gettempdir(), "friendchat_update.log")


def build_installer_batch(installer_path: str, current_exe: str, pid: int,
                          log_path: str = "") -> str:
    """인스톨러 실행 + 앱 재시작을 담당하는 배치 스크립트 내용.

    실제로 돌려보고 검증할 수 있도록 apply_installer_and_relaunch()에서 분리해둠
    (여기 로직이 틀리면 "패치는 됐는데 앱이 안 켜지는" 증상이 나는데, 눈으로 읽어서는
    잘 안 보인다).

    첫 줄이 왜 의미 없는 `@rem`인가:
    파일을 BOM으로 저장하는데(한글 설치 경로 때문에 필수 - _write_batch 참고) cmd가 그
    BOM을 첫 명령의 일부로 읽어버려서 첫 줄은 무조건 하나 깨진다. 그 자리에 `@echo off`를
    두면 echo가 안 꺼져서 이후 모든 명령이 화면에 찍히므로, 깨져도 되는 더미를 앞에 세우고
    `@echo off`는 둘째 줄에 둔다.

    배치 안의 주석을 영어로 쓰는 이유: 스크립트에 비ASCII를 늘리지 않기 위함(왜 이렇게
    돼 있는지에 대한 설명은 이 파이썬 소스에 한글로 남긴다).

    - `start`를 인스톨러 실행에 쓰면 안 된다. `start`는 cmd 내장 명령이라 콘솔이 필요한데
      이 배치는 CREATE_NO_WINDOW로 돌기 때문에 멈춘다. 직접 호출하면 cmd가 원래 끝날
      때까지 기다리므로 `/wait` 없이도 순서가 보장된다.
    - 인스톨러 뒤의 `ping`(대기)은 군더더기가 아니다. 리턴 후에도 파일 잠금 해제가 덜 끝나
      있을 수 있어서, 이걸 지웠더니 "패치는 됐는데 앱이 안 켜지는" 증상이 났다.
    - 지연에 `timeout /t`를 쓰면 안 된다. 콘솔 없는 환경에서 즉시 실패한다.
    """
    log_path = log_path or update_log_path()
    return f"""@rem BOM guard - this line is expected to be eaten by the UTF-8 BOM
@echo off
chcp 65001 >nul
set LOG="{log_path}"
echo [start] %DATE% %TIME%> %LOG%
:wait
tasklist /fi "PID eq {pid}" 2>nul | find "{pid}" >nul
if not errorlevel 1 (
    ping -n 2 127.0.0.1 >nul
    goto wait
)
echo [app closed] %TIME%>> %LOG%

rem Run the installer directly (no "start"): cmd waits for it to finish.
"{installer_path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
set "INSTALL_EXIT=%errorlevel%"
echo [installer done] exit=%INSTALL_EXIT% %TIME%>> %LOG%

rem Settle time: the installer can return before file locks are released.
ping -n 4 127.0.0.1 >nul

rem Relaunch, retrying until the exe is in place.
set RETRY=0
:launch
if exist "{current_exe}" goto doLaunch
set /a RETRY+=1
echo [waiting for exe] try=%RETRY% %TIME%>> %LOG%
if %RETRY% LSS 10 (
    ping -n 3 127.0.0.1 >nul
    goto launch
)
echo [FAILED] exe never appeared: {current_exe}>> %LOG%
goto launched

:doLaunch
echo [launching] {current_exe}>> %LOG%
if "%INSTALL_EXIT%"=="0" (
    start "" "{current_exe}" {POST_UPDATE_FLAG}
) else (
    start "" "{current_exe}" {UPDATE_FAILED_FLAG}
)
echo [launched] errorlevel=%errorlevel% %TIME%>> %LOG%

:launched
del "{installer_path}" >nul 2>nul
del "%~f0"
"""


def apply_installer_and_relaunch(installer_path: str):
    """받아둔 인스톨러를 조용히 실행해서 업데이트하고 앱을 다시 띄움.

    폴더 통째 move 방식과 달리 Inno Setup은 파일 단위로 처리하므로, 백신이 특정 파일을
    잠시 잡고 있어도 정상적으로 덮어쓸 수 있음(그게 "설치는 되는데 패치는 안 되던" 문제의
    해법). 인스톨러는 PrivilegesRequired=lowest로 만들어져 있어 UAC 창도 안 뜸.

    현재 프로세스가 살아있는 동안에는 자기 자신의 파일을 덮어쓸 수 없으므로, 여기서도
    "PID가 끝나길 기다렸다가 실행하는 배치"를 쓴다(기존 방식과 동일한 검증된 패턴).
    """
    bat_fd, bat_path = tempfile.mkstemp(suffix=".bat", prefix="friendchat_setup_")
    os.close(bat_fd)
    script = build_installer_batch(installer_path, sys.executable, os.getpid())
    _write_batch(bat_path, script)
    subprocess.Popen(["cmd.exe", "/c", bat_path], creationflags=subprocess.CREATE_NO_WINDOW)
    sys.exit(0)


# apply_update_and_relaunch(zip 통째 교체)는 지웠다(A20, 12-15). 설치 폴더를 .bak 으로 옮긴 뒤
# 새 폴더를 넣고 .bak 을 지웠는데, 설치 폴더가 곧 사용자 자료 폴더(app_paths.data_dir)라서
# 대화 기록·설정·프로필 표가 같이 지워졌다. 업데이트는 인스톨러(apply_installer_and_relaunch)만 쓴다.

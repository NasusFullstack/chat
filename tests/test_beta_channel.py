"""테스트(베타) 버전이 정식 버전과 확실히 갈라져 있는가.

왜 이 검사가 필요한가: v2.1.0이 실행 즉시 죽는 상태로 **정식 배포**돼서 모든 사용자의
앱이 안 켜졌다. 그 뒤로 "정식에 바로 올리지 말고 테스트 버전을 먼저 돌린다"는 규칙이
생겼는데, 그 분리가 실제로 되어 있지 않으면 규칙만 있고 안전장치는 없는 셈이 된다.

여기서 확인하는 것:
1. 정식 배포 워크플로가 베타 태그를 물지 않는가 (물면 테스트 버전이 정식으로 나간다)
2. 베타 릴리즈는 prerelease로 올라가는가 (정식 사용자의 자동 업데이트는 prerelease를
   보지 못한다 - GitHub의 /releases/latest가 원래 그렇다)
3. 베타는 설치 파일을 만들지 않는가 (설치된 정식 버전을 건드릴 일이 없어야 한다)
4. 앱이 스스로 베타인 걸 알고, 제목/중복실행 자리/자동 업데이트를 다르게 처리하는가
"""
import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.path.dirname(_HERE)

_os.environ["QT_QPA_PLATFORM"] = "offscreen"
_sys.path.insert(0, _REPO)
_sys.path.insert(0, _HERE)

import importlib
import io

checks = []


def check(name, ok, detail=""):
    checks.append((name, ok, detail))


def read(rel):
    with io.open(_os.path.join(_REPO, rel), encoding="utf-8") as fp:
        return fp.read()


# ---------- 0) 워크플로 파일이 **읽히는가** ----------
# GitHub 은 워크플로 파일을 못 읽으면 **0초 만에 실패**하고 아무 단계도 안 돈다.
# 실제로 겪었다(2026-10-01): run 블록 안에 여러 줄 셸 문자열을 쓰면서 줄 머리를 0열에
# 뒀더니 YAML 이 그걸 새 키로 읽었고, v2.6.7 릴리즈가 통째로 안 나갔다. 태그를 민 뒤에야
# 알았다. 여기서 먼저 걸러낸다
import glob  # noqa: E402

try:
    import yaml
except ImportError:
    yaml = None

if yaml is None:
    check("워크플로 YAML 검사 (pyyaml 없음 - 건너뜀)", True)
else:
    for path in sorted(glob.glob(_os.path.join(_REPO, ".github", "workflows", "*.yml"))):
        name = _os.path.basename(path)
        try:
            loaded = yaml.safe_load(io.open(path, encoding="utf-8"))
            ok, why = isinstance(loaded, dict) and "jobs" in loaded, ""
            if not ok:
                why = "jobs 가 없다"
        except Exception as error:
            ok, why = False, str(error).splitlines()[0]
        check(f"{name} 을 읽을 수 있다", ok, why)


# ---------- 1~3) 배포 설정 ----------
stable = read(".github/workflows/release.yml")
beta = read(".github/workflows/release-beta.yml")

check("정식 배포가 베타 태그를 걸러낸다", "'!v*-beta*'" in stable,
      "release.yml에서 베타 태그를 제외해야 테스트 버전이 정식으로 안 나간다")
check("베타 워크플로는 베타 태그에서만 돈다", "'v*-beta*'" in beta)
check("베타는 prerelease로 올린다(자동 업데이트에 안 잡히게)", "--prerelease" in beta)
check("베타는 설치 파일을 만들지 않는다(정식 설치를 안 건드림)",
      "installer.iss" not in beta and "Inno" not in beta)
check("베타 실행 파일 이름이 정식과 다르다", "FriendChat_GUI_Beta" in beta)
check("정식은 예전처럼 설치 파일과 zip을 함께 올린다",
      "FriendChat_Setup.exe" in stable and "FriendChat_GUI.zip" in stable)

# 만들기와 게시를 나눴다(A-015 6번) - 쓰기 권한은 게시 작업에만, 시험 실행은 게시를 건너뛴다
if yaml is not None:
    _flow = yaml.safe_load(io.open(_os.path.join(_REPO, ".github", "workflows", "release.yml"),
                                   encoding="utf-8"))
    _jobs = _flow.get("jobs", {})
    check("정식 릴리스 기본 권한은 읽기만", _flow.get("permissions") == {"contents": "read"},
          _flow.get("permissions"))
    check("쓰기 권한은 게시(publish) 작업에만",
          {k for k, v in _jobs.items() if (v.get("permissions") or {}).get("contents") == "write"}
          == {"publish"}, {k: v.get("permissions") for k, v in _jobs.items()})
    check("게시는 만들기 둘(android·build-windows)이 끝난 뒤",
          sorted(_jobs.get("publish", {}).get("needs", [])) == ["android", "build-windows"])
    # 태그 push 일 때만. workflow_dispatch 로 **태그를 골라** 돌려도 ref_type 은 tag 라서,
    # event_name 조건이 빠지면 시험 실행이 릴리스를 올린다(H-A17, 12-16)
    _publish_if = str(_jobs.get("publish", {}).get("if", ""))
    check("게시는 태그 push 로 돌 때만(시험 실행에서는 건너뜀)",
          "github.ref_type == 'tag'" in _publish_if
          and "github.event_name == 'push'" in _publish_if, _publish_if)
    check("게시 작업은 빌드 도구를 돌리지 않는다(받아서 올리기만)",
          not any("pip install" in str(step.get("run", "")) or "flutter" in str(step.get("run", ""))
                  for step in _jobs.get("publish", {}).get("steps", [])))
    check("태그 없이 시험해 볼 수 있다(workflow_dispatch)",
          "workflow_dispatch" in (_flow.get(True) or _flow.get("on") or {}))
else:
    # 조용히 넘어가면 구조 검사가 빠진 줄 모른다 - 결과에 드러낸다(H-A17, 12-16)
    print("[건너뜀] PyYAML 이 없어 release.yml 구조 검사(권한·게시 조건)를 건너뜀 - pip install pyyaml")
check("APK 서명 지문을 저장소 변수와 맞춰 본다(A-015 7번)",
      "vars.ANDROID_CERT_SHA256" in stable and "::warning::" in stable)
# 변수가 없을 때: 정식 게시(태그 push)는 멈추고, 태그 없는 시험 실행은 경고만(A-016 2번)
_fp = stable.split("- name: 서명 지문 대조", 1)[-1].split("- uses:", 1)[0]
check("지문 변수가 없으면 정식 게시(태그 push)는 실패한다(A-016 2번)",
      "github.event_name" in _fp and "github.ref_type" in _fp
      and '[ "$EVENT" = "push" ] && [ "$REF_TYPE" = "tag" ]' in _fp
      and _fp.index('"$REF_TYPE" = "tag"') < _fp.index("exit 1")
      and "::error::저장소 변수 ANDROID_CERT_SHA256 이 없어 정식 게시를 멈춥니다" in _fp, _fp[:200])
check("지문 변수가 없는 시험 실행은 경고만 하고 계속한다",
      "exit 0" in _fp and "::warning::저장소 변수 ANDROID_CERT_SHA256 이 없어" in _fp)

# ---------- 4) 앱이 스스로 아는가 ----------
import version  # noqa: E402

check("지금 버전 표기로 베타 여부를 판단한다",
      version.IS_BETA == ("beta" in version.APP_VERSION.lower()),
      (version.APP_VERSION, version.IS_BETA))

# 베타인 척하고 모듈들을 다시 읽어 실제로 갈라지는지 본다
real_version = version.APP_VERSION
try:
    version.APP_VERSION = "9.9.9-beta.1"
    version.IS_BETA = True

    import gui.theme as theme  # noqa: E402
    import single_instance  # noqa: E402

    importlib.reload(theme)
    importlib.reload(single_instance)
    check(f"베타면 제목에 표시가 붙는다({theme.APP_TITLE})", "베타" in theme.APP_TITLE,
          theme.APP_TITLE)
    check(f"베타면 중복실행 자리가 다르다({single_instance.INSTANCE_KEY})",
          single_instance.INSTANCE_KEY.endswith("-beta"), single_instance.INSTANCE_KEY)

    import gui.update_flow as update_flow  # noqa: E402

    importlib.reload(update_flow)

    class _FakePage:
        def set_status(self, _text):
            raise AssertionError("베타인데 업데이트를 시작하려 했다")

    # 배포본인 척해야 업데이트 경로까지 들어간다(소스 실행은 원래 건너뜀)
    was_frozen = getattr(_sys, "frozen", False)
    _sys.frozen = True
    try:
        started = update_flow.check_and_apply(_FakePage())
    finally:
        if was_frozen:
            _sys.frozen = was_frozen
        else:
            del _sys.frozen
    check("베타는 자동 업데이트를 하지 않는다(정식 버전으로 덮이면 안 됨)", started is False,
          started)
finally:
    version.APP_VERSION = real_version
    version.IS_BETA = "beta" in real_version.lower()
    import gui.theme as theme  # noqa: E402

    importlib.reload(theme)
    import single_instance  # noqa: E402

    importlib.reload(single_instance)
    import gui.update_flow as update_flow  # noqa: E402

    importlib.reload(update_flow)

check(f"되돌린 뒤 제목이 정상({theme.APP_TITLE})", "베타" not in theme.APP_TITLE
      or version.IS_BETA, theme.APP_TITLE)

# ---------- 5) 끊을 때 서버에 알리는가 ----------
# 안 알리고 소켓만 닫으면 채널 목록에 유령처럼 남아 있다가 한참 뒤 "Ping timeout"으로 나간다
from chat_core.session import build_session  # noqa: E402

irc_sent = []
irc_session = build_session("irc", "h", 1, transport=irc_sent.append, on_event=lambda e: None)
irc_session.my_id = "몽키"
irc_session.disconnect_gracefully("종료")
check(f"IRC는 나가기 전에 QUIT을 보낸다({irc_sent})",
      len(irc_sent) == 1 and irc_sent[0].startswith("QUIT"), irc_sent)
check("남긴 말도 함께 보낸다", "종료" in irc_sent[0], irc_sent)

custom_sent = []
custom_session = build_session("custom", "h", 1, transport=custom_sent.append,
                               on_event=lambda e: None)
custom_session.my_id = "몽키"
custom_session.disconnect_gracefully("종료")
check("우리 서버에는 따로 보낼 것이 없다(끊기면 바로 앎)", not custom_sent, custom_sent)

not_logged_in = []
fresh = build_session("irc", "h", 1, transport=not_logged_in.append, on_event=lambda e: None)
fresh.disconnect_gracefully("종료")
check("로그인 전에는 아무 것도 안 보낸다(보낼 상대가 없음)", not not_logged_in, not_logged_in)

# ---------- 6) 설치기가 백신 예외를 권하지 않는가 (R-07, 12-15) ----------
_iss = open(_os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                          "installer.iss"), encoding="utf-8").read()
_code = "\n".join(line for line in _iss.splitlines() if not line.lstrip().startswith(";"))
check("설치기가 Defender 예외를 등록하지 않는다",
      "Add-MpPreference" not in _code and "ExclusionPath" not in _code)
check("설치기가 관리자 권한(runas)을 따로 청하지 않는다", "runas" not in _code)

print("=== 검증 결과 (테스트 배포 채널 분리) ===")
all_ok = True
for name, ok, *detail in checks:
    extra = f"  <- {detail[0]}" if detail and detail[0] and not ok else ""
    print(f"[{'OK' if ok else 'FAIL'}] {name}{extra}")
    all_ok = all_ok and ok
print("\n전체 통과:", all_ok)
_sys.exit(0 if all_ok else 1)

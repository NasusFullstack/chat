"""회귀 테스트 일괄 실행.

필요한 서버(커스텀 채팅 서버 / IRC 테스트 데몬)를 직접 띄우고, 끝나면 정리한다.
예전에는 서버를 사람이 미리 띄워야 해서 안 띄우고 돌리면 절반이 타임아웃으로 나왔다.

    python tests/run_all.py            전부 실행
    python tests/run_all.py wrap link  이름에 그 단어가 든 것만 실행

## 운영 서버에는 붙지 않는다(2026-12-15)
기본 실행은 `tests/offline_guard/sitecustomize.py` 울타리를 씌워서 돌린다. 시험이 운영
jsserv·IRC(*.pdlab.kr)로 나가려 하면 막고, 누가 그랬는지 끝에 적는다. 이름이 `_live.py`
로 끝나는 시험도 뺀다. 운영에 붙는 시험은 **사람이 정한 때만**:

    CHUPCHAT_LIVE=1 python tests/run_all.py live

환경값과 `live` 인자 **둘 다** 있어야 울타리를 걷는다(H-A02, 12-16). 예전에 켜 둔
CHUPCHAT_LIVE=1 이 셸에 남아 있어도 보통 실행은 울타리를 씌우고, 시험에는 그 값을 넘기지
않는다. 울타리를 세우다 실패하면(Qt 를 못 고침) 그 시험은 돌지 않고 멈춘다.

## 진짜 자료를 지우지 않는다
예전에는 시험 사이에 저장소 폴더의 server_data.json·history.json 을 지웠다. 소스로 앱을
돌리는 사람에게는 그게 진짜 계정·대화다. 이제 시험 서버 자료는 임시 폴더에만 쓴다.
"""
import os
import shutil
import tempfile
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PY = sys.executable

# 테스트가 아니라 '테스트가 붙을 서버'인 파일들
DAEMONS = {"test_irc_daemon.py", "test_irc_ssl_daemon.py"}
# 서버 포트 규약 - 테스트들이 이 값을 전제로 함
PLAIN_PORT, SSL_PORT, IRC_PORT = "17667", "17697", "16700"
# 운영 서버에 붙는 시험을 돌릴 것인가(사람이 정한 때만 - 환경값과 `live` 인자 둘 다)
LIVE = os.environ.get("CHUPCHAT_LIVE") == "1" and sys.argv[1:] == ["live"]
GUARD_DIR = os.path.join(HERE, "offline_guard")
# 앱 설정/기록은 테스트 전용 폴더에 쓰게 한다(app_paths.CHUPCHAT_DATA_DIR).
# 예전에는 저장소 폴더의 진짜 설정 파일을 함께 써서, 앞 테스트가 남긴 로그인 정보를
# 뒤 테스트가 물려받아 "기본 서버 주소가 다르다"로 엉뚱하게 실패했다
DATA_DIR = os.path.join(tempfile.gettempdir(), "chupchat_test_data")
# 시험 서버(server.py)의 계정·채널 파일. 저장소 폴더가 아니라 여기에 쓴다 -
# 소스로 자체 서버를 돌리는 사람의 진짜 server_data.json 을 시험이 지우지 않게
SERVER_DIR = os.path.join(tempfile.gettempdir(), "chupchat_test_server")
GUARD_LOG = os.path.join(SERVER_DIR, "offline_guard.log")
TIMEOUT_SEC = 200

# server.py 를 그대로 띄우되, 저장 파일 자리만 SERVER_DIR 로 돌린다(server.py·store.py 는
# 건드리지 않는다 - 자체 서버는 시험 전용으로 그대로 둔다)
_SERVER_LAUNCHER = """
import os, runpy, sys
sys.path.insert(0, {repo!r})
import store
store.DATA_FILE = os.path.join({server_dir!r}, "server_data.json")
sys.argv = [{server!r}] + sys.argv[1:]
runpy.run_path({server!r}, run_name="__main__")
"""


def clean_state():
    try:
        os.remove(os.path.join(SERVER_DIR, "server_data.json"))
    except OSError:
        pass
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    os.makedirs(DATA_DIR, exist_ok=True)


def _server_cmd():
    launcher = os.path.join(SERVER_DIR, "run_server.py")
    with open(launcher, "w", encoding="utf-8") as fp:
        fp.write(_SERVER_LAUNCHER.format(repo=REPO, server_dir=SERVER_DIR,
                                         server=os.path.join(REPO, "server.py")))
    return [PY, launcher, PLAIN_PORT, SSL_PORT]


def start_servers():
    procs = []
    os.makedirs(SERVER_DIR, exist_ok=True)
    clean_state()
    procs.append(subprocess.Popen(
        _server_cmd(), cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    procs.append(subprocess.Popen(
        [PY, os.path.join(HERE, "test_irc_daemon.py"), IRC_PORT],
        cwd=REPO, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    time.sleep(2.0)
    return procs


def main():
    filters = [a.lower() for a in sys.argv[1:]]
    names = sorted(
        f for f in os.listdir(HERE)
        if f.startswith("test_") and f.endswith(".py") and f not in DAEMONS
        and (LIVE or not f.endswith("_live.py"))
    )
    if filters:
        names = [n for n in names if any(f in n.lower() for f in filters)]
    if not names:
        print("실행할 테스트가 없음")
        return 0

    servers = start_servers()
    # CHUPCHAT_OPEN_ALL: 당분간 막아둔 것(커스텀·서버 채팅·올리기)을 **검사에서만**
    # 연다 - 막아둔 동안에도 그 길이 성한지 봐야 한다(gui/availability.py)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONIOENCODING="utf-8",
               CHUPCHAT_DATA_DIR=DATA_DIR, CHUPCHAT_OPEN_ALL="1")
    if not LIVE:
        env.pop("CHUPCHAT_LIVE", None)
        # 울타리: 운영(*.pdlab.kr)으로 나가는 길을 막고 기록한다
        env["PYTHONPATH"] = os.pathsep.join(
            p for p in (GUARD_DIR, os.environ.get("PYTHONPATH", "")) if p)
        env["CHUPCHAT_GUARD_LOG"] = GUARD_LOG
        try:
            os.remove(GUARD_LOG)
        except OSError:
            pass
    failures = []
    try:
        for name in names:
            # 자동 재접속 테스트는 서버를 직접 죽였다 살리므로 우리 서버와 부딪힘
            needs_own_server = name == "test_reconnect.py"
            if needs_own_server:
                servers[0].terminate()
                time.sleep(1.0)
            clean_state()
            started = time.time()
            try:
                proc = subprocess.run([PY, os.path.join(HERE, name)], cwd=REPO,
                                      env=env, capture_output=True, timeout=TIMEOUT_SEC)
                code = proc.returncode
                output = (proc.stdout + proc.stderr).decode("utf-8", "replace")
                # 끝에 sys.exit을 안 붙인 테스트가 절반이나 된다. 그런 테스트는 검사가
                # 깨져도 종료 코드가 0이라 러너가 '통과'로 세어버린다(실제로 그렇게
                # 세고 있었다). 출력에 찍힌 실패 표시도 실패로 친다
                if code == 0 and ("[FAIL]" in output or "통과: False" in output):
                    code = "FAIL"
                tail = output.strip().splitlines()[-5:]
            except subprocess.TimeoutExpired:
                code, tail = "TIMEOUT", []
            print(f"{name:38s} {code}  ({round(time.time() - started, 1)}s)", flush=True)
            if code != 0:
                failures.append((name, code, tail))
            if needs_own_server:
                servers[0] = subprocess.Popen(
                    _server_cmd(), cwd=REPO,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(1.5)
    finally:
        for proc in servers:
            try:
                proc.terminate()
            except Exception:  # noqa: BLE001
                pass
        clean_state()

    print(f"\n총 {len(names)}개 / 실패 {len(failures)}개")
    if not LIVE and os.path.exists(GUARD_LOG):
        with open(GUARD_LOG, encoding="utf-8") as fp:
            blocked = sorted(set(line.strip() for line in fp if line.strip()))
        print(f"\n운영 서버로 나가려다 막힌 것 {len(blocked)}가지(울타리):")
        for line in blocked:
            print("   " + line)
    for name, code, tail in failures:
        print(f"\n--- {name} (exit={code}) ---")
        for line in tail:
            print("   " + line)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

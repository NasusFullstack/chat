"""쿨타임 동안 들어온 사람을 나중에 다시 확인하는 예약이 **깨어날 때 죽지 않는가.**

실제 결함(2026-12-15 점검에서 찾음): 이 예약은 원래 창(MainWindow)에 있어서 깨어나면
그때의 `self.session` 으로 다시 살폈다. `gui/client_probe.py` 로 옮기면서(facc0bc)
안쪽 `run()` 이 정의되지 않은 `session`·`host` 를 부르게 됐고, 예약이 깨어나는 순간
NameError 가 났다. `ASK_OVER_IRC` 가 꺼져 있어 지금은 안 지나는 길이라 아무도 몰랐다
(test_client_badges 는 스위치를 켜지만 쿨타임 길까지는 안 간다).

타이머는 기다리지 않고 바로 깨운다(QTimer.singleShot 을 가로챈다).
"""
import os as _os
import sys as _sys
import tempfile as _tempfile

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.path.dirname(_HERE)

_os.environ["QT_QPA_PLATFORM"] = "offscreen"
_os.environ.setdefault("CHUPCHAT_DATA_DIR", _tempfile.mkdtemp())
_sys.path.insert(0, _REPO)

import app_prefs  # noqa: E402
import gui.client_probe as client_probe  # noqa: E402

checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))


woken = []


class _InstantTimer:
    """예약만 받아두고, 시험이 원할 때 깨운다."""

    @staticmethod
    def singleShot(_ms, fn):
        woken.append(fn)


class _Prober:
    def reset(self):
        pass

    def enqueue(self, ask):
        pass


class _Session:
    active_channel = "#c"
    my_id = "me"

    def __init__(self, members):
        self.members = {"#c": list(members)}
        self.channel_asks = 0

    def unknown_client_users(self, channel):
        return [m for m in self.members[channel] if m != self.my_id]

    def forget_client_version(self, user_id):
        pass

    def apply_client_version(self, user_id, version):
        pass

    def request_client_versions_in_channel(self, channel):
        self.channel_asks += 1


saved = (client_probe.ASK_OVER_IRC, client_probe.QTimer, app_prefs.get)
client_probe.ASK_OVER_IRC = True          # 묻는 길을 켜야 이 예약까지 간다
client_probe.QTimer = _InstantTimer
app_prefs.get = lambda key: True
try:
    ctl = client_probe.ClientProbeController(_Prober(), lambda *a: None)

    # 여럿이 있으면 채널에 한 줄 묻는다
    s = _Session(["me", "a", "b"])
    ctl.probe(s, "irc.test", "#c")
    # 쿨타임 안에 둘이 더 들어온다 -> 지금은 참고 예약을 건다
    s.members["#c"] = ["me", "a", "b", "c", "d"]
    ctl.probe(s, "irc.test", "#c")
    check("쿨타임 안에 들어온 사람은 예약으로 미룬다", s.channel_asks == 1 and len(woken) == 1,
          (s.channel_asks, len(woken)))

    ctl._channel_probed["#c"] = 0          # 쿨타임이 풀렸다고 치고 예약을 깨운다
    try:
        woken.pop()()
        error = ""
    except NameError as e:
        error = str(e)
    check("예약이 깨어나도 NameError 가 안 난다", not error, error)
    check("깨어난 예약이 채널에 한 번 더 묻는다", s.channel_asks == 2, s.channel_asks)

    # 로그아웃(reset) 뒤에 깨어난 예약은 옛 세션으로 묻지 않는다
    woken.clear()
    old = _Session(["me", "x", "y"])
    ctl.probe(old, "h2", "#c")
    old.members["#c"] = ["me", "x", "y", "z", "w"]
    ctl.probe(old, "h2", "#c")
    check("reset 전에 예약이 있다", len(woken) == 1, len(woken))
    before = old.channel_asks
    ctl.reset()
    ctl._channel_probed["#c"] = 0
    try:
        if woken:
            woken.pop()()
        error = ""
    except NameError as e:
        error = str(e)
    check("reset 뒤 깨어난 예약은 아무것도 안 한다",
          not error and old.channel_asks == before, error or (before, old.channel_asks))
finally:
    client_probe.ASK_OVER_IRC, client_probe.QTimer, app_prefs.get = saved

print("=== 검증 결과 (접속 프로그램 재확인 예약) ===")
all_ok = True
for name, ok, detail in checks:
    extra = f"  <- {detail}" if detail != "" and not ok else ""
    print(f"[{'OK' if ok else 'FAIL'}] {name}{extra}")
    all_ok = all_ok and ok
print("\n전체 통과:", all_ok)
_sys.exit(0 if all_ok else 1)

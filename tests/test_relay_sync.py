"""채팅 기록·프로필을 중계 서버로 주고받기 - 놓친 이야기를 따라잡고 얼굴이 보이는가.

이 기능들의 값은 각각 하나씩이다:
  기록   앱을 꺼둔 사이에 오간 말을 다시 켰을 때 볼 수 있는가
  프로필 그 사람이 지금 접속해 있지 않아도 얼굴이 보이는가
  이모티콘 원본이 사라져도 안 깨지는가

인터넷이 없거나 서버가 내려가 있으면 실제 왕복 검사는 **건너뛴다**(실패로 안 센다).
"""
import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.path.dirname(_HERE)

_os.environ["QT_QPA_PLATFORM"] = "offscreen"
_sys.path.insert(0, _REPO)

import io  # noqa: E402
import json  # noqa: E402
import time  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import emoji_store  # noqa: E402
import relay  # noqa: E402
from gui.chat_log_sync import ChatLogSync  # noqa: E402
from gui.emoji_backup import needs_backup  # noqa: E402
from gui.emoji_picker import EmojiPicker  # noqa: E402
from gui.emoji_shared import SharedEmoji, _short  # noqa: E402
from gui.profile_sync import ProfileSync, load_tokens  # noqa: E402

checks = []
skipped = []


def check(name, ok, detail=""):
    checks.append((name, ok, detail))


def wait_for(predicate, seconds=30):
    end = time.time() + seconds
    while time.time() < end and not predicate():
        app.processEvents()
        time.sleep(0.01)
    return predicate()


# ---------- 1) 자리 이름 (네트워크 없이) ----------
a = relay.room_id("irc", "home.pdlab.kr", 6697, "#general")
b = relay.room_id("irc", "other.example.com", 6697, "#general")
check(f"자리 이름은 24자다({len(a)}자)", len(a) == 24 and a.isalnum(), a)
check("서버가 다르면 같은 채널이라도 다른 자리다(#general이 뒤섞이면 안 된다)", a != b)
check("IRC는 대소문자를 안 가리므로 #General과 #general은 같은 자리다",
      a == relay.room_id("irc", "HOME.pdlab.kr", 6697, "#General"))
check("채널 이름이 그대로 서버에 나가지 않는다(남의 서버에 우리 방 이름을 안 적는다)",
      "general" not in a.lower())
check("사람 자리와 방 자리는 안 겹친다",
      relay.who_id("irc", "h", 1, "x") != relay.room_id("irc", "h", 1, "x"))

check("무리 id도 24자다(같은 서버를 쓰는 사람들)",
      len(relay.group_id("irc", "h", 6697)) == 24)
check("서버가 다르면 이모티콘도 안 섞인다",
      relay.group_id("irc", "a.kr", 6697) != relay.group_id("irc", "b.kr", 6697))

# ---------- 1-1) 열쇠 채널 가리기 · 위조 가려내기 (R-02, 12-15) ----------
plain_room = relay.room_id("irc", "home.pdlab.kr", 6697, "#비밀방")
check("열쇠가 없으면 예전과 같은 자리다(옛 앱과 기록이 이어진다)",
      plain_room == relay.room_id("irc", "home.pdlab.kr", 6697, "#비밀방", ""))
keyed = relay.room_id("irc", "home.pdlab.kr", 6697, "#비밀방", "열쇠1")
check("열쇠가 있으면 다른 자리다(이름만 알아서는 기록을 못 받는다)", keyed != plain_room)
check("열쇠가 다르면 또 다른 자리다",
      keyed != relay.room_id("irc", "home.pdlab.kr", 6697, "#비밀방", "열쇠2"))
check("열쇠가 같으면 대소문자 다른 채널 이름도 같은 자리",
      keyed == relay.room_id("irc", "HOME.pdlab.kr", 6697, "#비밀방".upper(), "열쇠1"))
check("열쇠는 대소문자를 가린다(IRC 채널 열쇠처럼)",
      keyed != relay.room_id("irc", "home.pdlab.kr", 6697, "#비밀방", "열쇠1".upper() + "A"))

_vsync = ChatLogSync("irc", "home.pdlab.kr", 6697)
_who = relay.who_id("irc", "home.pdlab.kr", 6697, "몽키")
check("옛 서버 줄(seen 칸 없음)은 예전처럼 믿는다",
      _vsync.is_vouched({"sender": "몽키", "text": "a"}))
check("두 곳 이상이 올린 줄은 믿는다",
      _vsync.is_vouched({"sender": "몽키", "text": "a", "seen": 2, "own": False}))
check("한 곳만 올리고 본인 확인도 없는 줄은 안 믿는다",
      not _vsync.is_vouched({"sender": "몽키", "text": "a", "seen": 1, "own": False}))
check("본인이 표로 확인하고 올린 자기 줄은 믿는다",
      _vsync.is_vouched({"sender": "몽키", "text": "a", "seen": 1, "own": True, "who": _who}))
check("본인 확인이 있어도 보낸 사람 자리와 다르면 안 믿는다(남의 이름을 빌린 줄)",
      not _vsync.is_vouched({"sender": "두리", "text": "a", "seen": 1, "own": True, "who": _who}))
check("seen 이 엉뚱한 값이어도 죽지 않는다",
      not _vsync.is_vouched({"sender": "몽키", "text": "a", "seen": "x"}))
# H-A09(12-16): 모양이 다른 값은 믿지 않는다(예전엔 "5"·2.5·true 를 숫자로 바꿔 믿었고 Infinity 는 예외)
check("seen 이 글자·소수·참거짓·무한대면 믿지 않고 죽지도 않는다",
      not any(_vsync.is_vouched({"sender": "몽키", "text": "a", "seen": bad})
              for bad in ("5", 2.5, True, float("inf"))))
check("own 이 참거짓이 아니면 본인 확인으로 안 친다",
      not _vsync.is_vouched({"sender": "몽키", "text": "a", "seen": 1, "own": "yes", "who": _who}))

_ksync = ChatLogSync("irc", "home.pdlab.kr", 6697, key_for=lambda ch: "열쇠1" if ch == "#비밀방" else "")
check("올리고 받는 자리도 열쇠를 쓴다", _ksync._room("#비밀방") == keyed
      and _ksync._room("#일반") == relay.room_id("irc", "home.pdlab.kr", 6697, "#일반"))
_ksync.record("#일반", "몽키", "내 말", mine=True)
_ksync.record("#일반", "두리", "남의 말")
_queued = _ksync._queued[_ksync._room("#일반")]
check("내 줄에만 내 자리(who)를 붙인다",
      _queued[0].get("who") == _who and "who" not in _queued[1], _queued)
_ksync._timer.stop()
_ksync._queued.clear()

# H-A05(12-16): 올릴 자리는 넣을 때 정한다 - 모아 두는 사이 열쇠가 바뀌어도 앞 줄은 그때 자리로
_keys = {"#비밀방": "열쇠1"}
_msync = ChatLogSync("irc", "home.pdlab.kr", 6697, key_for=lambda ch: _keys.get(ch, ""))
_posted = []
_msync._post = lambda room, lines: _posted.append((room, [line["text"] for line in lines]))
_msync.record("#비밀방", "몽키", "앞 말")
_keys["#비밀방"] = "열쇠2"
_msync.record("#비밀방", "몽키", "뒷 말")
_msync.flush()
check("모아 두는 사이 열쇠가 바뀌어도 앞 줄은 그때 자리로 올린다",
      sorted(_posted) == sorted([(keyed, ["앞 말"]),
                                 (relay.room_id("irc", "home.pdlab.kr", 6697, "#비밀방", "열쇠2"),
                                  ["뒷 말"])]), _posted)
_msync._timer.stop()

from chat_core.history_adapter import NullHistoryStore  # noqa: E402
from chat_core.session import build_session as _build  # noqa: E402

_sent = []
_sess = _build("irc", "home.pdlab.kr", 6697, transport=_sent.append, on_event=lambda e: None,
               history_store=NullHistoryStore())
_sess.join_channel("#비밀방", "열쇠1")
_sess.join_channel("#비밀방")
check(f"열쇠 채널에 다시 들어갈 때 넣었던 열쇠를 쓴다({_sent[-1]!r})",
      _sent[-1].strip().endswith("열쇠1") and _sess.channel_key("#비밀방".upper()) == "열쇠1", _sent)
check("열쇠는 파일이 아니라 세션 메모리에만 있다", _sess.channel_keys == {"#비밀방": "열쇠1"},
      _sess.channel_keys)
# H-A05 덧붙임(12-16): 들어가 있는 채널에 다시 /join 하며 친 열쇠로 덮지 않는다
_sess.joined_channels.add("#비밀방")
_sess.join_channel("#비밀방", "틀린열쇠")
check("들어가 있는 채널은 처음 넣은 열쇠를 지킨다", _sess.channel_key("#비밀방") == "열쇠1",
      _sess.channel_keys)
_sess.joined_channels.discard("#비밀방")
_sess.join_channel("#비밀방", "새열쇠")
check("나와서 새 열쇠로 들어가면 새 열쇠를 기억한다", _sess.channel_key("#비밀방") == "새열쇠",
      _sess.channel_keys)

# H-A06(12-16): 손으로 다시 로그인할 때 열쇠는 **같은 서버·같은 아이디**일 때만 잇는다
from types import SimpleNamespace  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402


class _KeyWin:
    client = SimpleNamespace(send_irc=lambda line: None, send_cmd=lambda msg: None)
    chat_page = SimpleNamespace(set_command_specs=lambda specs: None)

    def _on_domain_event(self, event):
        pass

    def _rebuild_relay(self):
        pass


def _login_as(win, nick, host="home.pdlab.kr", use_ssl=True):
    # use_ssl: 진짜 LoginRequest 에는 늘 있다 - 세션이 열쇠를 보내도 되는지 이것으로 안다(A-016 8번)
    MainWindow._start_session(win, SimpleNamespace(
        is_irc=True, protocol="irc", host=host, port=6697, user_id=nick, use_ssl=use_ssl))


_kw = _KeyWin()
_login_as(_kw, "몽키")
_kw.session.channel_keys["#비밀방"] = "열쇠1"
_login_as(_kw, "몽키")
check("같은 서버에 같은 아이디로 다시 들어가면 열쇠를 잇는다",
      _kw.session.channel_key("#비밀방") == "열쇠1", _kw.session.channel_keys)
_login_as(_kw, "두리")
check("같은 서버라도 다른 아이디면 열쇠를 잇지 않는다",
      _kw.session.channel_keys == {}, _kw.session.channel_keys)
_kw.session.channel_keys["#비밀방"] = "열쇠2"
_login_as(_kw, "두리", host="other.invalid")
check("다른 서버면 열쇠를 잇지 않는다", _kw.session.channel_keys == {}, _kw.session.channel_keys)
check("SSL 로 들어가면 세션이 암호화된 통로로 안다", _kw.session.transport_encrypted is True)
_login_as(_kw, "두리", host="other.invalid", use_ssl=False)
check("SSL 을 끄고 들어가면 세션이 열쇠를 보내지 않는 통로로 안다(A-016 8번)",
      _kw.session.transport_encrypted is False)

# ---------- 1-0) 받아오기: 경계 줄·모양 틀린 줄·늦게 온 옛 답은 버린다(B34) ----------
class _Sig:
    def __init__(self):
        self.calls = []

    def connect(self, fn):
        self.calls.append(fn)

    def fire(self):
        for fn in self.calls:
            fn()


class _Reply:
    class NetworkError:
        NoError = 0

    def __init__(self, body):
        self.body, self.finished = body, _Sig()

    def error(self):
        return 0

    def readAll(self):
        return self.body

    def abort(self):
        pass

    def deleteLater(self):
        pass


class _Manager:
    def __init__(self):
        self.replies, self.urls = [], []

    def get(self, request):
        self.urls.append(request.url().toString())
        reply = _Reply(self.next_body)
        self.replies.append(reply)
        return reply


_fsync = ChatLogSync("irc", "test.invalid", 6697)
_fsync._manager = _Manager()
_got = []
_fsync.missed.connect(lambda ch, lines: _got.append((ch, [l["text"] for l in lines])))
_fsync._manager.next_body = json.dumps({"lines": [
    {"sender": "a", "text": "경계", "ts": 100.123456},      # since 와 같다 - 이미 본 줄
    {"sender": "a", "text": "새 줄", "ts": 100.5},
    {"sender": "a", "text": "", "ts": 101},
    {"sender": "a", "text": "시각없음"},
    "엉뚱한 값"]}).encode()
_fsync.fetch("#방", 100.123456)
check("시각을 반올림하지 않고 그대로 묻는다", "since=100.123456" in _fsync._manager.urls[-1],
      _fsync._manager.urls[-1])
_fsync._manager.next_body = json.dumps({"lines": [{"sender": "b", "text": "더 새 답", "ts": 200}]}).encode()
_fsync.fetch("#방", 150)
_fsync._manager.replies[1].finished.fire()      # 새 요청의 답이 먼저 온다
_fsync._manager.replies[0].finished.fire()      # 옛 요청의 답이 늦게 온다
check("늦게 온 옛 답은 버리고 새 답만 쓴다", _got == [("#방", ["더 새 답"])], _got)
_got.clear()
_fsync._manager.next_body = json.dumps({"lines": [
    {"sender": "a", "text": "경계", "ts": 100.123456},
    {"sender": "a", "text": "새 줄", "ts": 100.5},
    {"sender": "a", "text": "", "ts": 101},
    {"sender": "a", "text": "시각없음"}, 7,
    {"sender": "a", "text": "먼 미래", "ts": 1e12}]}).encode()
_fsync.fetch("#방", 100.123456)
_fsync._manager.replies[-1].finished.fire()
check("경계 줄·빈 줄·시각 없는 줄·모양 틀린 줄·그릴 수 없는 시각은 뺀다(H-A23)",
      _got == [("#방", ["새 줄"])], _got)
from gui.helpers import _format_ts  # noqa: E402
check("그릴 수 없는 시각이 와도 시각 칸만 비운다(H-A23)",
      _format_ts(1e12) == "" and _format_ts(-1e12) == "" and len(_format_ts(100.0)) == 5)
_fsync._timer.stop()

# ---------- 1-1-1) 오류 기록에는 받은 줄의 본문을 안 남긴다(R-16) ----------
from gui import event_router as _router_mod  # noqa: E402
_d = [_router_mod.diag_line(x) for x in (
    ":두리!u@h PRIVMSG #일반 :비밀 이야기",
    ":op!u@h KICK #일반 몽키 :나가",
    '{"type": "chat", "channel": "#일반", "text": "비밀 이야기"}',
    '{"type": "chat", "text": "잘린')]
check("본문 글자는 하나도 안 남는다",
      not any("비밀" in x or "나가" in x or "잘린" in x for x in _d), _d)
check("명령·대상은 남는다", _d[0].startswith("PRIVMSG #일반") and _d[1].startswith("KICK #일반")
      and "type=chat channel=#일반" in _d[2], _d)

# ---------- 1-1-1) 프로필 표 파일은 잃지 않게 적는다(C-C20) ----------
import builtins as _builtins  # noqa: E402
import tempfile as _tempfile  # noqa: E402
from unittest import mock as _mock  # noqa: E402

from gui import profile_sync as _ps  # noqa: E402

with _tempfile.TemporaryDirectory() as _tmp:
    _tf = _os.path.join(_tmp, "profile_tokens.json")
    with _mock.patch.object(_ps, "TOKEN_FILE", _tf):
        _ps.save_token("a" * 24, "표하나")
        _ps.save_token("b" * 24, "표둘")
        check("새 표를 적어도 다른 자리의 표는 남는다",
              _ps.load_tokens() == {"a" * 24: "표하나", "b" * 24: "표둘"}, _ps.load_tokens())
        _real_open = _builtins.open

        def _locked(path, *a, **k):
            mode = a[0] if a else k.get("mode", "r")
            if str(path) == _tf and "r" in mode:
                raise PermissionError("잠김")
            return _real_open(path, *a, **k)

        with _mock.patch("builtins.open", _locked):
            _ps.save_token("c" * 24, "표셋")
        check("있는 표 파일을 못 읽으면 덮지 않는다",
              _ps.load_tokens() == {"a" * 24: "표하나", "b" * 24: "표둘"}, _ps.load_tokens())
        with open(_tf, "w", encoding="utf-8") as _fp:
            _fp.write("{깨짐")
        _ps.save_token("d" * 24, "표넷")
        check("깨진 표 파일은 .broken 으로 남기고 새로 적는다",
              _ps.load_tokens() == {"d" * 24: "표넷"}
              and open(_tf + ".broken", encoding="utf-8").read() == "{깨짐")
        check("임시 파일이 남지 않는다",
              not [n for n in _os.listdir(_tmp) if n.endswith(".tmp")], _os.listdir(_tmp))

# 로그인 때 내 아이콘이 없으면 아이콘 칸을 안 보낸다(C-C24)
from types import SimpleNamespace as _NS  # noqa: E402

from gui.main_window import MainWindow as _MW  # noqa: E402

_pub = []
_refusal_hooks = []
# on_refused: 고치기 창에서 바꿨을 때만 거절을 알린다(A-016) - 로그인 때는 None
_fake = _NS(my_id="몽키", _my_avatar_b64=None, _profile_refused=lambda status, text: None,
            profile_sync=_NS(publish=lambda nick, avatar, client=None, on_refused=None:
                             (_pub.append(avatar), _refusal_hooks.append(on_refused is not None))))
_MW.publish_my_profile(_fake)
_MW.publish_my_profile(_fake, editing=True)
_fake._my_avatar_b64 = "QUJD"
_MW.publish_my_profile(_fake)
check("로그인 때 아이콘이 없으면 칸을 안 보내고(None), 고치기 창에서 지우면 빈 값, 있으면 그 값",
      _pub == [None, "", "QUJD"], _pub)
check("거절 알림은 고치기 창에서 바꿨을 때만 건다", _refusal_hooks == [False, True, False], _refusal_hooks)

# ---------- 1-1-2) IRC 귓속말은 채널 기록(/logs)에 올리지 않는다(F27) ----------
import irc_protocol as _irc  # noqa: E402
from chat_core import events as _ev  # noqa: E402
from gui import event_router as _router  # noqa: E402

_got = []
_ws = _build("irc", "home.pdlab.kr", 6697, transport=lambda p: None, on_event=_got.append,
             history_store=NullHistoryStore())
_ws.set_identity("몽키")
_ws.joined_channels.add("#일반")
_ws.active_channel = "#일반"
_ws.handle_incoming(_irc.parse_line(":두리!u@h PRIVMSG 몽키 :둘만 아는 말"))
_ws.handle_incoming(_irc.parse_line(":두리!u@h PRIVMSG #일반 :모두 듣는 말"))
_msgs = [e for e in _got if isinstance(e, _ev.MessageReceived)]
check("귓속말은 record_history=False, 채널 말은 True",
      [(m.channel, m.record_history) for m in _msgs] == [("#일반", False), ("#일반", True)],
      [(m.channel, m.sender, m.record_history) for m in _msgs])


class _FakeView:
    def __init__(self):
        self.recorded = []
        self.chat_page = self

    def append_message(self, *a, **k):
        pass

    def record_chat_line(self, *a, **k):
        self.recorded.append(a)

    def notify_new_message(self, *a, **k):
        pass


_fv = _FakeView()
for _m in _msgs:
    _router._message_received(_fv, _m)
check("화면에는 둘 다 보이되 /logs 로는 채널 말만 올라간다",
      [r[2] for r in _fv.recorded] == ["모두 듣는 말"], _fv.recorded)

# 남은 틈(C-C01·C-C26, 12-16): 글자 크기가 다른 내 닉네임, 방장에게만 보낸 말, 안 들어간 방
_got.clear()
_ws.set_identity("Monkey")
_ws.joined_channels.add("#pdlab")
for _line in (":두리!u@h PRIVMSG monkey :대소문자 다른 귓속말",
              ":두리!u@h PRIVMSG @#일반 :방장에게만",
              ":두리!u@h PRIVMSG #남의방 :안 들어간 방",
              ":두리!u@h PRIVMSG #PDLab :표기만 다른 내 방"):
    _ws.handle_incoming(_irc.parse_line(_line))
_msgs2 = [(m.channel, m.text, m.record_history) for m in _got
          if isinstance(m, _ev.MessageReceived)]
check("대소문자 다른 귓속말·방장 전용·안 들어간 방은 기록 안 함, 표기만 다른 내 방은 내 방으로",
      _msgs2 == [("#일반", "대소문자 다른 귓속말", False), ("#일반", "방장에게만", False),
                 ("#남의방", "안 들어간 방", False), ("#pdlab", "표기만 다른 내 방", True)], _msgs2)

# ---------- 1-2) 다 같이 쓰는 이모티콘 ----------
check(f"이름에서 확장자를 뗀다({_short('웃음.png')})", _short("웃음.png") == "웃음")
check("확장자가 없으면 그대로 둔다", _short("웃음") == "웃음")

# 무리를 모르면 서버에 묻지도 않는다(어디에 물어야 할지 모른다)
quiet = SharedEmoji()
answered = {}
quiet.ready.connect(lambda items: answered.update(items=items, done=True))
quiet.fetch("")
check("무리를 모르면 빈 목록으로 조용히 끝낸다",
      answered.get("done") and answered["items"] == [], answered)

# 이모티콘 창에 두 칸이 있는가
picker = EmojiPicker(group="c" * 24)
check(f"즐겨찾기 칸이 있다({picker.mine_btn.text()})",
      picker.mine_btn.text() == "즐겨찾기", picker.mine_btn.text())
check(f"전체 칸이 있다({picker.shared_btn.text()})",
      picker.shared_btn.text() == "전체", picker.shared_btn.text())
# 즐겨찾기가 비어 있으면 전체를 먼저 보여준다 - 빈 화면을 내밀면
# 이모티콘이 아예 없는 줄 안다
check("즐겨찾기가 비었으면 전체부터 보여준다", picker._shared_mode)
picker._switch(True)
picker._switch(False)
picker._switch(True)
check("전체 칸으로 넘어간다",
      picker._shared_mode and picker.shared_btn.isChecked(), picker._shared_mode)
check("같이 쓰는 칸에서는 '+ 추가'를 숨긴다(남의 목록에 손대는 일이 아니므로)",
      picker.add_btn.isHidden())
picker._switch(False)
check("즐겨찾기로 되돌아온다", not picker._shared_mode and picker.mine_btn.isChecked())
check("돌아오면 '+ 추가'가 다시 보인다", not picker.add_btn.isHidden())

# 같은 그림이 주소만 달라서 둘로 들어와 있을 수 있다 - 서버로 옮기면 같은 주소가 되므로
# 그제야 겹친다. 합칠 때 이름이 붙은 쪽을 남겨야 찾을 수 있다
real_store = emoji_store.EMOJI_STORE_FILE
emoji_store.EMOJI_STORE_FILE = _os.path.join(
    _os.environ.get("TEMP", "."), "test_emojis_dedupe.json")
try:
    if _os.path.exists(emoji_store.EMOJI_STORE_FILE):
        _os.remove(emoji_store.EMOJI_STORE_FILE)
    same = f"{relay.SERVER}/files/aabbccddeeff00112233445a/웃음.png"
    emoji_store.add_emoji(same, "", source="https://a.com/1.png")
    emoji_store.add_emoji(f"{relay.SERVER}/files/bbccddeeff00112233445abc/딴것.png", "딴것")
    # 같은 주소가 된 항목을 손으로 하나 더 넣는다(옛 보관함이 그런 상태다)
    items = emoji_store.load_emojis()
    items.append({"url": same, "name": "웃는얼굴", "from": "https://b.com/2.png"})
    emoji_store._save(items)
    check(f"합치기 전에는 셋({len(emoji_store.load_emojis())}개)",
          len(emoji_store.load_emojis()) == 3, emoji_store.load_emojis())

    merged = emoji_store.dedupe()
    left = emoji_store.load_emojis()
    check(f"같은 그림을 하나로 합친다({merged}개 합침 -> {len(left)}개 남음)",
          merged == 1 and len(left) == 2, left)
    check("이름이 붙은 쪽을 남긴다(빈 이름보다 쓸모 있다)",
          [e["name"] for e in left if e["url"] == same] == ["웃는얼굴"], left)
    check("다른 그림은 안 건드린다", any(e["name"] == "딴것" for e in left), left)
    check("합칠 게 없으면 아무 일도 안 한다", emoji_store.dedupe() == 0)
finally:
    if _os.path.exists(emoji_store.EMOJI_STORE_FILE):
        _os.remove(emoji_store.EMOJI_STORE_FILE)
    emoji_store.EMOJI_STORE_FILE = real_store

backup_source = io.open(_os.path.join(_REPO, "gui/emoji_backup.py"),
                        encoding="utf-8").read()
check("옮겨 담기가 끝나면 알아서 합친다", "emoji_store.dedupe()" in backup_source)

# ---------- 1-3) 같은 그림을 두 번 받아오지 않는다 ----------
# 즐겨찾기와 전체 양쪽에 있는 이모티콘은 두 번씩 받아와졌다(실측 2026-09-30: 겹치는
# 11개가 전부 두 번). 받아온 것만 기억하고 **받는 중인 것**은 안 기억했기 때문이다
import collections  # noqa: E402


class _CountingFetcher:
    """요청 횟수만 세고 답은 주지 않는다 - 답이 오기 전에 다시 그리는 상황 그대로."""

    def __init__(self):
        self.calls = collections.Counter()

    def fetch(self, url, callback, limit=None):
        self.calls[url] += 1


shared_items = [{"url": f"{relay.SERVER}/files/{i:024x}/e{i}.png", "name": f"짤{i}"}
                for i in range(6)]

real_store = emoji_store.EMOJI_STORE_FILE
emoji_store.EMOJI_STORE_FILE = _os.path.join(
    _os.environ.get("TEMP", "."), "test_emojis_dup.json")
try:
    if _os.path.exists(emoji_store.EMOJI_STORE_FILE):
        _os.remove(emoji_store.EMOJI_STORE_FILE)
    # 앞의 셋을 즐겨찾기에도 넣어 겹치게 만든다
    for entry in shared_items[:3]:
        emoji_store.add_emoji(entry["url"], entry["name"])

    counter = _CountingFetcher()
    dup_picker = EmojiPicker(fetcher=counter, group="d" * 24)
    dup_picker._shared._items = list(shared_items)
    dup_picker._switch(True)
    dup_picker._on_shared(shared_items)
    dup_picker._switch(False)
    dup_picker._switch(True)
    dup_picker._render()

    worst = max(counter.calls.values()) if counter.calls else 0
    twice = [u for u, n in counter.calls.items() if n > 1]
    check(f"칸을 오가도 그림을 한 번만 받아온다(가장 많이 받은 것 {worst}번)",
          worst == 1, twice[:3])
    check(f"겹치는 것도 한 번뿐이다({len(counter.calls)}개 주소)",
          len(counter.calls) == len(shared_items), len(counter.calls))
    check("아무것도 안 받아온 게 아니다(검사가 헛돌지 않게)", counter.calls)

    # 받는 중인 것에 줄만 서고, 답이 오면 기다리던 칸이 전부 받는다
    dup_picker._images._arrived(shared_items[0]["url"], b"\x89PNG data")
    check("답이 오면 기억해둔다", len(dup_picker._images) == 1, len(dup_picker._images))
    before = len(counter.calls)
    dup_picker._render()
    check("기억해둔 것은 다시 안 받는다", len(counter.calls) == before)

    # 전체 칸에서 즐겨찾기에 있는 것은 별로 구분한다(같은 게 두 벌 있는 것처럼 보였다)
    dup_picker._switch(True)
    dup_picker._on_shared(shared_items)
    names = [cell._name_label.text() for cell in dup_picker.findChildren(
        type(dup_picker.grid.itemAt(0).widget()))]
    starred = [n for n in names if n.startswith("★")]
    check(f"즐겨찾기에 있는 것은 전체에서 별로 표시한다({len(starred)}개)",
          len(starred) == 3, names)
    dup_picker.deleteLater()
finally:
    if _os.path.exists(emoji_store.EMOJI_STORE_FILE):
        _os.remove(emoji_store.EMOJI_STORE_FILE)
    emoji_store.EMOJI_STORE_FILE = real_store

# 무리를 모르면 칸 자체를 안 보여준다
plain = EmojiPicker(group="")
check("무리를 모르면 같이 쓰는 칸이 아예 없다", plain.shared_btn.isHidden())
plain.deleteLater()
picker.deleteLater()

# 같이 쓰는 이모티콘은 이름을 바꾸거나 뺄 수 없어야 한다(남의 목록이다)
picker_source = io.open(_os.path.join(_REPO, "gui/emoji_picker.py"),
                        encoding="utf-8").read()
menu_part = picker_source.split("def contextMenuEvent", 1)[1]
check("전체 목록에서는 즐겨찾기에 넣기만 된다(남의 것을 건드리면 안 된다)",
      "즐겨찾기에 넣기" in menu_part and "if self._shared:" in menu_part)

# ---------- 2) 이모티콘 백업 대상 고르기 ----------
check("우리 서버에 이미 있는 것은 다시 안 옮긴다",
      not needs_backup({"url": f"{relay.SERVER}/files/aa/b.png"}))
check("남의 사이트에 있는 것은 옮긴다",
      needs_backup({"url": "https://example.com/a.png"}))
check("사설망 주소는 건드리지 않는다(각자 자기 공유기를 두드리게 된다)",
      not needs_backup({"url": "http://192.168.0.1/a.png"}))

# 보관함이 원래 주소를 기억하는가 - 같은 그림을 또 저장하려 할 때 알아보려면 필요하다
real_file = emoji_store.EMOJI_STORE_FILE
emoji_store.EMOJI_STORE_FILE = _os.path.join(
    _os.environ.get("TEMP", "."), "test_emojis.json")
try:
    if _os.path.exists(emoji_store.EMOJI_STORE_FILE):
        _os.remove(emoji_store.EMOJI_STORE_FILE)
    emoji_store.add_emoji(f"{relay.SERVER}/files/aa/웃음.png", "웃음",
                          source="https://example.com/원본.png")
    check("등록한 주소로 찾을 수 있다",
          emoji_store.has_emoji(f"{relay.SERVER}/files/aa/웃음.png"))
    check("**원래 주소로도 찾을 수 있다**(같은 그림을 두 번 저장하지 않게)",
          emoji_store.has_emoji("https://example.com/원본.png"))
    again, text = emoji_store.add_emoji(f"{relay.SERVER}/files/bb/다른.png", "또",
                                        source="https://example.com/원본.png")
    check(f"같은 원본을 또 저장하려 하면 막는다({text})", not again, text)

    emoji_store.add_emoji("https://example.com/옛날.png", "옛날")
    moved = emoji_store.replace_url("https://example.com/옛날.png",
                                    f"{relay.SERVER}/files/cc/옛날.png")
    saved = [e for e in emoji_store.load_emojis() if e["name"] == "옛날"][0]
    check(f"서버로 옮기면 주소가 바뀐다({saved['url'][-12:]})",
          moved and saved["url"].startswith(relay.SERVER), saved)
    check("옮겨도 원래 주소를 잃지 않는다", saved["from"] == "https://example.com/옛날.png", saved)
finally:
    if _os.path.exists(emoji_store.EMOJI_STORE_FILE):
        _os.remove(emoji_store.EMOJI_STORE_FILE)
    emoji_store.EMOJI_STORE_FILE = real_file

# ---------- 3) 연달아 한 같은 말에 번호 매기기 ----------
sync = ChatLogSync("irc", "test.invalid", 6697)
now = time.time()
seqs = [sync._seq_for("#a", "몽키", "ㅋㅋ", now),
        sync._seq_for("#a", "몽키", "ㅋㅋ", now + 1.0),
        sync._seq_for("#a", "몽키", "다른말", now + 1.1),
        sync._seq_for("#a", "몽키", "ㅋㅋ", now + 99)]
check(f"연달아 한 같은 말에 번호를 매긴다({seqs})", seqs == [0, 1, 0, 0], seqs)
check("한참 뒤에 한 같은 말은 다시 0부터(창이 지나면 겹칠 일이 없다)", seqs[3] == 0)

sync2 = ChatLogSync("irc", "test.invalid", 6697)
# 같은 대화를 본 사람은 같은 번호를 매겨야 한다 - 받은 시각이 조금 달라도
other = [sync2._seq_for("#a", "몽키", "ㅋㅋ", now + 0.3),
         sync2._seq_for("#a", "몽키", "ㅋㅋ", now + 1.2)]
check(f"같은 대화를 본 사람끼리 같은 번호를 매긴다({other})", other == seqs[:2], other)

# ---------- 4) 실제 서버와 주고받기 ----------
# **운영 서버에 기록·프로필을 남긴다.** 사람이 정한 때만(CHUPCHAT_LIVE=1) 돈다
alive = False
if _os.environ.get("CHUPCHAT_LIVE") == "1":
    try:
        with urllib.request.urlopen(f"{relay.SERVER}/logs", timeout=8) as response:
            alive = response.status == 200
    except (urllib.error.URLError, OSError, TimeoutError):
        alive = False
    if not alive:
        skipped.append("서버에 닿지 않아 실제 왕복 검사를 건너뜀")
else:
    skipped.append("운영 서버 왕복 검사는 CHUPCHAT_LIVE=1 일 때만 돈다")

if not alive:
    pass
else:
    stamp = f"{time.time():.3f}"
    host = f"test-{stamp}.invalid"
    live = ChatLogSync("irc", host, 6697)
    got = {}
    live.missed.connect(lambda channel, lines: got.update(channel=channel, lines=lines))

    live.record("#방", "몽키", "아무도 없을 때 한 말", now)
    live.record("#방", "두리", "이것도", now + 1)
    live.flush()
    wait_for(lambda: False, seconds=3)      # 올라갈 시간을 준다

    live.fetch("#방", now - 60)
    ok = wait_for(lambda: bool(got), seconds=20)
    texts = [line["text"] for line in got.get("lines", [])]
    check(f"올린 대화를 도로 받아온다({texts})",
          ok and "아무도 없을 때 한 말" in texts and "이것도" in texts, got)
    check("내가 보낸 것도 기록에 남는다(빠지면 남의 기록에 구멍이 생긴다)",
          "이것도" in texts, texts)

    got.clear()
    live.fetch("#방", now + 30)
    wait_for(lambda: bool(got), seconds=6)
    check("이미 다 본 뒤라면 아무것도 안 준다", not got.get("lines"), got)

    # 여럿이 같은 대화를 올려도 한 번만 남는가
    twin = ChatLogSync("irc", host, 6697)
    twin.record("#방", "몽키", "아무도 없을 때 한 말", now + 0.4)
    twin.record("#방", "두리", "이것도", now + 1.3)
    twin.flush()
    wait_for(lambda: False, seconds=3)
    got.clear()
    live.fetch("#방", now - 60)
    wait_for(lambda: bool(got), seconds=20)
    all_texts = [line["text"] for line in got.get("lines", [])]
    check(f"남이 같은 대화를 올려도 겹쳐 보이지 않는다({len(all_texts)}줄)",
          len(all_texts) == 2, all_texts)

    # ----- 프로필 -----
    face = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8"
            "BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    profiles = ProfileSync("irc", host, 6697)
    profiles.publish("몽키", face)
    wait_for(lambda: bool(load_tokens().get(relay.who_id("irc", host, 6697, "몽키"))),
             seconds=20)
    token = load_tokens().get(relay.who_id("irc", host, 6697, "몽키"), "")
    check(f"프로필을 올리면 표를 받아 적어둔다({token[:8]}...)", bool(token), token)

    # 접속해 있지 않은 사람의 얼굴을 본다 - 이 기능의 목적 그대로
    seen = {}
    watcher = ProfileSync("irc", host, 6697)
    watcher.profile_known.connect(lambda nick, avatar, display: seen.update(
        nick=nick, avatar=avatar))
    watcher.want(["몽키", "없는사람"])
    wait_for(lambda: bool(seen), seconds=20)
    check(f"그 사람이 없어도 얼굴을 받아온다({seen.get('nick')})",
          seen.get("nick") == "몽키" and seen.get("avatar") == face, seen)

    seen.clear()
    watcher.want(["몽키"])
    wait_for(lambda: False, seconds=3)
    check("한 번 받아온 사람은 다시 묻지 않는다(CTCP를 아껴 묻는 것과 같은 이유)",
          not seen, seen)

    # 남이 내 얼굴을 못 바꾼다
    stolen = urllib.request.Request(
        f"{relay.PROFILES_URL}/{relay.who_id('irc', host, 6697, '몽키')}",
        method="PUT",
        data=json.dumps({"nick": "가짜", "avatar": "AAAA"}).encode("utf-8"))
    try:
        urllib.request.urlopen(stolen, timeout=10)
        blocked = False
    except urllib.error.HTTPError as error:
        blocked = error.code == 403
    check("표 없이는 남의 얼굴을 못 바꾼다", blocked)

print("=== 검증 결과 (기록·프로필 중계) ===")
all_ok = True
for name, ok, *detail in checks:
    extra = f"  <- {detail[0]}" if detail and detail[0] and not ok else ""
    print(f"[{'OK' if ok else 'FAIL'}] {name}{extra}")
    all_ok = all_ok and ok
for note in skipped:
    print(f"[건너뜀] {note}")
print(f"\n검사 {len(checks)}개")
print("전체 통과:", all_ok)
_sys.exit(0 if all_ok else 1)

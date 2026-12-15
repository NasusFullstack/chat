"""IRC 아이콘 조각 전송 - 512바이트 제한 아래에서 실제로 살아남는지 검증"""
import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.path.dirname(_HERE)

import os, sys, socket, threading, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, _REPO)

import irc_protocol
from chat_core import events
from chat_core.constants import AVATAR_MAX_B64_CHARS
from chat_core.history_adapter import NullHistoryStore
from chat_core.session import build_session

fails = []


def check(label, cond, extra=""):
    print(("  OK   " if cond else "  FAIL ") + label + ("" if cond else f"  <- {extra}"))
    if not cond:
        fails.append(label)


LIMIT = irc_protocol.IRC_LINE_LIMIT
# 서버가 붙이는 프리픽스 최악의 경우를 흉내
WORST_PREFIX = ":" + "n" * 30 + "!" + "u" * 10 + "@" + "h" * 60 + " "


def new_session():
    sent, evs = [], []
    s = build_session("irc", "h", 1, sent.append, evs.append, history_store=NullHistoryStore())
    s.my_id = "me"
    s.joined_channels.add("#chan")
    s.active_channel = "#chan"
    return s, sent, evs


print("[1] 보내는 모든 줄이 512바이트 안에 들어가는가")
for size, label in ((144, "단색(실측)"), (188, "보통 아이콘(실측)"),
                    (1372, "최악 랜덤(실측)"), (AVATAR_MAX_B64_CHARS, "상한 2000자")):
    lines = irc_protocol.format_ctcp_avatar("#somewhatlongchannelname", "A" * size)
    worst = max(len(WORST_PREFIX + ln) + 2 for ln in lines)
    check(f"{label:20s} {len(lines)}조각, 최대 {worst}바이트", worst <= LIMIT, worst)

print("\n[2] 실제 아이콘 크기는 조각이 몇 개인가")
for size, label in ((144, "단색"), (188, "보통 아이콘")):
    n = len(irc_protocol.format_ctcp_avatar("#chan", "A" * size))
    check(f"{label} 은 한 조각으로 끝남", n == 1, n)

print("\n[3] 조각을 순서대로 받으면 원본이 복원되는가")
s, sent, evs = new_session()
original = "".join(chr(65 + i % 26) for i in range(1372))
s.publish_avatar_lines = None  # noqa - 존재 확인용 아님
from chat_core.protocols.irc import IrcProtocol
IrcProtocol()._send_avatar(s, "#chan", original)
check(f"여러 줄로 나가짐({len(sent)}줄)", len(sent) > 1, len(sent))

evs.clear()
for line in sent:
    # 서버가 중계하는 형태로 되돌려줌
    s.handle_incoming(irc_protocol.parse_line(f":friend!u@h {line}"))
avatars = [e for e in evs if isinstance(e, events.AvatarUpdated)]
check("다 모인 뒤에 한 번만 반영됨", len(avatars) == 1, len(avatars))
check("원본과 정확히 일치", avatars and avatars[0].avatar_b64 == original,
      (len(avatars[0].avatar_b64) if avatars else None, len(original)))

print("\n[4] 조각이 뒤섞여 도착해도 되는가")
s, sent, evs = new_session()
IrcProtocol()._send_avatar(s, "#chan", original)
lines = list(sent)
evs.clear()
for line in reversed(lines):
    s.handle_incoming(irc_protocol.parse_line(f":friend!u@h {line}"))
avatars = [e for e in evs if isinstance(e, events.AvatarUpdated)]
check("역순으로 와도 복원됨", len(avatars) == 1 and avatars[0].avatar_b64 == original,
      len(avatars))

print("\n[5] 조각이 하나 빠지면 - 아무 일도 안 일어나야 함")
s, sent, evs = new_session()
IrcProtocol()._send_avatar(s, "#chan", original)
lines = list(sent)
evs.clear()
for line in lines[:-1]:  # 마지막 조각 유실
    s.handle_incoming(irc_protocol.parse_line(f":friend!u@h {line}"))
check("아이콘 반영 안 됨", not [e for e in evs if isinstance(e, events.AvatarUpdated)], evs)
check("채팅으로도 안 샘", not [e for e in evs if isinstance(e, events.MessageReceived)], evs)

print("\n[6] 서버가 512에서 잘라버린 경우 - 채팅으로 새면 안 됨 (원래 버그)")
s, sent, evs = new_session()
old_style = irc_protocol.format_privmsg(
    "#chan", f"\x01{irc_protocol.AVATAR_CTCP_TAG} {'A' * 2000}\x01")
relayed = f":friend!u@h {old_style}"
truncated = relayed[:LIMIT - 2]
evs.clear()
s.handle_incoming(irc_protocol.parse_line(truncated))
msgs = [e for e in evs if isinstance(e, events.MessageReceived)]
check("잘린 쓰레기가 채팅에 안 뜸", len(msgs) == 0,
      f"{len(msgs)}건 샘: {msgs[0].text[:40] if msgs else ''}")
check("아이콘도 당연히 반영 안 됨",
      not [e for e in evs if isinstance(e, events.AvatarUpdated)], evs)

print("\n[7] 구버전 클라이언트가 보낸 옛 형식도 받아주는가")
s, sent, evs = new_session()
legacy = irc_protocol.format_privmsg("#chan", f"\x01{irc_protocol.AVATAR_CTCP_TAG} SGVsbG8=\x01")
evs.clear()
s.handle_incoming(irc_protocol.parse_line(f":oldfriend!u@h {legacy}"))
avatars = [e for e in evs if isinstance(e, events.AvatarUpdated)]
check("옛 형식 아이콘도 반영됨", len(avatars) == 1 and avatars[0].avatar_b64 == "SGVsbG8=",
      [(e.user_id, e.avatar_b64) for e in avatars])

print("\n[8] 미완성 전송이 쌓여도 메모리가 무한정 늘지 않는가")
s, sent, evs = new_session()
from chat_core.protocols.irc import MAX_PENDING_AVATARS
for i in range(MAX_PENDING_AVATARS + 20):
    # 항상 첫 조각만 보내서 영영 완성되지 않는 전송을 잔뜩 만듦
    line = f"\x01{irc_protocol.AVATAR_CTCP_TAG} id{i:03d} 1/3 XXXX\x01"
    s.handle_incoming(irc_protocol.parse_line(
        f":spam{i}!u@h " + irc_protocol.format_privmsg("#chan", line)))
check(f"미완성 버퍼가 {MAX_PENDING_AVATARS}건 근처로 제한됨",
      len(s.irc_avatar_chunks) <= MAX_PENDING_AVATARS + 1, len(s.irc_avatar_chunks))

print("\n[8-1] 조각 번호에 '²' 같은 글자가 와도 받는 쪽이 터지지 않는가")
# isdigit() 는 '²' 를 숫자로 치지만 int() 는 못 읽는다(ValueError). 남이 보낸 한 줄이다
s, sent, evs = new_session()
odd = irc_protocol.format_privmsg("#chan", f"\x01{irc_protocol.AVATAR_CTCP_TAG} t1 \u00b2/\u00b2 QUJD\x01")
try:
    s.handle_incoming(irc_protocol.parse_line(f":odd!u@h {odd}"))
    crashed = ""
except ValueError as e:
    crashed = str(e)
check("이상한 조각 번호에도 예외가 안 남", not crashed, crashed)
check("채팅으로도 안 샘", not [e for e in evs if isinstance(e, events.MessageReceived)], evs)
check("모양이 틀린 조각은 옛 형식 아이콘으로도 받지 않음(C-C03)",
      irc_protocol.parse_ctcp_avatar(f"\x01{irc_protocol.AVATAR_CTCP_TAG} t1 \u00b2/\u00b2 QUJD\x01") is None)
check("옛 형식(base64 하나)은 그대로 받음",
      irc_protocol.parse_ctcp_avatar(f"\x01{irc_protocol.AVATAR_CTCP_TAG} QUJD\x01") == ("legacy", 1, 1, "QUJD"))

print("\n[8-2] 같은 전송 번호에 총수가 다른 조각이 섞여도 터지지 않는가(C-C03)")
s, sent, evs = new_session()
tag = irc_protocol.AVATAR_CTCP_TAG
try:
    for frame in (f"\x01{tag} mix 1/2 QUJD\x01", f"\x01{tag} mix 3/3 QUJD\x01",
                  f"\x01{tag} mix 2/3 QUJD\x01"):
        s.handle_incoming(irc_protocol.parse_line(
            f":mix!u@h " + irc_protocol.format_privmsg("#chan", frame)))
    crashed = ""
except KeyError as e:
    crashed = repr(e)
check("총수가 섞여도 KeyError 없음", not crashed, crashed)
check("다 모이지 않은 것은 아이콘으로 안 씀", "mix" not in s.avatars, s.avatars.get("mix"))
s, sent, evs = new_session()
s.handle_incoming(irc_protocol.parse_line(
    ":big!u@h " + irc_protocol.format_privmsg("#chan", f"\x01{tag} big 1/999 QUJD\x01")))
check("조각 수가 터무니없으면(999) 모으지도 않음", not s.irc_avatar_chunks, s.irc_avatar_chunks)

print("\n[8-3] VERSION 물음은 틀이 있을 때만, 같은 사람에게 3초에 한 번(C-C04)")
s, sent, evs = new_session()
s.handle_incoming(irc_protocol.parse_line(":두리!u@h PRIVMSG #chan :version"))
said = [e.text for e in evs if isinstance(e, events.MessageReceived)]
check("채팅으로 친 version 은 그냥 말로 보임", said == ["version"], said)
check("채팅으로 친 version 에는 답하지 않음", not [x for x in sent if "NOTICE" in str(x)], sent)
sent.clear()
for who in ("두리", "두리", "세리"):
    s.handle_incoming(irc_protocol.parse_line(f":{who}!u@h PRIVMSG me :\x01VERSION\x01"))
replies = [str(x) for x in sent if "NOTICE" in str(x)]
check("같은 사람이 연달아 물으면 한 번만, 다른 사람에게는 따로 답함",
      len(replies) == 2 and "두리" in replies[0] and "세리" in replies[1], replies)

print("\n[8-4] 남이 보낸 /me 가 보이고, 긴 /me 는 조각마다 틀을 씌움(C-C05)")
from chat_core import commands as _commands  # noqa: E402
s, sent, evs = new_session()
s.handle_incoming(irc_protocol.parse_line(":두리!u@h PRIVMSG #chan :\x01ACTION 춤춘다\x01"))
acts = [(e.kind, e.text) for e in evs if isinstance(e, events.MessageReceived)]
check("남의 /me 가 행동으로 보임", acts == [("action", "춤춘다")], acts)
sent.clear()
s.protocol.send_chat(s, "#chan", _commands.format_action("가" * 300))
frames = [irc_protocol.parse_line(str(x)).trailing for x in sent if str(x).startswith("PRIVMSG")]
check(f"긴 /me 는 {len(frames)}조각 모두 \\x01ACTION …\\x01",
      len(frames) >= 2 and all(f.startswith("\x01ACTION ") and f.endswith("\x01") for f in frames)
      and all(len(irc_protocol.encode_line(irc_protocol.format_privmsg("#chan", f))) <= 512
              for f in frames), [f[:12] + "…" + f[-3:] for f in frames])

print("\n[8-6] 이름 목록을 모으는 사이(353~366) 들고 나간 사람이 맞게 남는가(C-C17·C-C27)")
s, sent, evs = new_session()
for line in (":irc.example 353 me = #chan :me 두리 세리",
             ":새사람!u@h JOIN #chan",
             ":두리!u@h PART #chan",
             ":세리!u@h NICK 세리2",
             ":irc.example 366 me #chan :End of /NAMES list."):
    s.handle_incoming(irc_protocol.parse_line(line))
check("들어온 사람·나간 사람·바뀐 이름이 반영됨",
      s.members.get("#chan") == {"me", "새사람", "세리2"}, s.members.get("#chan"))
s.handle_incoming(irc_protocol.parse_line(":irc.example 353 me = #chan :me 옛사람"))
s.handle_incoming(irc_protocol.parse_line(":me!u@h PART #chan"))
s.handle_incoming(irc_protocol.parse_line(":irc.example 366 me #chan :End of /NAMES list."))
check("나간 뒤 늦게 온 목록이 방을 되살리지 않음", "#chan" not in s.members, s.members.get("#chan"))
s.handle_incoming(irc_protocol.parse_line(":irc.example 353 me = #남의방 :a b"))
s.handle_incoming(irc_protocol.parse_line(":irc.example 366 me #남의방 :End of /NAMES list."))
check("안 들어간 방을 /names 로 봐도 내 방 목록에 안 생김", "#남의방" not in s.members, list(s.members))


class _Falsy(NullHistoryStore):
    def __len__(self):
        return 0


_fs = _Falsy()
check("비어 보이는 저장소를 넘겨도 그대로 쓴다(C-C28)",
      build_session("irc", "h", 1, lambda p: None, lambda e: None, history_store=_fs)._history is _fs)

print("\n[8-5] 숫자 응답은 세 자리만, 긴 공지·귓속말은 보내지 않고 알림(C-C29·C-C23)")
s, sent, evs = new_session()
try:
    s.handle_incoming(irc_protocol.parse_line(":irc.example 0401 me :이상한 숫자"))
    s.handle_incoming(irc_protocol.parse_line(":irc.example " + "4" * 5000 + " me :아주 긴 숫자"))
    crashed = ""
except ValueError as e:
    crashed = str(e)[:80]
check("세 자리가 아닌 숫자 명령도 예외 없음", not crashed, crashed)
sent.clear()
evs.clear()
s.protocol._cmd_msg(s, "#chan", "두리 " + "가" * 200)
s.protocol._cmd_notice(s, "#chan", "나" * 200)
errors = [e.text for e in evs if isinstance(e, events.CommandError)]
check("한 줄을 넘는 귓속말·공지는 안 보내고 알림",
      not [x for x in sent if str(x).startswith(("PRIVMSG", "NOTICE"))] and len(errors) == 2, (sent, errors))
sent.clear()
s.protocol._cmd_msg(s, "#chan", "두리 짧은 말")
check("짧은 귓속말은 그대로 감", [str(x) for x in sent] == ["PRIVMSG 두리 :짧은 말"], sent)

print("\n[9] 엄격한 서버(512에서 자름)와 실제 왕복")


class StrictServer(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.privmsgs = []
        self.running = True

    def run(self):
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        conn.settimeout(8)
        buf = b""
        try:
            while self.running:
                data = conn.recv(4096)
                if not data:
                    return
                buf += data
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    raw = raw.rstrip(b"\r")
                    if len(raw) + 2 > LIMIT:      # 실제 서버처럼 잘라냄
                        raw = raw[:LIMIT - 2]
                    line = raw.decode("utf-8", "replace")
                    if line.startswith("PRIVMSG "):
                        self.privmsgs.append(line)
        except (OSError, socket.timeout):
            return

    def stop(self):
        self.running = False
        try:
            self.sock.close()
        except OSError:
            pass


srv = StrictServer()
srv.start()
sock = socket.create_connection(("127.0.0.1", srv.port), timeout=5)
s, sent, evs = new_session()
IrcProtocol()._send_avatar(s, "#chan", original)
for line in sent:
    sock.sendall((line + "\r\n").encode("utf-8"))
time.sleep(0.8)
sock.close()

check("서버가 모든 조각을 안 자르고 받음", len(srv.privmsgs) == len(sent),
      (len(srv.privmsgs), len(sent)))
check("받은 줄이 보낸 줄과 완전히 동일(잘림 없음)", srv.privmsgs == sent,
      "일부가 잘림")

# 받은 그대로 다시 파싱해서 복원되는지
s2, _, evs2 = new_session()
for line in srv.privmsgs:
    s2.handle_incoming(irc_protocol.parse_line(f":friend!u@h {line}"))
restored = [e for e in evs2 if isinstance(e, events.AvatarUpdated)]
check("엄격한 서버를 거쳐도 아이콘이 원본 그대로 복원됨",
      len(restored) == 1 and restored[0].avatar_b64 == original,
      len(restored))
srv.stop()

print()
if fails:
    print(f"실패 {len(fails)}건: {fails}")
    sys.exit(1)
print("전부 통과")

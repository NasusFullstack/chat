"""A-016 - 바뀐 규칙에 헷갈리지 않게: 마우스를 올리면 뜨는 설명과 막힐 때 「왜 + 어떻게」.

사용자 결정(12-16): 추천대로 바꾸되, 예전 사용자가 헷갈리지 않게 미리 알 수 있는 곳에는 설명을
달고, 막히면 왜 안 되는지와 해결 방법을 알린다. 여기서는 그 설명·안내가 실제로 뜨는지 본다.

- 7번: 로그인 때 예전 이모티콘을 바깥 주소에서 저절로 옮기지 않는다. 보관함의 단추를 누르고
  「IP 가 남는다」 확인 창에 「예」를 했을 때만 옮긴다
- 8번: 암호화(SSL) 없는 접속에서 채널 비밀번호를 보내지 않는다
- 11번: 방 이름 칸에 쉼표(여러 방)·띄어쓰기(열쇠)를 넣으면 보내지 않는다
- 헷갈림 막기: 로그아웃 때 비운 비밀번호, 「(확인 안 됨)」 줄, 아이콘 보관 거절

받는 일은 전부 가짜가 기록만 한다 - 아무 데도 접속하지 않는다.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, REPO)
_data = tempfile.TemporaryDirectory()
os.environ.setdefault("CHUPCHAT_DATA_DIR", _data.name)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import emoji_store  # noqa: E402
import gui_client as g  # noqa: E402
import irc_protocol  # noqa: E402
from chat_core import constants, events  # noqa: E402
from chat_core.session import build_session  # noqa: E402
import gui.emoji_backup as emoji_backup  # noqa: E402
from gui import emoji_picker  # noqa: E402
from gui.pages import channel_page, login_page  # noqa: E402
from gui import main_window as mw  # noqa: E402

checks = []


def check(name, passed, detail=""):
    checks.append((name, passed, detail))
    print(f"[{'OK' if passed else 'FAIL'}] {name}", flush=True)


# 옮기기가 진짜로 바깥 주소를 받으러 가지 않게 - 받으려 한 주소만 적는다
downloads = []
emoji_backup.EmojiBackup._download = lambda self, url: downloads.append(url)


class RecordingFetcher:
    def __init__(self):
        self.asked = []

    def fetch(self, url, on_done, limit=0):
        self.asked.append(url)


emoji_store.EMOJI_STORE_FILE = os.path.join(_data.name, "a016_emojis.json")
OUTSIDE = "https://example.com/old/e1.png"
OWN = "https://jsserv.pdlab.kr/files/" + "a1" * 12 + "/e2.png"

# ---------- 7) 예전 이모티콘 옮기기는 사람이 눌렀을 때만 ----------
router_src = open(os.path.join(REPO, "gui", "event_router.py"), encoding="utf-8").read()
check("로그인 때 저절로 옮기지 않는다(event_router 에 부르는 줄이 없다)",
      "view.back_up_emojis()" not in router_src)

emoji_store.add_emoji(OWN, "우리것")
picker = emoji_picker.EmojiPicker(None, fetcher=RecordingFetcher(), group="")
check("바깥 주소 이모티콘이 없으면 옮기기 단추를 안 보인다", not picker.backup_btn.isVisibleTo(picker))
picker.close()

emoji_store.add_emoji(OUTSIDE, "옛것")
check("옮길 후보는 바깥 주소로만 남은 것(1개)", emoji_backup.count_candidates() == 1)
picker = emoji_picker.EmojiPicker(None, fetcher=RecordingFetcher(), group="")
check("바깥 주소 이모티콘이 있으면 단추가 보인다", picker.backup_btn.isVisibleTo(picker))
check("단추 글에 개수가 있다", "1개" in picker.backup_btn.text(), picker.backup_btn.text())
check("단추에 마우스를 올리면 설명이 뜬다(예전엔 저절로 옮겼다는 것까지)",
      picker.backup_btn.toolTip() == emoji_picker.BACKUP_TIP and "저절로" in emoji_picker.BACKUP_TIP)

asked = []
requested = []
picker.backup_requested.connect(lambda: requested.append(1))
g.themed_question = lambda parent, title, text: (asked.append(text), False)[1]
picker.backup_btn.click()
check("누르면 먼저 「IP 주소가 남는다」고 묻는다", asked and "IP 주소가 남습니다" in asked[0], asked)
check("「아니오」면 옮기지 않는다", requested == [])
g.themed_question = lambda parent, title, text: (asked.append(text), True)[1]
picker.backup_btn.click()
check("「예」면 옮기기를 부탁한다", requested == [1])
check("부탁한 뒤 단추는 「옮기는 중」으로 잠긴다",
      not picker.backup_btn.isEnabled() and picker.backup_btn.text() == emoji_picker.BACKUP_RUNNING_TEXT)
picker._switch(True)
check("전체 칸에서는 옮기기 단추를 안 보인다", not picker.backup_btn.isVisibleTo(picker))
picker.close()

backup = emoji_backup.EmojiBackup()
started = []
backup.started.connect(started.append)
check("옮기기를 시작하면 개수를 돌려준다", backup.start_later() == 1 and started == [1])
check("도는 중에 또 누르면 겹쳐 시작하지 않는다", backup.start_later() == 0 and backup.running)
check("시작하자마자 받으러 가지는 않는다(잠깐 뒤 하나씩)", downloads == [])

# ---------- 8·11) 방 이름 칸과 채널 비밀번호 ----------
sent, seen = [], []
s = build_session("irc", "irc.example", 6667, transport=sent.append, on_event=seen.append)
s.my_id = "me"
s.transport_encrypted = False
s.join_channel("#비밀", "열쇠")
failed = [e for e in seen if isinstance(e, events.ChannelJoinFailed)]
check("암호화 없는 접속에서는 채널 비밀번호를 보내지 않는다", sent == [], sent)
check("막으면 왜·어떻게를 알린다(입장 실패 안내)",
      failed and failed[0].text == constants.PLAIN_KEY_BLOCKED_TEXT, failed)
check("막은 열쇠는 기억하지도 않는다", s.channel_key("#비밀") == "")
s.create_channel("#비밀", "열쇠")
check("만들기(IRC 는 들어가기와 같다)도 막는다", sent == [])
s.send_message("#일반", "/join #비밀 열쇠")
check("/join #방 열쇠 로 쳐도 막는다", not any("JOIN" in x for x in sent), sent)
s.join_channel("#일반")
check("열쇠 없는 방은 암호화 없이도 그대로 들어간다", any(x.startswith("JOIN #일반") for x in sent), sent)

sent.clear()
seen.clear()
s.transport_encrypted = True
s.join_channel("#비밀", "열쇠")
check("암호화된 접속이면 열쇠를 보낸다", sent == ["JOIN #비밀 열쇠"], sent)

for raw, want in (("#a,#b", irc_protocol.MULTI_CHANNEL_TEXT),
                  ("a, b", irc_protocol.MULTI_CHANNEL_TEXT),
                  ("#방 열쇠", irc_protocol.SPACE_IN_CHANNEL_TEXT)):
    sent.clear()
    seen.clear()
    s.join_channel(raw)
    failed = [e for e in seen if isinstance(e, events.ChannelJoinFailed)]
    check(f"방 이름 {raw!r} 는 보내지 않고 이유를 알린다",
          sent == [] and failed and failed[0].text == want, (sent, failed))
check("평범한 방 이름은 문제없다",
      irc_protocol.channel_name_problem(" #친구들 ") == "" and irc_protocol.channel_name_problem("일반") == "")

# 채널 비밀번호가 틀려 거절(475)되면 영어 서버 글 대신 왜·어떻게(다른 아이디로 다시 로그인하면 안 잇는다)
seen.clear()
s.handle_incoming(irc_protocol.parse_line(":irc.example 475 me #비밀 :Cannot join channel (+k)"))
failed = [e for e in seen if isinstance(e, events.ChannelJoinFailed)]
check("채널 비밀번호 거절(475)은 우리 말로 왜·어떻게를 알린다",
      failed and failed[0].text == irc_protocol.BAD_CHANNEL_KEY_TEXT
      and "「채널 비밀번호」" in failed[0].text, failed)
seen.clear()
s.handle_incoming(irc_protocol.parse_line(":irc.example 473 me #초대 :Cannot join channel (+i)"))
failed = [e for e in seen if isinstance(e, events.ChannelJoinFailed)]
check("다른 입장 거절은 서버 글 그대로(예전과 같다)",
      failed and failed[0].text == "Cannot join channel (+i)", failed)

srv_sent, srv_seen = [], []
server = build_session("server", "chupchat", 0, transport=srv_sent.append, on_event=srv_seen.append)
check("서버 채팅에는 IRC 방 이름 규칙(쉼표)이 없다",
      getattr(server.protocol, "channel_name_problem", None) is None)

# 안내 글의 「…」 는 화면에 실제로 있는 단추·칸 이름이어야 한다(없는 이름을 지어내면 더 헷갈린다)
page = channel_page.ChannelPage(lambda action: None, lambda: None)
lpage = login_page.LoginPage(lambda mode: None, lambda: None)
check("안내의 「← 로그인 화면으로」는 진짜 단추 이름",
      f"「{page.back_btn.text()}」" in constants.PLAIN_KEY_BLOCKED_TEXT, page.back_btn.text())
check("안내의 「SSL 암호화 사용」은 진짜 체크 이름",
      lpage.ssl_checkbox.text().startswith("SSL 암호화 사용")
      and "「SSL 암호화 사용」" in constants.PLAIN_KEY_BLOCKED_TEXT)
check("「채널 비밀번호」 칸이 채널 화면에 있다", "채널 비밀번호" in page.key_input.placeholderText())

# ---------- 마우스를 올리면 뜨는 설명 ----------
for name, widget in (("채널명 칸", page.channel_input), ("채널 비밀번호 칸", page.key_input),
                     ("SSL 체크", lpage.ssl_checkbox)):
    check(f"{name}에 설명이 있다", bool(widget.toolTip().strip()), widget.toolTip())
check("채널명 칸 설명에 「한 번에 하나」가 있다", "쉼표" in page.channel_input.toolTip())
check("채널 비밀번호 칸 설명에 「SSL 일 때만」이 있다", "SSL" in page.key_input.toolTip())
check("로그인 화면은 IRC 로 열린다", lpage.protocol_combo.currentData() == "irc")
check("IRC 비밀번호 칸에 설명이 있다", "SSL" in lpage.pw_input.toolTip(), lpage.pw_input.toolTip())
check("비밀번호 칸 설명에 「바꾸면 비운다」가 있다(IRC)",
      login_page.PASSWORD_CLEARS_TIP in lpage.pw_input.toolTip())
lpage.pw_input.setText("secret")
lpage.host_input.textEdited.emit("other.example")
check("접속할 곳을 사람이 바꾸면 정말로 비운다(설명과 같다)", lpage.pw_input.text() == "")
# 시험에서는 막아 둔 서버 채팅도 열려 있다(run_all 의 CHUPCHAT_OPEN_ALL)
lpage.protocol_combo.setCurrentIndex(lpage.protocol_combo.findData("server"))
check("서버 채팅 비밀번호 칸에도 「바꾸면 비운다」 설명",
      lpage.protocol_combo.currentData() == "server"
      and lpage.pw_input.toolTip() == login_page.PASSWORD_CLEARS_TIP,
      (lpage.protocol_combo.currentData(), lpage.pw_input.toolTip()))
lpage.protocol_combo.setCurrentIndex(lpage.protocol_combo.findData("irc"))

# ---------- 창 전체: 로그아웃·놓친 대화·아이콘 거절·옮기기 알림 ----------
w = g.MainWindow()
w.show()
w._go_to_login()
app.processEvents()
w.login_page.pw_input.setText("secret")
w._handle_back_to_login()
app.processEvents()
check("로그아웃 때 비밀번호 칸을 비우면 왜·어떻게를 알린다",
      w.login_page.status_label.text() == mw.LOGOUT_PASSWORD_CLEARED_TEXT, w.login_page.status_label.text())
w._handle_back_to_login()
app.processEvents()
check("비울 비밀번호가 없었으면 알리지 않는다", w.login_page.status_label.text() == "")

notes = []
w.chat_page.add_channel("#일반")
w.chat_page.append_system = lambda channel, text, ts=0.0: notes.append(text)
w._show_missed("#일반", [{"sender": "a", "text": "안녕", "ts": 1.0, "seen": 2},
                        {"sender": "b", "text": "수상한 말", "ts": 2.0, "seen": 1}])
check("「(확인 안 됨)」 줄이 있으면 뜻을 한 번 풀어 준다",
      any(t.startswith("(확인 안 됨) b") for t in notes) and notes.count(mw.UNVOUCHED_NOTE_TEXT) == 1, notes)
notes.clear()
w._show_missed("#일반", [{"sender": "a", "text": "안녕", "ts": 1.0, "seen": 2}])
check("모두 확인된 줄이면 풀이를 안 붙인다", mw.UNVOUCHED_NOTE_TEXT not in notes, notes)

notes.clear()
w._profile_refused(403, "이 자리는 다른 사람이 쓰고 있습니다")
check("아이콘 보관이 거절(403)되면 왜·어떻게를 알린다",
      notes == [mw.PROFILE_LOCKED_TEXT] and "「프로필 표 되돌리기」" in mw.PROFILE_LOCKED_TEXT, notes)
notes.clear()
w._profile_refused(507, "프로필 보관 자리가 꽉 찼습니다")
check("다른 거절은 서버 문구를 그대로 붙인다", notes and "꽉 찼습니다" in notes[0], notes)

notes.clear()
downloads.clear()
w.back_up_emojis()
check("옮기기를 누르면 시작을 채팅에 알린다", notes and "1개를 서버로 옮기는 중" in notes[0], notes)
w.back_up_emojis()
check("도는 중에 또 누르면 「이미 옮기는 중」", len(notes) == 2 and "이미 옮기는 중" in notes[1], notes)
notes.clear()
w._emoji_backup_done(0, 1)
check("하나도 못 옮겼으면 왜·어떻게를 알린다(예전엔 조용했다)",
      notes and "원래 사이트에서 그림을 찾지 못했어요" in notes[0] and "다시 눌러" in notes[0], notes)

# 채팅 화면 「채널 추가」: 암호화 없는 접속이면 비밀번호를 묻는 자리에서 미리 알리고, 막히면
# 채팅 화면에는 없는 「← 로그인 화면으로」까지 가는 길을 더한 글로 경고한다
plain_sent = []
w.session = build_session("irc", "irc.example", 6667, transport=plain_sent.append,
                          on_event=w._on_domain_event)
w.session.my_id = "me"
w.session.transport_encrypted = False
asked_labels = []
answers = iter([("#비밀", True), ("1234", True)])
g.themed_get_text = lambda parent, title, label, *a: (asked_labels.append(label), next(answers))[1]
warned = []
w.warn = lambda title, text: warned.append((title, text))
w.stack.setCurrentWidget(w.chat_page)
w._handle_add_channel()
check("암호화 없는 접속이면 비밀번호를 묻는 자리에서 「보내지 않아요」를 미리 알린다",
      len(asked_labels) == 2 and "보내지 않아요" in asked_labels[1], asked_labels)
check("채팅 화면에서 막히면 「로그아웃」으로 가는 길까지 알린다(진짜 단추 이름)",
      warned == [("채널 입장 실패", constants.PLAIN_KEY_BLOCKED_CHAT_TEXT)]
      and f"「{w.chat_page.logout_btn.text()}」" in constants.PLAIN_KEY_BLOCKED_CHAT_TEXT
      and f"「{w.chat_page.avatar_btn.text()}」" in constants.PLAIN_KEY_BLOCKED_CHAT_TEXT
      and plain_sent == [], (warned, plain_sent))

print("\n=== 검증 결과 (A-016 헷갈림 막기) ===")
all_ok = True
for name, passed, *detail in checks:
    if not passed:
        print(f"[FAIL] {name}  <- {detail[0] if detail else ''}")
    all_ok = all_ok and passed
print(f"\n검사 {len(checks)}개")
print("전체 통과:", all_ok)
sys.exit(0 if all_ok else 1)

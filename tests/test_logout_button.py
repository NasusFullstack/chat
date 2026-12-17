"""A-017 - 채팅 화면 「로그아웃」: 한 번 묻고, 「예」일 때만 끊고 로그인 화면으로 간다.

예전에는 채팅 화면에서 로그인 화면으로 가는 길이 없었다. 이름·서버·암호화를 바꾸려면
채널을 전부 나가 채널 화면의 「← 로그인 화면으로」를 눌러야 했다.

- 단추는 「프로필 변경」 바로 밑(같은 모양)
- 누르면 묻는다. 「아니오」면 아무것도 안 바뀐다
- 「예」면 서버에 나간다고 알리고(QUIT) 로그인 화면으로 간다. 그 자리에서 알아서 다시
  들어가지 않는다. 들어가 있던 채널 기억은 지우지 않는다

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

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import channel_store  # noqa: E402
import gui_client as g  # noqa: E402
from chat_core.session import build_session  # noqa: E402
from gui import main_window as mw  # noqa: E402

checks = []


def check(name, passed, detail=""):
    checks.append((name, passed, detail))
    print(f"[{'OK' if passed else 'FAIL'}] {name}", flush=True)


HOST, PORT, NICK = "irc.example.org", 6697, "monkey7"

w = g.MainWindow()
w.resize(1060, 720)
w.show()
sent = []
w.session = build_session("irc", HOST, PORT, transport=sent.append, on_event=w._on_domain_event)
w.session.my_id = NICK
w._host, w._port = HOST, PORT
w.chat_page.add_channel("#일반")
w.stack.setCurrentWidget(w.chat_page)
channel_store.save(HOST, PORT, NICK, ["#일반", "#잡담"])
app.processEvents()

page = w.chat_page
btn = page.logout_btn
check("채팅 화면에 「로그아웃」 단추가 보인다", btn.isVisible() and btn.text() == "로그아웃", btn.text())
check("「프로필 변경」과 같은 모양", btn.objectName() == page.avatar_btn.objectName() == "secondary",
      (btn.objectName(), page.avatar_btn.objectName()))
top_of_btn = btn.mapTo(w, QPoint(0, 0)).y()
bottom_of_avatar = page.avatar_btn.mapTo(w, QPoint(0, page.avatar_btn.height())).y()
check("「프로필 변경」 바로 밑에 붙어 있다",
      0 < top_of_btn - bottom_of_avatar <= 12
      and btn.mapTo(w, QPoint(0, 0)).x() == page.avatar_btn.mapTo(w, QPoint(0, 0)).x(),
      (top_of_btn, bottom_of_avatar))
check("마우스를 올리면 무엇을 하는지 알린다", "로그인 화면" in btn.toolTip(), btn.toolTip())

# ---------- 「아니오」: 아무것도 안 바뀐다 ----------
asked = []
g.themed_question = lambda parent, title, text: (asked.append((title, text)), False)[1]
session_before = w.session
QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
app.processEvents()
check("누르면 먼저 묻는다(바로 끊지 않는다)", asked == [("로그아웃", mw.LOGOUT_CONFIRM_TEXT)], asked)
check("「아니오」면 채팅 화면 그대로·연결 그대로",
      w.stack.currentWidget() is page and w.session is session_before and w.session.my_id == NICK
      and not w._intentional_close and not any("QUIT" in str(line) for line in sent),
      (w.stack.currentWidget(), w.session.my_id, sent))

# ---------- 「예」: 끊고 로그인 화면으로 ----------
asked.clear()
g.themed_question = lambda parent, title, text: (asked.append((title, text)), True)[1]
w.login_page.pw_input.setText("secret")
QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
app.processEvents()
check("「예」면 로그인 화면으로 간다", w.stack.currentWidget() is w.login_page, w.stack.currentWidget())
check("서버에 나간다고 알린다(QUIT)", any("QUIT" in str(line) for line in sent), sent)
check("일부러 끊은 것이라 다시 붙지 않는다", w._intentional_close is True)
check("로그인 화면에서 알아서 다시 들어가지 않는다", w._auto_login_suppressed is True)
check("세션을 새로 비운다(이전 이름이 남지 않는다)", w.session is not session_before and not w.session.my_id,
      w.session.my_id)
check("채팅 화면을 비운다", list(page.channels()) == [], list(page.channels()))
check("로그인 칸 비밀번호를 비우고 왜인지 알린다(「← 로그인 화면으로」와 같은 길)",
      w.login_page.pw_input.text() == ""
      and w.login_page.status_label.text() == mw.LOGOUT_PASSWORD_CLEARED_TEXT,
      w.login_page.status_label.text())
check("들어가 있던 채널 기억은 그대로(다음에 들어오면 다시 들어간다)",
      channel_store.load(HOST, PORT, NICK) == ["#일반", "#잡담"], channel_store.load(HOST, PORT, NICK))
check("묻는 글이 그 약속을 말한다", "기억해 두었다가" in mw.LOGOUT_CONFIRM_TEXT
      and "로그인 화면" in mw.LOGOUT_CONFIRM_TEXT)

print("\n=== 검증 결과 (A-017 채팅 화면 로그아웃) ===")
all_ok = True
for name, passed, *detail in checks:
    if not passed:
        print(f"[FAIL] {name}  <- {detail[0] if detail else ''}")
    all_ok = all_ok and passed
print(f"\n검사 {len(checks)}개")
print("전체 통과:", all_ok)
w._intentional_close = True
w.close()
sys.exit(0 if all_ok else 1)

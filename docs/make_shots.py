"""포트폴리오·소개 페이지용 PC 앱 미리보기 그림 3장을 만든다.

실행: .venv\\Scripts\\python.exe docs\\make_shots.py <그림을 둘 폴더>   (저장소 루트에서)

만드는 것:
    1_pc_chat.png      채팅 화면
    2_pc_login.png     로그인 화면
    3_pc_profile.png   프로필 변경(16x16 픽셀 아이콘 그리기) 창

docs/make_screenshot.py 와 같은 방식이다 - **오프스크린으로 찍으면 안 되고**(한글이 네모로
나온다) 진짜 창을 띄우므로 화면에 창이 잠깐 떴다 사라진다.

## 진짜 자료가 새지 않게 한 것
- 앱이 읽고 쓰는 모든 파일(로그인 정보·서버 목록·아이콘·기록)은 `CHUPCHAT_DATA_DIR` 한
  곳에 모인다(app_paths.py). 이 스크립트는 **import 하기 전에** 그것을 새 임시 폴더로 돌려서,
  이 PC에 저장된 진짜 로그인·서버·대화가 화면에 올라올 길을 없앤다.
- 어떤 서버에도 붙지 않는다. 파이썬 소켓과 Qt 네트워크(소켓·HTTP·웹소켓)를 전부 막아 두고,
  막힌 시도가 있었으면 끝에 알린다(있으면 안 된다).
- 화면에 나오는 이름·서버 주소는 전부 지어낸 것이다(몽키, 앨리스, irc.example.org 등).
"""
import base64
import datetime
import os
import shutil
import socket
import sys
import tempfile

# 1) 앱 모듈을 import 하기 전에 데이터 폴더부터 비운 임시 폴더로 돌린다
_DATA_DIR = tempfile.mkdtemp(prefix="chupchat_shots_")
os.environ["CHUPCHAT_DATA_DIR"] = _DATA_DIR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

if len(sys.argv) < 2:
    sys.exit("사용법: python docs/make_shots.py <그림을 둘 폴더>")
OUT_DIR = os.path.abspath(sys.argv[1])
os.makedirs(OUT_DIR, exist_ok=True)

# 2) 네트워크 전부 막기 - 막힌 시도는 모아 두었다가 끝에 알린다
BLOCKED: list[str] = []


def _deny(*args, **kwargs):
    BLOCKED.append(repr(args[:2]))
    raise OSError("make_shots: 네트워크 사용 금지")


socket.getaddrinfo = _deny
socket.socket.connect = _deny
socket.create_connection = _deny

from PySide6 import QtNetwork, QtWebSockets  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QColor, QIcon, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def _blocked_call(self, *args, **kwargs):
    BLOCKED.append("qt")


for _cls in (QtNetwork.QAbstractSocket, QtNetwork.QTcpSocket, QtNetwork.QSslSocket):
    _cls.connectToHost = _blocked_call
QtNetwork.QSslSocket.connectToHostEncrypted = _blocked_call
for _name in ("get", "post", "put", "head", "deleteResource", "sendCustomRequest"):
    setattr(QtNetwork.QNetworkAccessManager, _name, _blocked_call)
QtWebSockets.QWebSocket.open = _blocked_call

app = QApplication([])
import gui_client as g  # noqa: E402
import server_registry  # noqa: E402
from gui.theme import UNREAD_TINT_ALPHA_IDLE  # noqa: E402

app.setStyleSheet(g.STYLE_SHEET)


def pump(rounds: int = 30):
    import time
    for _ in range(rounds):
        app.processEvents()
        time.sleep(0.02)


def save(pixmap, name: str):
    path = os.path.join(OUT_DIR, name)
    pixmap.save(path, "PNG")
    print(f"{name}  {pixmap.width()}x{pixmap.height()}")


# ---------------------------------------------------------------- 가짜 픽셀 아이콘
# 16x16. X 는 바탕색, E 는 눈, P 는 코, M 은 주둥이(밝은 곳)
_CAT = [
    "................",
    "..XX........XX..",
    "..XXX......XXX..",
    "..XXXXXXXXXXXX..",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXEEXXXXXXEEXX.",
    ".XXEEXXXXXXEEXX.",
    ".XXXXXXXXXXXXXX.",
    ".XXXXXXPPXXXXXX.",
    ".XXXXXXXXXXXXXX.",
    "..XXXXXXXXXXXX..",
    "...XXXXXXXXXX...",
    "................",
    "................",
    "................",
]
_MONKEY = [
    "................",
    "................",
    "...XXXXXXXXXX...",
    "..XXXXXXXXXXXX..",
    ".XXXXXXXXXXXXXX.",
    "XXXXMMMMMMMMXXXX",
    "XXXMMEEMMEEMMXXX",
    "XXXMMEEMMEEMMXXX",
    "XXXXMMMMMMMMXXXX",
    ".XXXMMMPPMMMXXX.",
    "..XXMMMMMMMMXX..",
    "...XXXMMMMXXX...",
    "....XXXXXXXX....",
    "................",
    "................",
    "................",
]


def make_icon(sprite, body: str, muzzle: str = "#f3dcb0") -> str:
    """도트 그림 한 장을 PNG 로 만들어 base64 글자로 돌려준다(앱이 쓰는 모양 그대로)."""
    colors = {"X": QColor(body), "E": QColor("#1c1c28"), "P": QColor("#e0707a"),
              "M": QColor(muzzle)}
    image = QImage(16, 16, QImage.Format.Format_ARGB32)
    image.fill(0)
    for y, row in enumerate(sprite):
        for x, cell in enumerate(row):
            if cell in colors:
                image.setPixelColor(x, y, colors[cell])
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return base64.b64encode(bytes(buffer.data())).decode("ascii")


ICON_MONKEY = make_icon(_MONKEY, "#9a6a3c")
ICON_ALICE = make_icon(_CAT, "#f0a35e")
ICON_SQUIRREL = make_icon(_CAT, "#8fa9c9")
ICON_CAT = make_icon(_CAT, "#d9d9e3")
ICON_RACCOON = make_icon(_MONKEY, "#7d7d8a", "#cfcfd8")

# ---------------------------------------------------------------- 창 만들기
win = g.MainWindow()
icon_path = g._find_app_icon()
if icon_path:
    win.set_window_icon(QIcon(icon_path))
# 참여자 로고는 보통 각 프로그램 공식 사이트에서 받아 오는데, 여기서는 아무 데도 안 붙으므로
# 받아 오기를 끈다 - 앱이 인터넷 없이 보여주는 글자 배지(W, H, i ...)로 그려진다
win.chat_page.member_panel._badges._fetcher = None

# ================================================================ 1) 채팅 화면
page = win.chat_page
win.stack.setCurrentWidget(page)   # 크기 정책이 화면 전환 때 적용되므로 크기는 그 뒤에 정함
win.show()
win.resize(1060, 720)

page.my_id = "몽키"
for ch in ("#일반", "#잡담", "#개발"):
    page.add_channel(ch)
# 'penguin42' 는 IRC 접속 이름, '펭귄' 은 그 사람이 정한 표시 이름(닉네임 기능)
page.member_panel.set_members(
    "#일반", ["몽키", "앨리스", "Bob", "다람쥐", "고양이", "너구리", "penguin42"])
page.member_panel.set_nickname("penguin42", "펭귄")
page.member_panel.show_channel("#일반")
page.set_avatar("몽키", ICON_MONKEY)
page.set_avatar("앨리스", ICON_ALICE)
page.set_avatar("다람쥐", ICON_SQUIRREL)
page.set_avatar("고양이", ICON_CAT)
page.set_avatar("너구리", ICON_RACCOON)

# 참여자 목록 오른쪽 '무엇으로 접속했나' 로고
for who, client in [("몽키", "ChupChat 2.7.4"), ("penguin42", "WeeChat 4.4.2"),
                    ("앨리스", "HexChat 2.16.2"), ("Bob", "irssi v1.4.5"),
                    ("다람쥐", "matterbridge (discord)"), ("고양이", "mIRC v7.75")]:
    page.set_client_version(who, client)

base = datetime.datetime.now().replace(hour=14, minute=20, second=0, microsecond=0).timestamp()
talk = [
    ("앨리스", "다들 주말에 뭐 했어?", False, 0),
    ("Bob", "나는 이 채팅 프로그램 붙잡고 있었지", False, 70),
    ("penguin42", "IRC 서버에 그대로 붙는 거라 아무 서버나 다 되더라", False, 150),
    ("몽키", "다른 사이트 채팅방에도 들어가 봤는데 진짜 되더라 ㅋㅋ", True, 230),
    ("다람쥐", "그러면 다른 IRC 프로그램 쓰는 사람이랑도 같이 대화되는 거야?", False, 320),
    ("penguin42", "응. 아이콘이랑 닉네임은 우리끼리만 보이고, 저쪽에는 안 깨져서 나가", False, 400),
    ("앨리스", "오 그거 어떻게 한 거야", False, 460),
    ("penguin42", "IRC에 원래 있는 확장 틀에 실어 보내. 모르는 프로그램은 그냥 무시함", False, 530),
    ("Bob", "@몽키 너도 아이콘 좀 바꿔봐. 오른쪽 아래 프로필 변경 눌러", False, 700),
    ("몽키", "지금 바꿨는데 어때", True, 760),
    ("앨리스", "귀엽다 ㅋㅋ 근데 창 닫으면 알림 안 오는 거 아니야?", False, 880),
    ("다람쥐", "닫아도 안 꺼져. 작업표시줄 아이콘에 남아 있어서 알림 계속 옴", False, 970),
    ("penguin42", "알림에 뭘 보여줄지도 환경설정에서 고를 수 있어. 내용 숨기기도 됨", False, 1070),
    ("몽키", "회사에서 쓰기 좋겠네 ㅋㅋㅋ", True, 1160),
    ("다람쥐", "채널 목록은 가운데 화살표로 접었다 폈다 하면 대화창이 넓어져", False, 1280),
]
for sender, text, mine, offset in talk:
    page.append_message("#일반", sender, text, mine, base + offset)
page.append_system("#일반", "너구리님이 입장했습니다.")
page.channel_sidebar.set_active("#일반")
# 안읽음 노란색 - 깜빡이는 중이면 찍는 순간에 따라 색이 없을 수 있어서,
# 다 깜빡인 뒤 유지되는 상태로 고정해 둔다
page.channel_sidebar.mark_unread("#개발")
page.channel_sidebar._kill_timer("#개발")
page.channel_sidebar._tint.set_alpha("#개발", UNREAD_TINT_ALPHA_IDLE)
pump()
chat_pixmap = win.grab()
save(chat_pixmap, "1_pc_chat.png")

# ================================================================ 2) 로그인 화면
# 저장된 접속 정보는 임시 폴더라 비어 있다. 지어낸 서버 하나를 목록에 넣고 칸을 채운다
login = win.login_page
server_registry.add_server("예시 서버", "irc.example.org", 6697, ssl=True, protocol="irc")
login._reload_servers(select_name="예시 서버")
login.host_input.setText("irc.example.org")
login.port_input.setText("6697")
login.user_input.setText("몽키")
login.pw_input.clear()
win.stack.setCurrentWidget(login)
pump()
save(win.grab(), "2_pc_login.png")

# ================================================================ 3) 프로필 변경 창
# 채팅 화면 위에 창이 뜬 모습 - 뒤는 어둡게 눌러서 진짜 대화 상자처럼 보이게 한다
win.stack.setCurrentWidget(page)
win.resize(1060, 720)
pump()
dialog = g.ProfileDialog(initial_base64=ICON_MONKEY, initial_nickname="몽키",
                         is_irc=True, parent=win)
dialog.show()
pump()
dialog_pixmap = dialog.grab()
backdrop = win.grab()
painter = QPainter(backdrop)
painter.fillRect(backdrop.rect(), QColor(0, 0, 0, 150))
painter.drawPixmap((backdrop.width() - dialog_pixmap.width()) // 2,
                   (backdrop.height() - dialog_pixmap.height()) // 2, dialog_pixmap)
painter.end()
save(backdrop, "3_pc_profile.png")
dialog.close()

# ---------------------------------------------------------------- 뒷정리
try:
    win._tray._tray.hide()    # 트레이에 아이콘이 남지 않게
except Exception:  # noqa: BLE001
    pass
if BLOCKED:
    print(f"!! 막힌 네트워크 시도 {len(BLOCKED)}건: {BLOCKED[:5]}")
else:
    print("네트워크 시도 없음")
shutil.rmtree(_DATA_DIR, ignore_errors=True)
sys.stdout.flush()
os._exit(0)

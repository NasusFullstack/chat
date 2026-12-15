"""색상/크기/타이밍 상수와 전체 QSS 스타일시트.

여기 있는 이름들은 몽키패치 대상이 아니라 어디서든 자유롭게 직접 import해도 안전함
(gui_client.py의 순환참조 노트 참고 - 함수 5개만 그 규칙이 적용됨).
"""
import sys

from version import IS_BETA

IS_WINDOWS = sys.platform == "win32"

# 사이드바 아래에 두는 만든이 표시
DEVELOPER_EMAIL = "radiant9312@gmail.com"
DEVELOPER_NAME = "NasusFullstack"
DEVELOPER_GITHUB = "NasusFullstack"          # 깃허브 계정
GITHUB_URL = "https://github.com/NasusFullstack/chat"
COPYRIGHT_YEAR = 2026
FOOTER_LOGO_PX = 52
# 환경설정 > 정보 탭의 로고(사이드바 아래 것보다 크게 - 볼 자리가 넉넉함)
INFO_LOGO_PX = 72
# 채널이 많아 자리가 모자랄 때 목록을 미는 화살표 버튼 높이
CHANNEL_SCROLL_BTN_PX = 18

CONNECT_TIMEOUT_MS = 10_000
# 서버가 끊겼을 때 자동 재접속: 시도할수록 간격을 늘림(죽은 서버를 계속 두드리지 않게)
# 연결이 살아 있는지 확인하는 주기(gui/liveness.py가 무엇을 할지 정한다)
LIVENESS_CHECK_MS = 15000
RECONNECT_BASE_MS = 3_000
RECONNECT_MAX_MS = 30_000
RECONNECT_MAX_ATTEMPTS = 10
DEFAULT_SSL_PORT = "6697"
DEFAULT_PLAIN_PORT = "6667"

# 말풍선 시간 배지 - 7px 는 작은 화면·낮은 배율에서 읽기 어려워 11px 로(사용자 12-16 시안 안2)
# 앱 기본 폰트 크기가 바뀌어도 이 값 자체는 따라 커지지 않음
TIMESTAMP_BADGE_FONT_PX = 11
TIMESTAMP_BADGE_HEIGHT_PX = 18

UNREAD_BLINK_COLOR = "#ffcc4d"
# 안읽음은 채널 항목 전체를 옅은 노랑으로 물들여 알린다(예전엔 작은 점 아이콘이었는데
# 눈에 잘 안 띄었음). 깜빡일 때 진하게/옅게 오가고, 다 깜빡인 뒤에는 읽을 때까지 유지된다.
# 값은 0~255 투명도 - 항목 배경이 비쳐 보여야 선택/마우스오버 상태를 덮지 않는다
UNREAD_TINT_ALPHA_ON = 120     # 약 47%
UNREAD_TINT_ALPHA_OFF = 30     # 약 12%
UNREAD_TINT_ALPHA_IDLE = 76    # 약 30% - 깜빡임이 끝난 뒤 유지되는 색
UNREAD_TINT_RADIUS = 10        # QSS의 border-radius와 같아야 모서리가 삐져나오지 않음
UNREAD_BLINK_INTERVAL_MS = 350
UNREAD_BLINK_COUNT = 4  # 안 보는 채널에 새 메시지가 오면 이 횟수만큼 반짝인 뒤 밝은 색으로 고정됨

# 채널 목록은 왼쪽 사이드바에 세로로 쌓는다. 예전엔 채팅창 위쪽 가로 탭이었는데,
# 채널이 늘면 폭이 모자라 이름이 잘리고 탭이 들쭉날쭉해 보였음
# 참여자 목록은 창 끝까지 늘리지 않고 이만큼만 보이고 나머지는 스크롤한다.
# 목록이 창을 다 먹으면 아래에 둘 프로필/만든이 표시가 밀려나기 때문
MEMBER_VISIBLE_ROWS = 6
MEMBER_ROW_HEIGHT = 24

CHANNEL_SIDEBAR_WIDTH = 190
# 접으면 폭을 통째로 내준다(0). 여닫는 손잡이는 사이드바가 아니라 경계에 따로 있으므로
# 띠를 남길 이유가 없다 - 접은 만큼 그대로 대화 영역이 넓어진다
CHANNEL_SIDEBAR_COLLAPSED_WIDTH = 0

# 사이드바와 대화창 경계에 붙는 여닫기 손잡이(gui/components/sidebar_handle.py가 직접 그림)
SIDEBAR_HANDLE_WIDTH = 12
SIDEBAR_HANDLE_HEIGHT = 56
SIDEBAR_HANDLE_RADIUS = 6
SIDEBAR_HANDLE_ARROW_PX = 4

# 환경설정 톱니바퀴(gui/components/gear_button.py가 직접 그림)
GEAR_BTN_PX = 22
GEAR_TEETH = 8
GEAR_TOOTH_PX = 2.5
CHANNEL_ROW_HEIGHT = 44
CHANNEL_ROW_GAP = 6  # QSS의 QListWidget#channelList::item margin-bottom과 값을 맞출 것
ADD_TAB_LABEL = "+"

# 아래 둘은 예전 가로 탭 시절 값 - 남아있는 참조가 있어 유지만 함
CHANNEL_TAB_FIXED_WIDTH = 140

MENTION_COOLDOWN_SEC = 60  # 같은 채널에서 같은 사람을 다시 @호출하려면 이만큼 기다려야 함

AVATAR_LIST_PX = 16
AVATAR_MSG_PX = 16  # 참여자 목록과 채팅창 아이콘이 항상 같은 크기/이미지로 보이게 통일
AVATAR_GRID_SIZE = 16
AVATAR_CELL_PX = 20  # 에디터에서 한 칸을 그리는 픽셀 크기 (실제 저장되는 아이콘 크기와는 무관)
# store.py의 AVATAR_MAX_B64_CHARS와 값을 맞춰야 함
AVATAR_MAX_B64_CHARS = 2000
# store.py의 NICKNAME_MAX_LEN과 값을 맞춰야 함
NICKNAME_MAX_LEN = 20

_BASE_TITLE = "춥채팅"
# 테스트 버전은 제목부터 다르게 - 두 개를 같이 켜두면 어느 창이 어느 것인지 알아야 한다
APP_TITLE = f"{_BASE_TITLE} (베타)" if IS_BETA else _BASE_TITLE

# 스타일시트 본문은 영역별로 gui/styles/ 아래에 나눠져 있다(합친 결과는 예전과 동일).
# 여기서는 크기/색 상수와 "합치는 일"만 담당한다
from gui.styles import build_stylesheet  # noqa: E402 - 상수 정의 뒤에 와야 함

STYLE_SHEET = build_stylesheet(TIMESTAMP_BADGE_FONT_PX)

"""도메인 코어에서 해석/적용하는 상수.

store.py(서버 사이드)의 같은 이름 상수와 값을 반드시 맞춰야 함.
"""
import re
from dataclasses import dataclass

# store.py의 AVATAR_MAX_B64_CHARS와 값 일치
AVATAR_MAX_B64_CHARS = 2000

# 같은 채널에서 같은 사람을 다시 @호출하려면 이만큼(초) 기다려야 함
# 비밀번호 인증이 실패했을 때 보여줄 안내.
# 서버가 주는 "SASL authentication failed" 한 줄로는 무엇을 해야 할지 알 수 없다.
# 가장 흔한 이유는 그 이름을 서버에 등록하지 않은 것이다(실측으로 확인)
SASL_FAILED_HELP = (
    "비밀번호가 맞지 않거나 계정이 없습니다. 비워두면 그냥 접속되고, "
    "계정은 /register 비밀번호 이메일 로 만듭니다.")

MENTION_COOLDOWN_SEC = 60

# 이름 되찾기(회선이 바뀌어 Mong -> Mong_이 됐을 때 원래 이름으로 돌아가기)
#
# 서버는 죽은 연결을 핑 타임아웃(실측 180초)에 정리하므로, 그 뒤에는 대개 한 번에 성공한다.
# 그런데 **진짜로 다른 사람이 그 이름을 쓰고 있으면 영영 성공하지 않는다.** 그때 짧은
# 간격으로 계속 시도하면 서버 눈에는 닉네임 변경 홍수로 보인다(실측: 15초마다면 한 시간에
# 240줄). 그래서 시도할수록 간격을 늘리고, 몇 번 해보고 안 되면 포기한다.
NICK_RECLAIM_FIRST_DELAY_SEC = 20     # 유령이 사라지기 전에도 한 번은 두드려 본다
# 비밀번호가 있으면 서비스(NickServ RECOVER)가 유령을 바로 죽여주므로 곧장 다시 시도한다.
# 이름이 밀린 채로 머무는 시간이 사실상 사라진다(_가 잠깐 스쳤다 사라지는 정도)
NICK_RECLAIM_FAST_DELAY_SEC = 2
NICK_RECLAIM_MAX_DELAY_SEC = 300      # 아무리 늘려도 5분에 한 번
NICK_RECLAIM_MAX_ATTEMPTS = 8         # 약 15분 - 이때까지 안 되면 남이 쓰는 이름이다

MENTION_TOKEN_RE = re.compile(r"@([^\s@]+)")


@dataclass(frozen=True)
class CheatSpec:
    """치트 이스터에그 하나. 채팅에 phrase를 그대로 치면 효과가 뜸.

    쿨타임은 도배 방지용이라 사람 단위가 아니라 채널 단위이고, 치트마다 따로 센다
    (소환 해제처럼 되돌리는 동작까지 막으면 오히려 답답하므로 0을 줄 수 있게 함).

    for_everyone: 효과를 그 채널 사람 모두가 보는지, 친 사람만 보는지.
      - 자원 오버레이처럼 '보여주는' 연출은 모두가 봐야 재미있음
      - 배틀크루저처럼 '조종하는' 것은 친 사람만 봐야 함. 모두에게 뜨면 각자 화면에
        배가 생겨서 서로 다른 걸 조종하게 되고, 남이 친 것 때문에 내 방향키가 먹히는
        상황이 됨
    새 치트는 아래 CHEAT_SPECS에 한 줄 추가하면 되고 세션 코드는 안 건드려도 됨.
    """
    id: str
    phrase: str
    cooldown_sec: int
    for_everyone: bool = True


CHEAT_RESOURCES = "resources"
CHEAT_BATTLECRUISER_SUMMON = "battlecruiser_summon"
CHEAT_BATTLECRUISER_DISMISS = "battlecruiser_dismiss"
CHEAT_BATTLE_OPEN = "battle_open"
CHEAT_BATTLE_JOIN = "battle_join"

CHEAT_SPECS = (
    # 자원 오버레이는 보여주는 연출이라 채널 전원 화면에 뜸
    CheatSpec(CHEAT_RESOURCES, "show me the money", 60, for_everyone=True),
    # 배틀크루저는 방향키로 조종하는 것이라 친 사람 화면에만 띄움
    CheatSpec(CHEAT_BATTLECRUISER_SUMMON, "배틀크루저 소환", 60, for_everyone=False),
    # 해제는 소환한 걸 치우는 동작이라 쿨타임을 두면 화면에 박제됨
    CheatSpec(CHEAT_BATTLECRUISER_DISMISS, "배틀크루저 소환해제", 0, for_everyone=False),
    # --- 사람끼리 하는 전투. '소환'(혼자 날기)과는 **다른 동작**이라 문구를 따로 둔다 ---
    # 방을 여는 것이라 소환과 같은 쿨타임(도배하면 채널에 방 알림이 계속 뿌려짐).
    # for_everyone=False 인 이유: 방이 열렸다는 알림은 치트 효과가 아니라 CTCP로 따로
    # 나간다(battle_protocol.format_room_notice). 치트 효과를 전원에게 띄우면 남이 친 것
    # 때문에 내 화면에 대기방이 멋대로 뜬다
    CheatSpec(CHEAT_BATTLE_OPEN, "배틀크루저 전투", 60, for_everyone=False),
    # 참가는 이미 열린 방에 들어가는 것뿐이라 쿨타임 0 - 기다리게 하면 답답하고,
    # 방이 없으면 어차피 아무 일도 안 일어난다
    CheatSpec(CHEAT_BATTLE_JOIN, "배틀크루저 전투 참가", 0, for_everyone=False),
)

_CHEATS_BY_PHRASE = {spec.phrase: spec for spec in CHEAT_SPECS}

CHEAT_COOLDOWN_SEC = CHEAT_SPECS[0].cooldown_sec


def find_cheat(text: str) -> CheatSpec | None:
    """치트 문구면 그 명세를, 아니면 None. 완전일치라 '소환'/'소환해제'가 안 헷갈림"""
    return _CHEATS_BY_PHRASE.get(text.strip().lower())


# 암호화 없는 접속에서 채널 비밀번호(열쇠)를 보내려 할 때(A-016 8번, C-E04 나머지).
# 왜 막혔는지와 어떻게 하면 되는지를 같이 쓴다. 「…」 안은 PC 화면의 단추·칸 이름 그대로
PLAIN_KEY_BLOCKED_TEXT = (
    "채널 비밀번호는 같은 와이파이에서 엿볼 수 없게 암호화(SSL) 접속으로만 보냅니다. "
    "「← 로그인 화면으로」로 돌아가 「SSL 암호화 사용」을 켜고 다시 접속해 주세요.")
# 채팅 화면(「채널 추가」)에서 막혔을 때. 「← 로그인 화면으로」는 채널 화면에만 있고, 채널을
# 모두 나가야 채널 화면이 나온다 - 그 길까지 적는다(gui/event_router 가 골라 쓴다)
PLAIN_KEY_BLOCKED_CHAT_TEXT = (
    "채널 비밀번호는 같은 와이파이에서 엿볼 수 없게 암호화(SSL) 접속으로만 보냅니다. "
    "오른쪽 「프로필 변경」 밑의 「로그아웃」으로 로그인 화면에 돌아가 「SSL 암호화 사용」을 켜고 다시 접속해 주세요.")

# CTCP VERSION으로 "무슨 프로그램 쓰냐"고 물어왔을 때 돌려줄 이름.
# 저장소 주소까지 붙이는 건 IRC의 오랜 관례다(상대가 처음 보는 클라이언트여도 찾아볼 수 있게)
OUR_CLIENT_NAME = "ChupChat"
OUR_CLIENT_URL = "https://github.com/NasusFullstack/chat"


def our_client_version() -> str:
    from version import APP_VERSION

    return f"{OUR_CLIENT_NAME} {APP_VERSION} - {OUR_CLIENT_URL}"

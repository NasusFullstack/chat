"""ChatSession(session.py)이 상태 변화를 어댑터(GUI/CLI)에 알리는 불변 이벤트들.

Qt/asyncio 어느 쪽에도 의존하지 않는 순수 데이터. 어댑터는 on_event 콜백에서
isinstance로 분기해서 자기 방식대로 렌더링(Qt 위젯 갱신 / print)하면 됨.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class LoggedIn:
    """커스텀 프로토콜 로그인 성공 / IRC 접속 확정(RPL_WELCOME) 둘 다 여기로 옴"""
    user_id: str


@dataclass(frozen=True)
class RegisterSucceeded:
    """커스텀 프로토콜 전용 - 회원가입 성공(아직 로그인은 안 됨)"""
    pass


@dataclass(frozen=True)
class AuthFailed:
    text: str


@dataclass(frozen=True)
class ChannelCreated:
    """커스텀 프로토콜 전용 - 채널 생성만 완료된 상태(아직 입장은 안 됨, 뒤이어
    join_channel()을 또 호출해야 함 - 서버가 생성과 입장을 별개 단계로 처리하기 때문)"""
    channel: str
    text: str


@dataclass(frozen=True)
class ChannelJoined:
    channel: str
    text: str
    history: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class ChannelJoinFailed:
    channel: str
    text: str


@dataclass(frozen=True)
class ChannelLeft:
    channel: str


@dataclass(frozen=True)
class ChannelLeaveFailed:
    channel: str
    text: str


@dataclass(frozen=True)
class MessageReceived:
    channel: str
    sender: str
    text: str
    mine: bool
    ts: float
    is_mention: bool = False
    # commands.KIND_* - /me는 "action", /notice는 "notice", 평범한 채팅은 "chat".
    # 종류 판정은 코어가 하고 어댑터는 그리기만 함
    kind: str = "chat"
    # 이 줄을 기록(로컬 기록·중계 /logs)에 남겨도 되는가. IRC 귓속말은 지금 보는 채널에
    # **보이기만** 할 뿐 그 채널 말이 아니다 - 채널 기록에 올리면 그 방 사람 모두가 받아
    # 간다(F27). 판단은 코어가 하고 어댑터는 따르기만 한다
    record_history: bool = True


@dataclass(frozen=True)
class SystemNotice:
    channel: str
    text: str
    # 언제 일어난 일인가. 사람이 오간 알림(입장/나감/접속 종료/내보내짐)에만 채워진다 -
    # 도움말 출력이나 "── 이전 대화 기록 ──" 같은 안내는 시각이 의미가 없으므로 0.
    # 시각을 붙일지 말지는 "무슨 일이 일어났는가"를 아는 코어가 정하고, 어떻게 보여줄지는
    # 어댑터가 정한다
    ts: float = 0.0


@dataclass(frozen=True)
class BattleRoomOpened:
    """누군가 이 채널에서 배틀크루저 전투 방을 열었다.

    **주소가 아니라 방 번호만 오간다**(중계 서버로 붙으므로). 이 알림은 우리끼리만
    보이는 숨김 프레임으로 오므로 다른 클라이언트 화면에는 아무것도 안 뜬다.
    """
    channel: str
    host: str
    room: str


@dataclass(frozen=True)
class UserlistUpdated:
    channel: str
    users: list[str]


@dataclass(frozen=True)
class AvatarUpdated:
    user_id: str
    avatar_b64: str | None


@dataclass(frozen=True)
class NicknameUpdated:
    user_id: str
    nickname: str | None


@dataclass(frozen=True)
class NicknameChangeFailed:
    text: str


@dataclass(frozen=True)
class NicknameRetrying:
    """IRC 등록 중 닉네임이 이미 사용 중이라 다른 닉네임으로 자동 재시도하는 중"""
    new_nickname: str


@dataclass(frozen=True)
class CheatActivated:
    """치트 문구가 채널에 떴음 - 그 채널을 보는 모두에게 해당 효과를 띄우면 됨.

    cheat_id는 constants.CHEAT_* 값(자원 오버레이 / 배틀크루저 소환 / 해제)"""
    channel: str
    cheat_id: str = "resources"


@dataclass(frozen=True)
class CheatBlocked:
    """치트가 채널 쿨타임에 걸려 전송되지 않음 - 친 사람한테만 남은 시간을 알림"""
    remaining_sec: int


@dataclass(frozen=True)
class CommandError:
    """슬래시 명령이 잘못됐거나 이 프로토콜에서 지원되지 않음 - 친 사람한테만 보여줌"""
    text: str


@dataclass(frozen=True)
class CommandHelp:
    """/help 결과 - 어댑터가 목록을 자기 방식대로 출력(GUI는 채팅창, CLI는 print)"""
    channel: str
    lines: list[str]


@dataclass(frozen=True)
class MentionBlocked:
    """@호출 쿨타임에 걸려서 메시지 자체가 전송 안 됐음 - 보낸 사람한테만 보여줄 안내"""
    target_display: str
    remaining_sec: int


@dataclass(frozen=True)
class ConnectionClosed:
    text: str


@dataclass(frozen=True)
class GenericError:
    text: str


@dataclass(frozen=True)
class ClientVersionUpdated:
    """그 사람이 무슨 프로그램으로 접속했는지 알아냈다(CTCP VERSION 응답).

    version은 상대가 준 문자열 그대로다("WeeChat 4.4.2", "HexChat 2.16.2" 등).
    무엇으로 볼지(아이콘 등)는 화면이 정한다 - 코어는 받은 말을 그대로 넘긴다.
    """
    user_id: str
    version: str


@dataclass(frozen=True)
class RoomInfo:
    """서버에 있는 방 하나."""

    name: str
    # 지금 그 방에 있는 사람 수. 0이어도 방과 기록은 남아 있다
    users: int = 0
    # 비밀번호가 걸렸는가. **비밀번호 자체는 서버가 안 보낸다**
    locked: bool = False


@dataclass(frozen=True)
class RoomListReceived:
    """서버에 어떤 방이 있는지 받았다."""

    rooms: list

"""ChatSession - 채팅 세션의 상태와 정책을 담당하는 순수 파이썬 도메인 코어.

Qt에도 asyncio에도 파일시스템에도 직접 의존하지 않음:
- 전송은 transport 포트(콜러블)로 위임 - 소켓을 직접 안 만짐
- 기록 저장은 HistoryStorePort로 위임 - 파일 형식을 모름
- 프로토콜별 차이는 ProtocolPort 전략 객체로 위임 - 이 파일에는 "irc냐 custom이냐"를
  비교하는 분기가 하나도 없음(OCP: 새 프로토콜 추가 시 이 파일은 안 건드림)

어댑터(GUI/CLI)는 build_session()으로 세션을 만든 뒤:
1. 사용자 행동을 의도 메서드(login/join_channel/send_message...) 호출로 변환하고,
2. 소켓에서 받은 원시 메시지를 handle_incoming()에 넘기고,
3. on_event로 오는 chat_core.events 인스턴스를 자기 방식대로 렌더링하면 됨.
"""
import time

from chat_core import commands, constants, events
from chat_core.constants import (
    AVATAR_MAX_B64_CHARS, MENTION_COOLDOWN_SEC, MENTION_TOKEN_RE, find_cheat,
)
from chat_core.history_adapter import JsonFileHistoryStore
from chat_core.protocols.custom import CustomProtocol
from chat_core.protocols.server import ServerProtocol
from chat_core.protocols.irc import IrcProtocol

# 프로토콜 이름 -> 전략 클래스. 새 프로토콜은 여기 한 줄만 추가하면 되고,
# ChatSession 본문은 전혀 안 건드려도 됨(OCP의 실질적 확인 지점).
PROTOCOL_REGISTRY = {
    CustomProtocol.name: CustomProtocol,
    IrcProtocol.name: IrcProtocol,
    ServerProtocol.name: ServerProtocol,
}


def build_session(protocol_mode: str, host: str, port: int, transport, on_event,
                  history_store=None) -> "ChatSession":
    """조립 지점(composition root) - 문자열 프로토콜 이름을 실제 전략 객체로 바꿔 주입함.

    history_store를 안 주면 기본 JSON 파일 저장소를 씀. 테스트에서는 NullHistoryStore나
    가짜 객체를 넣어서 파일 I/O 없이 순수하게 검증할 수 있음.
    """
    protocol_cls = PROTOCOL_REGISTRY.get(protocol_mode)
    if protocol_cls is None:
        raise ValueError(f"지원하지 않는 프로토콜: {protocol_mode}")
    return ChatSession(
        protocol=protocol_cls(),
        host=host,
        port=port,
        transport=transport,
        on_event=on_event,
        # None 일 때만 기본 파일 저장소(C-C28) - 비어 있어 거짓으로 보이는 가짜 저장소를
        # 넘겨도 진짜 기록 파일로 바꿔치기하지 않게
        history_store=history_store if history_store is not None else JsonFileHistoryStore(),
    )


class ChatSession:
    def __init__(self, protocol, host: str, port: int, transport, on_event, history_store):
        self.protocol = protocol  # ProtocolPort
        self.host = host
        self.port = port
        self._transport = transport  # TransportPort
        self._emit = on_event  # EventSink
        self._history = history_store  # HistoryStorePort

        self.my_id = ""
        self.joined_channels: set[str] = set()
        # 들어갈 때 넣은 채널 열쇠(메모리에만, 파일에 안 적는다). 다시 들어갈 때와
        # 놓친 대화 자리(relay.room_id)를 고를 때 쓴다
        self.channel_keys: dict[str, str] = {}
        # 지금 통로가 암호화돼 있는가(SSL·wss). 어댑터가 접속할 때 정해 준다. 아니면 채널
        # 열쇠를 보내지 않는다(A-016 8번) - 같은 와이파이의 누구든 그대로 읽는다
        self.transport_encrypted = True
        self.active_channel = ""
        self.members: dict[str, set[str]] = {}
        self.nicknames: dict[str, str] = {}
        self.avatars: dict[str, str] = {}
        # 그 사람이 무슨 프로그램으로 접속했는지(CTCP VERSION 응답 그대로).
        # 답을 안 주는 사람도 있으므로 "모름"이 정상 상태다
        self.client_versions: dict[str, str] = {}
        # (채널, 호출 대상 user_id) -> 마지막으로 그 사람을 @호출해서 실제로 전송한 시각
        self.mention_cooldowns: dict[tuple[str, str], float] = {}
        # (채널, 치트 id) -> 마지막으로 그 치트를 실제로 전송한 시각 (채널당 쿨타임, 사람 무관)
        self.cheat_cooldowns: dict[tuple[str, str], float] = {}

        # 프로토콜 구현체가 자기 진행 상태를 여기에 보관함(세션은 의미를 해석하지 않고
        # 저장 공간만 제공 - 프로토콜별 필드를 세션 코드가 알 필요가 없게)
        self.pending_auth_mode = ""
        self.pending_user_id = ""
        self.pending_irc_nick = ""
        self.irc_password = ""
        self.irc_identified = False
        self.irc_names_buffer: dict[str, list[str]] = {}
        # (보낸사람, 전송id) -> {조각번호: 조각}. IRC는 한 줄이 512바이트로 제한돼서
        # 아이콘을 여러 줄로 나눠 받기 때문에 다 모일 때까지 여기 담아둠
        self.irc_avatar_chunks: dict[tuple[str, str], dict[int, str]] = {}
        self.irc_nick_retries = 0
        # SASL(접속 과정에서 하는 인증) 진행 상태. 협상을 시작했으면 반드시 CAP END로
        # 끝내야 서버가 등록을 마무리한다 - 안 그러면 접속이 멈춘 것처럼 보인다
        self.cap_negotiating = False
        # "" / "요청함" / "진행중" / "성공" / "실패"
        self.sasl_state = ""
        # 서버가 알려준 기능 목록. 목록이 길면 여러 줄로 나뉘어 오므로 모아둔다
        self.cap_available: list = []
        # 사용자가 원래 쓰려던 이름. 회선이 바뀌어 재접속할 때 예전 연결이 서버에
        # 유령으로 남아 있으면 그 이름을 못 써서 뒤에 _가 붙는다(최대 180초). 그때
        # 원래 이름으로 돌아가기 위해 무엇을 원했는지 기억해둔다
        self.wanted_nick = ""
        # 되찾기 요청을 보내둔 상태인가(실패해도 조용히 넘어가야 한다)
        self.nick_reclaim_pending = False
        # 몇 번 시도했는가 / 다음에 언제 시도할 것인가(간격을 늘려가며 시도한다)
        self.nick_reclaim_attempts = 0
        self.nick_reclaim_next_at = 0.0
        self.nick_change_pending = False

    @property
    def protocol_mode(self) -> str:
        return self.protocol.name

    # ==================== 프로토콜 구현체가 쓰는 협력 API ====================

    def transport(self, payload):
        self._transport(payload)

    def emit(self, event):
        self._emit(event)

    def set_identity(self, user_id: str):
        """로그인/IRC 등록이 확정돼서 내 식별자가 정해졌을 때(닉네임 변경 포함)"""
        self.my_id = user_id
        self._emit(events.LoggedIn(user_id))
        # 내가 무슨 프로그램을 쓰는지는 물어볼 필요가 없다 - 우리 자신이니까.
        # 이걸 안 해두면 참여자 목록에서 나만 로고가 비어 보인다
        self.apply_client_version(user_id, constants.our_client_version())

    def enter_channel(self, channel: str, text: str, history=None):
        """채널에 들어갔다. [history]를 주면 **그것이 지난 기록이다**.

        서버가 기록을 들고 있는 프로토콜(`keeps_history`)은 입장 응답에 하루치를
        실어 보낸다. 그걸 여기로 넘기면 화면은 평소와 똑같이 그리면 되고, 로컬
        기록을 또 읽지 않으므로 **같은 이야기가 두 벌로 쌓이지 않는다**.
        """
        self.joined_channels.add(channel)
        self.active_channel = channel
        if history is None:
            history = ([] if self._server_keeps_history else
                       self._history.load_history(
                           self.protocol.name, self.host, self.port, channel))
        self._emit(events.ChannelJoined(channel, text, history))

    @property
    def _server_keeps_history(self) -> bool:
        """서버가 지난 기록을 들고 있는가. 옛 전략은 이 값을 안 가지므로 기본은 거짓."""
        return bool(getattr(self.protocol, "keeps_history", False))

    def request_room_list(self):
        """서버에 어떤 방이 있는지 달라고 한다. 답은 `RoomListReceived` 로 온다."""
        self.protocol.request_room_list(self)

    @property
    def can_list_rooms(self) -> bool:
        """방 목록을 보여줄 수 있는 서버인가. 화면은 이것을 묻는다."""
        return bool(getattr(self.protocol, "can_list_rooms", False))

    def forget_channel(self, channel: str):
        self.joined_channels.discard(channel)
        self.members.pop(channel, None)
        # 모으던 이름 목록도 버린다 - 늦게 온 366 이 나간 방 목록을 되살리지 않게(C-C17·27)
        self.irc_names_buffer.pop(channel, None)
        if self.active_channel == channel:
            self.active_channel = next(iter(self.joined_channels), "")

    def deliver_message(self, channel: str, sender: str, text: str, mine: bool, ts: float,
                        record_history: bool = True):
        # /me, /notice로 보낸 메시지는 CTCP 프레이밍이 씌워져 오므로 여기서 벗겨냄.
        # 두 프로토콜이 같은 프레이밍을 쓰기 때문에 이 한 곳만 거치면 됨
        kind, body = commands.classify_message(text)
        is_mention = (not mine) and self._is_mentioned(body)
        self._emit(events.MessageReceived(channel, sender, body, mine, ts, is_mention, kind,
                                          record_history=record_history))
        if record_history and not self._server_keeps_history:
            self._history.append_message(
                self.protocol.name, self.host, self.port, channel, sender, body, ts
            )
        # 치트 효과를 누가 보는지는 치트마다 다름(CheatSpec.for_everyone).
        # 보여주는 연출은 채널 전원이 보고, 조종하는 것은 친 사람만 봄 - 여기에
        # 치트별 분기를 두지 않고 명세를 그대로 따름
        cheat = find_cheat(body)
        if cheat is not None and (cheat.for_everyone or mine):
            self._emit(events.CheatActivated(channel, cheat.id))

    def replace_members(self, channel: str, users) -> None:
        self.members[channel] = set(users)
        self._emit(events.UserlistUpdated(channel, sorted(self.members[channel])))

    def add_member(self, channel: str, nick: str):
        self.members.setdefault(channel, set()).add(nick)
        self._emit(events.UserlistUpdated(channel, sorted(self.members[channel])))

    def remove_member(self, channel: str, nick: str):
        self.members.setdefault(channel, set()).discard(nick)
        self._emit(events.UserlistUpdated(channel, sorted(self.members[channel])))

    def apply_avatar(self, user_id: str, avatar_b64):
        if avatar_b64:
            self.avatars[user_id] = avatar_b64
        else:
            self.avatars.pop(user_id, None)
        self._emit(events.AvatarUpdated(user_id, avatar_b64))

    def apply_client_version(self, user_id: str, version: str):
        """그 사람이 쓰는 프로그램을 알아냈을 때."""
        if not version:
            return
        self.client_versions[user_id] = version
        self._emit(events.ClientVersionUpdated(user_id, version))

    def forget_client_version(self, user_id: str):
        """그 사람이 무슨 프로그램을 쓰는지 다시 알아봐야 할 때(예: 새로 접속해 들어옴)."""
        self.client_versions.pop(user_id, None)

    def request_client_version(self, user_id: str):
        """그 사람에게 무슨 프로그램을 쓰는지 물어본다.

        **언제/몇 명에게 물을지는 여기서 정하지 않는다.** 한꺼번에 우르르 보내면 서버가
        홍수로 보고 끊어버리므로, 간격을 두는 일은 어댑터(gui/version_prober.py)가 한다.
        """
        if not user_id or user_id == self.my_id:
            return
        self.protocol.request_client_version(self, user_id)

    def reclaim_nickname(self):
        """원래 이름을 아직 못 쓰고 있으면 되찾아 본다."""
        if not self.my_id or not self.wanted_nick or self.my_id == self.wanted_nick:
            return
        self.protocol.reclaim_nickname(self)

    def announce_battle_room(self, channel: str, room: str):
        """이 채널에 배틀크루저 전투 방을 열었다고 알린다.

        **방 번호만 나간다**(주소는 어디에도 안 실린다 - 중계 서버로 붙으므로).
        어떻게 보낼지는 프로토콜마다 다르므로 여기서는 넘기기만 한다.
        """
        if not channel or not room:
            return
        self.protocol.announce_battle_room(self, channel, room)

    def keepalive(self):
        """연결이 살아 있는지 확인하는 한 줄을 보낸다(로그인 전에는 보낼 곳이 없다)."""
        if not self.my_id:
            return
        self.protocol.keepalive(self)

    def disconnect_gracefully(self, reason: str = ""):
        """앱을 끄거나 로그아웃할 때, 끊기 전에 서버에 알린다."""
        if self.my_id:
            self.protocol.disconnect_gracefully(self, reason)

    def request_client_versions_in_channel(self, channel: str):
        """채널 전체에 한 줄로 물어본다(개인별로 묻는 길이 막힌 서버용)."""
        if channel:
            self.protocol.request_client_versions_in_channel(self, channel)

    def unknown_client_users(self, channel: str) -> list[str]:
        """그 채널에서 아직 무슨 프로그램인지 모르는 사람들(나 자신은 뺀다)."""
        return [user for user in sorted(self.members.get(channel, ()))
                if user != self.my_id and user not in self.client_versions]

    def apply_nickname(self, user_id: str, nickname):
        if nickname:
            self.nicknames[user_id] = nickname
        else:
            self.nicknames.pop(user_id, None)
        self._emit(events.NicknameUpdated(user_id, nickname))

    # ==================== 의도(intent) - 어댑터가 사용자 행동에 반응해서 호출 ====================

    def login(self, user_id: str, password: str):
        self.pending_auth_mode = "login"
        self.pending_user_id = user_id
        self.protocol.start_auth(self, user_id, password, "login")

    def register(self, user_id: str, password: str):
        self.pending_auth_mode = "register"
        self.pending_user_id = user_id
        self.protocol.start_auth(self, user_id, password, "register")

    def create_channel(self, channel: str, key: str = ""):
        if self._join_refused(channel, key):
            return
        self._remember_key(channel, key)
        self.protocol.create_channel(self, channel, key)

    def join_channel(self, channel: str, key: str = ""):
        """채널에 들어간다. 열쇠를 안 주면 **전에 그 채널에 넣었던 열쇠**를 쓴다
        (다시 접속해서 저절로 들어갈 때 열쇠 채널만 빠지던 문제)."""
        key = key or self.channel_key(channel)
        if self._join_refused(channel, key):
            return
        self._remember_key(channel, key)
        self.protocol.join(self, channel, key)

    def _join_refused(self, channel: str, key: str) -> bool:
        """보내기 전에 막을 들어가기인가. 막으면 왜·어떻게를 ChannelJoinFailed 로 알린다.

        - 방 이름 칸에 방 여러 개(쉼표)·열쇠(띄어쓰기)를 넣었다(A-016 11번). 프로토콜이
          아는 규칙이라 물어본다(서버 채팅에는 이 규칙이 없다)
        - 암호화 없는 접속에서 열쇠를 보내려 한다(A-016 8번)
        """
        check = getattr(self.protocol, "channel_name_problem", None)
        problem = check(channel) if check else ""
        if not problem and key and not self.transport_encrypted:
            problem = constants.PLAIN_KEY_BLOCKED_TEXT
        if not problem:
            return False
        self._emit(events.ChannelJoinFailed(channel, problem))
        return True

    def _key_name(self, channel: str) -> str:
        # 서버 채팅 프로토콜에는 normalize_channel 이 없다 - 그때는 이름 그대로
        normalize = getattr(self.protocol, "normalize_channel", None)
        return (normalize(channel) if normalize else channel).casefold()

    def _remember_key(self, channel: str, key: str):
        if not key or not channel:
            return
        name = self._key_name(channel)
        # **이미 들어가 있는 채널은 그때 넣은 열쇠를 지킨다**(H-A05 덧붙임, 12-16). 들어가 있는
        # 채널에 다시 /join 하며 친 열쇠(틀렸을 수도 있다)로 덮으면, 서버는 다시 들어오는 것을
        # 무시하는데 우리만 새 열쇠를 믿고 기록을 엉뚱한 자리에 올리고 받는다
        if name in self.channel_keys and any(
                self._key_name(joined) == name for joined in self.joined_channels):
            return
        self.channel_keys[name] = key

    def channel_key(self, channel: str) -> str:
        if not channel:
            return ""
        return self.channel_keys.get(self._key_name(channel), "")

    def leave_channel(self, channel: str):
        self.protocol.leave(self, channel)

    def send_message(self, channel: str, text: str):
        """입력창에 친 한 줄을 처리 - 슬래시 명령 / 치트 / 일반 채팅을 여기서 갈라줌.

        @호출·치트 쿨타임에 걸리면 전송 자체를 안 하고 안내 이벤트만 발행함(채팅창에 안 남음).
        """
        parsed = commands.parse_command(text)
        if parsed is not None:
            self.run_command(channel, *parsed)
            return
        # '//공지'처럼 슬래시로 시작하는 평문을 보내려던 경우 앞 슬래시 하나를 떼고 전송
        text = commands.escape_literal(text)

        cheat = find_cheat(text)
        if cheat is not None:
            remaining = self._check_cheat_cooldown(channel, cheat)
            if remaining:
                self._emit(events.CheatBlocked(remaining))
                return
            self.cheat_cooldowns[(channel, cheat.id)] = time.time()
            self.protocol.send_chat(self, channel, text)
            return

        self.send_wire_chat(channel, text, text)

    def send_wire_chat(self, channel: str, wire_text: str, display_text: str) -> bool:
        """@호출 쿨타임 정책을 적용한 뒤 실제로 전송. 막히면 False.

        wire_text는 실제로 나가는 문자열(/me면 CTCP 프레이밍이 씌워진 형태),
        display_text는 쿨타임 판정에 쓰는 사람이 읽는 본문 - 프레이밍 때문에 @토큰 판정이
        달라지면 안 되므로 둘을 분리했음.
        """
        blocked_target, remaining = self._check_mention_cooldown(channel, display_text)
        if blocked_target is not None:
            self._emit(events.MentionBlocked(blocked_target, remaining))
            return False
        self._record_mention_cooldowns(channel, display_text)
        self.protocol.send_chat(self, channel, wire_text)
        return True

    def run_command(self, channel: str, name: str, args: str):
        """슬래시 명령 실행을 프로토콜 전략에 위임.

        이 파일에 명령별 분기를 두지 않는 게 핵심(OCP) - 어떤 명령을 지원하는지는
        프로토콜마다 다르고, 새 명령 추가도 프로토콜 쪽 표에 한 줄이면 끝나야 함.
        """
        if self.protocol.run_command(self, channel, name, args):
            return
        known = {spec.name for spec in self.protocol.command_specs()}
        if name in known:  # 이론상 도달 불가 - 표와 핸들러가 어긋났을 때만
            self._emit(events.CommandError(f"/{name} 명령을 처리하지 못했습니다."))
        else:
            self._emit(events.CommandError(
                f"/{name} 은(는) 이 서버에서 지원하지 않는 명령입니다. /help 로 목록을 볼 수 있습니다."
            ))

    def command_specs(self):
        """자동완성 목록/도움말이 쓰는 지금 프로토콜의 명령 목록"""
        return self.protocol.command_specs()

    def _check_cheat_cooldown(self, channel: str, cheat) -> int:
        """남은 쿨타임(초). 0이면 지금 써도 됨"""
        if not cheat.cooldown_sec:
            return 0
        last = self.cheat_cooldowns.get((channel, cheat.id))
        if last is None:
            return 0
        elapsed = time.time() - last
        if elapsed >= cheat.cooldown_sec:
            return 0
        return int(cheat.cooldown_sec - elapsed) + 1

    def set_avatar(self, avatar_b64: str) -> bool:
        """너무 크면 아무 것도 안 하고 False 반환.

        **상한은 프로토콜이 정한다.** IRC 는 한 줄 512바이트라 쪼개 보내야 해서 작고,
        서버 채팅은 그냥 보내므로 크다. 여기서 프로토콜 이름을 비교하지 않는다(OCP).
        """
        limit = getattr(self.protocol, "avatar_limit", AVATAR_MAX_B64_CHARS)
        if len(avatar_b64) > limit:
            return False
        self.apply_avatar(self.my_id, avatar_b64)
        self.protocol.publish_avatar(self, avatar_b64)
        return True

    def set_nickname(self, nickname: str):
        """사용자가 고른 이름 - 이제부터 이게 '원래 쓰려던 이름'이다(되찾기 기준)."""
        if nickname:
            self.wanted_nick = nickname
            # 새로 고른 이름이므로 되찾기 시도 횟수도 처음부터
            self.nick_reclaim_attempts = 0
            self.nick_reclaim_next_at = 0.0
        self.protocol.publish_nickname(self, nickname)

    def restore_my_profile(self, avatar_b64: str | None):
        """로그인 직후, 예전에 내가 설정해둔 아이콘을 되살림(네트워크로 보내지는 않음).

        보낼 필요가 없는 이유: 커스텀 서버는 계정에 이미 저장해두고 입장 때 알아서
        내려주고, IRC는 채널에 입장하는 순간 JOIN 처리에서 자동으로 뿌려짐. 여기서는
        "내 아이콘이 뭐였는지"를 세션이 기억하게만 해두면 됨 - 이게 없으면 재시작 후
        프로필 창이 비어 보이고, IRC에선 남들에게 내 아이콘을 다시 못 보냄."""
        if not avatar_b64 or not self.my_id:
            return
        self.apply_avatar(self.my_id, avatar_b64)

    def normalize_channel(self, channel: str) -> str:
        return self.protocol.normalize_channel(channel)

    # ==================== 수신 처리 ====================

    def handle_incoming(self, raw):
        """소켓에서 받은 원시 메시지 한 건(커스텀=dict, IRC=IrcMessage)을 프로토콜에 위임"""
        self.protocol.handle_incoming(self, raw)

    # ==================== @호출 정책 (프로토콜 무관 - 우리 앱만의 규칙) ====================

    def display_name_for(self, user_id: str) -> str:
        return self.nicknames.get(user_id, user_id)

    def _mentioned_targets(self, channel: str, text: str) -> list[str]:
        """text의 @토큰들을 그 채널의 실제 참여자(닉네임 또는 아이디)로 해석"""
        tokens = MENTION_TOKEN_RE.findall(text)
        if not tokens:
            return []
        members = self.members.get(channel, set())
        by_display = {self.display_name_for(uid): uid for uid in members}
        by_id = {uid: uid for uid in members}
        resolved = []
        for token in tokens:
            target = by_display.get(token) or by_id.get(token)
            if target and target not in resolved:
                resolved.append(target)
        return resolved

    def _check_mention_cooldown(self, channel: str, text: str) -> tuple[str | None, int]:
        now = time.time()
        for target in self._mentioned_targets(channel, text):
            last = self.mention_cooldowns.get((channel, target))
            if last is not None and now - last < MENTION_COOLDOWN_SEC:
                remaining = int(MENTION_COOLDOWN_SEC - (now - last)) + 1
                return self.display_name_for(target), remaining
        return None, 0

    def _record_mention_cooldowns(self, channel: str, text: str):
        now = time.time()
        for target in self._mentioned_targets(channel, text):
            self.mention_cooldowns[(channel, target)] = now

    def _is_mentioned(self, text: str) -> bool:
        if not self.my_id:
            return False
        my_names = {self.my_id, self.display_name_for(self.my_id)}
        return any(token in my_names for token in MENTION_TOKEN_RE.findall(text))

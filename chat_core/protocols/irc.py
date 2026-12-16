"""실제 IRC 서버 프로토콜 전략 - ProtocolPort 구현체.

와이어 파싱/포맷팅 자체는 기존 irc_protocol.py(순수 모듈)를 그대로 재사용하고, 여기서는
"그 메시지가 세션 상태에 어떤 의미인지"만 다룸. 커스텀 프로토콜과 마찬가지로 명령 분기는
디스패치 테이블(_HANDLERS)로 둬서 새 IRC 명령 지원이 기존 코드 수정 없이 추가되게 함(OCP).
"""
import time

import battle_protocol
import irc_protocol
from chat_core import commands, constants, events
from chat_core.protocols.common_commands import CommonCommands

# 서버가 명령에 대한 답으로 돌려주는 숫자 응답 중 사용자에게 그대로 보여줄 것들.
# (MOTD/서버통계 같은 접속 직후 잡음은 여기 없으므로 조용히 무시됨)
# 아직 다 안 온 아이콘 전송을 몇 건까지 들고 있을지. 조각이 유실되면 그 전송은 영영
# 완성되지 않으므로, 상한 없이 두면 조용히 메모리가 쌓임
MAX_PENDING_AVATARS = 32
# 아이콘 한 장을 나눈 조각 수 상한(2000자 / 300자 = 7조각이면 충분하다, C-C03)
MAX_AVATAR_PARTS = 16

INFO_NUMERICS = {
    "301",  # RPL_AWAY - 상대가 자리비움
    "305", "306",  # 내 자리비움 해제/설정
    "311", "312", "313", "317", "318", "319", "330", "338", "671",  # WHOIS 응답들
    "321", "322", "323",  # LIST 응답들
    "324",  # 채널 모드
    "331", "332", "333",  # 채널 주제
    "341",  # INVITE 전송 확인
}


class IrcProtocol(CommonCommands):
    name = "irc"

    # 한 줄 512바이트라 300자씩 쪼개 보낸다 - 조각이 늘수록 하나라도 빠질 확률이 커진다
    avatar_limit = constants.AVATAR_MAX_B64_CHARS

    # ---------- 의도(내보내기) ----------
    def start_auth(self, session, user_id: str, password: str, mode: str) -> None:
        """IRC는 회원가입 개념이 없음 - mode와 무관하게 등록(registration) 핸드셰이크를 함"""
        session.pending_irc_nick = user_id
        # 회선이 바뀌어 재접속하면 예전 연결이 서버에 유령으로 남아 이 이름을 못 쓸 수
        # 있다(뒤에 _가 붙는다). 원래 무엇을 원했는지 기억해뒀다가 되찾는다
        session.wanted_nick = user_id
        session.nick_reclaim_pending = False
        session.nick_reclaim_attempts = 0
        session.nick_reclaim_next_at = 0.0
        session.irc_password = password
        session.irc_identified = False
        session.irc_nick_retries = 0
        session.cap_negotiating = False
        session.sasl_state = ""
        session.cap_available = []
        if password:
            # 비밀번호가 있으면 **접속 과정에서** 인증을 시도한다(SASL - 요즘 표준).
            # 서버가 지원하지 않으면 아래 CAP 처리에서 조용히 접고, 예전처럼 접속한 뒤
            # NickServ에게 귓속말로 인증한다
            session.cap_negotiating = True
            session.transport(irc_protocol.format_cap_ls())
            session.transport(irc_protocol.format_pass(password))
        session.transport(irc_protocol.format_nick(user_id))
        session.transport(irc_protocol.format_user(user_id, user_id))

    def create_channel(self, session, channel: str, key: str) -> None:
        """IRC는 채널 생성이 곧 입장임(먼저 들어간 사람이 채널을 만듦)"""
        self.join(session, channel, key)

    def join(self, session, channel: str, key: str) -> None:
        session.transport(irc_protocol.format_join(self.normalize_channel(channel), key or None))

    def leave(self, session, channel: str) -> None:
        session.transport(irc_protocol.format_part(channel))

    def send_chat(self, session, channel: str, text: str) -> None:
        """IRC 한 줄 한계(512바이트)에 맞춰 나눠 보낸다.

        나누지 않으면 **서버가 넘는 부분을 그냥 잘라버린다** - 보낸 사람 화면에는 전체가
        보이는데 남들에게는 뒷부분이 없는, 알아채기 어려운 상태가 된다(한글은 150자쯤에서
        걸린다). 그래서 보낸 사람 화면에도 나눈 그대로 보여준다 - 남들이 보는 것과 같아야
        "왜 잘렸지?"를 서로 확인할 수 있다.
        """
        kind, body = commands.classify_message(text)
        if kind == commands.KIND_ACTION:
            # /me 는 틀(\x01ACTION …\x01)째로 나누면 조각마다 틀이 깨진다 - 몸통을 나눈 뒤
            # 조각마다 틀을 씌운다(C-C05, 12-16)
            limit = irc_protocol.MAX_MESSAGE_BYTES - len(commands.format_action("").encode("utf-8"))
            pieces = [commands.format_action(p) for p in irc_protocol.split_message(body, limit)]
        else:
            pieces = irc_protocol.split_message(text)
        if len(pieces) > irc_protocol.MAX_MESSAGE_LINES:
            session.emit(events.CommandError(
                f"메시지가 너무 깁니다. {irc_protocol.MAX_MESSAGE_LINES}줄 이내로 나눠 보내주세요"
                f"(지금 {len(pieces)}줄 분량)."))
            return
        for piece in pieces:
            session.transport(irc_protocol.format_privmsg(channel, piece))
            # IRC 서버는 내가 보낸 메시지를 나에게 다시 돌려주지 않으므로 직접 로컬 에코를
            # 해야 함(커스텀 프로토콜과 달라지는 지점 - 세션이 아니라 프로토콜이 안다)
            session.deliver_message(channel, session.my_id, piece, mine=True, ts=time.time())

    def publish_avatar(self, session, avatar_b64: str) -> None:
        # 실제 IRC 서버는 아이콘 개념이 없으므로 PRIVMSG 안에 CTCP처럼 숨겨서
        # 우리 클라이언트끼리만 알아보게 보냄(내가 입장한 모든 채널에)
        for channel in session.joined_channels:
            self._send_avatar(session, channel, avatar_b64)

    @staticmethod
    def _send_avatar(session, target: str, avatar_b64: str) -> None:
        """아이콘을 512바이트에 맞춰 나눠 보냄. 대부분 한 줄로 끝남(실측 144~188자).

        조각이 여러 개여도 한 번에 내보냄 - 아이콘 변경은 자주 일어나는 일이 아니고,
        최악의 경우에도 5줄이라 IRC 서버의 연속 전송 허용치 안에 들어감."""
        for line in irc_protocol.format_ctcp_avatar(target, avatar_b64):
            session.transport(line)

    def publish_nickname(self, session, nickname: str) -> None:
        # IRC는 닉네임이 곧 접속 식별자라 서버가 승인해야 확정됨 - 낙관적으로 먼저 바꾸지 않고
        # NICK 요청 후 서버 응답(NICK 반영 / 충돌 오류)을 기다림
        session.nick_change_pending = True
        session.transport(irc_protocol.format_nick(nickname))

    def normalize_channel(self, channel: str) -> str:
        return irc_protocol.normalize_channel(channel)

    def channel_name_problem(self, channel: str) -> str:
        """방 이름 칸에 방 여러 개(쉼표)나 열쇠(띄어쓰기)를 넣었으면 그 이유(A-016 11번)."""
        return irc_protocol.channel_name_problem(channel)

    # ---------- 슬래시 명령 ----------
    def command_specs(self):
        return _SPECS

    def run_command(self, session, channel: str, name: str, args: str) -> bool:
        handler = _HANDLERS_BY_NAME.get(name)
        if handler is None:
            return False
        handler(self, session, channel, args)
        return True

    def _cmd_register(self, session, channel: str, args: str) -> None:
        """지금 쓰고 있는 이름으로 서버 계정을 만든다.

        서버의 이름 관리 서비스(NickServ)에 등록을 요청한다. 등록하면 그 뒤로는
        - 비밀번호로 인증해서 접속할 수 있고(접속 과정에서 바로 - SASL)
        - 회선이 바뀌어 이름이 밀려도 **즉시 되찾을 수 있다**(RECOVER)

        비밀번호는 채팅창에 보이지 않게 하지만, 서버로는 가야 하므로 공용 PC에서는
        주의하라고 알린다.
        """
        parts = args.split()
        if len(parts) < 2:
            session.emit(events.CommandError(f"사용법: {commands.REGISTER.usage}"))
            return
        password, email = parts[0], parts[1]
        session.transport(irc_protocol.format_privmsg(
            "NickServ", f"REGISTER {password} {email}"))
        session.emit(events.SystemNotice(
            channel,
            f"'{session.my_id}' 이름으로 서버 계정 만들기를 요청했습니다. "
            "서버가 보내는 답을 확인하세요(이메일 인증을 요구할 수 있습니다). "
            "등록이 끝나면 로그인 화면 비밀번호 칸에 그 비밀번호를 넣으면 됩니다."))

    def _cmd_notice(self, session, channel: str, args: str) -> None:
        if not args:
            session.emit(events.CommandError(f"사용법: {commands.NOTICE.usage}"))
            return
        if len(irc_protocol.encode_line(irc_protocol.format_notice(channel, args))) > 512:
            # 서버가 512바이트에서 잘라 버린다 - 내 화면엔 다 보이는데 남은 앞부분만 받는다(C-C23)
            session.emit(events.CommandError("공지가 너무 깁니다. 나눠서 보내 주세요."))
            return
        session.transport(irc_protocol.format_notice(channel, args))
        # NOTICE는 서버가 나에게 되돌려주지 않으므로 내 화면에도 직접 남김
        session.emit(events.SystemNotice(channel, f"[공지 보냄] {args}"))

    def _cmd_msg(self, session, channel: str, args: str) -> None:
        nick, _, text = args.partition(" ")
        if not nick or not text.strip():
            session.emit(events.CommandError(f"사용법: {commands.MSG.usage}"))
            return
        if len(irc_protocol.encode_line(irc_protocol.format_privmsg(nick, text.strip()))) > 512:
            session.emit(events.CommandError("귓속말이 너무 깁니다. 나눠서 보내 주세요."))
            return
        session.transport(irc_protocol.format_privmsg(nick, text.strip()))
        session.emit(events.SystemNotice(channel, f"{nick}님에게 귓속말: {text.strip()}"))

    def _cmd_names(self, session, channel: str, args: str) -> None:
        target = self.normalize_channel(args) if args else channel
        if not target:
            session.emit(events.CommandError("참여자를 조회할 채널이 없습니다."))
            return
        session.transport(irc_protocol.format_names(target))

    def _cmd_topic(self, session, channel: str, args: str) -> None:
        if not channel:
            session.emit(events.CommandError("채널에 먼저 입장하세요."))
            return
        session.transport(irc_protocol.format_topic(channel, args or None))

    def _cmd_whois(self, session, channel: str, args: str) -> None:
        if not args:
            session.emit(events.CommandError(f"사용법: {commands.WHOIS.usage}"))
            return
        session.transport(irc_protocol.format_whois(args.split()[0]))

    def _cmd_away(self, session, channel: str, args: str) -> None:
        session.transport(irc_protocol.format_away(args or None))

    def _cmd_invite(self, session, channel: str, args: str) -> None:
        nick, _, target = args.partition(" ")
        target = self.normalize_channel(target) if target.strip() else channel
        if not nick or not target:
            session.emit(events.CommandError(f"사용법: {commands.INVITE.usage}"))
            return
        session.transport(irc_protocol.format_invite(nick, target))

    def _cmd_kick(self, session, channel: str, args: str) -> None:
        nick, _, reason = args.partition(" ")
        if not nick or not channel:
            session.emit(events.CommandError(f"사용법: {commands.KICK.usage}"))
            return
        session.transport(irc_protocol.format_kick(channel, nick, reason.strip() or None))

    def _cmd_mode(self, session, channel: str, args: str) -> None:
        target, _, rest = args.partition(" ")
        if not target or not rest.strip():
            session.emit(events.CommandError(f"사용법: {commands.MODE.usage}"))
            return
        session.transport(irc_protocol.format_mode(target, rest.strip()))

    def _cmd_list(self, session, channel: str, args: str) -> None:
        session.transport(irc_protocol.format_list())

    def _cmd_quit(self, session, channel: str, args: str) -> None:
        session.transport(irc_protocol.format_quit(args or None))

    def _cmd_raw(self, session, channel: str, args: str) -> None:
        if not args:
            session.emit(events.CommandError(f"사용법: {commands.RAW.usage}"))
            return
        session.transport(args)

    # ---------- 수신 처리 ----------
    def handle_incoming(self, session, raw) -> None:
        handler = self._HANDLERS.get(raw.command)
        if handler is not None:
            handler(self, session, raw)
            return
        if raw.command in irc_protocol.NICK_COLLISION_NUMERICS:
            self._on_nick_collision(session, raw)
        elif raw.command in irc_protocol.CHANNEL_JOIN_ERROR_NUMERICS:
            session.emit(events.ChannelJoinFailed(
                "", irc_protocol.channel_join_error_text(raw.command, raw.trailing)))
        elif self._is_reportable_numeric(raw.command):
            # /whois, /list, /topic 같은 명령의 응답과 각종 오류(4xx/5xx)를 그대로 보여줌.
            # 이게 없으면 명령은 나가는데 답이 화면에 아무것도 안 떠서 먹통처럼 보임
            session.emit(events.SystemNotice(session.active_channel, self._numeric_text(raw)))

    @staticmethod
    def _is_reportable_numeric(command: str) -> bool:
        if command in INFO_NUMERICS:
            return True
        # isascii(): '²' 처럼 isdigit() 만 통과하고 int() 는 못 읽는 글자를 거른다
        # 세 자리만 본다(C-C29) - 아주 긴 숫자 줄은 int() 가 ValueError 를 낸다
        return (len(command) == 3 and command.isascii() and command.isdigit()
                and "400" <= command <= "599")

    @staticmethod
    def _numeric_text(msg) -> str:
        # 숫자 응답은 첫 파라미터가 항상 내 닉네임이라 빼고, 나머지를 사람이 읽을 수 있게 이어붙임
        parts = [p for p in msg.params[1:] if p]
        return " ".join(parts) if parts else msg.raw.strip()

    def _on_topic(self, session, msg):
        channel = msg.params[0] if msg.params else session.active_channel
        session.emit(events.SystemNotice(
            channel, f"{msg.source_nick}님이 주제를 바꿨습니다: {msg.trailing}"
        ))

    def _on_kick(self, session, msg):
        channel = msg.params[0] if msg.params else ""
        target = msg.params[1] if len(msg.params) > 1 else ""
        reason = msg.trailing if len(msg.params) > 2 else ""
        self._names_drop(session, channel, target)
        session.remove_member(channel, target)
        suffix = f" ({reason})" if reason else ""
        session.emit(events.SystemNotice(
            channel, f"{target}님이 내보내졌습니다{suffix}.", ts=time.time()))
        if target == session.my_id:
            session.forget_channel(channel)
            session.emit(events.ChannelLeft(channel))

    def _on_invite(self, session, msg):
        channel = msg.trailing or (msg.params[1] if len(msg.params) > 1 else "")
        session.emit(events.SystemNotice(
            session.active_channel, f"{msg.source_nick}님이 {channel}(으)로 초대했습니다."
        ))

    def _on_mode(self, session, msg):
        target = msg.params[0] if msg.params else ""
        rest = " ".join(msg.params[1:])
        session.emit(events.SystemNotice(
            target if target.startswith("#") else session.active_channel,
            f"{msg.source_nick or '서버'}: 모드 {target} {rest}".strip(),
        ))

    def _on_ping(self, session, msg):
        # 연결 유지의 핵심 - UI 상태와 무관하게 즉시 응답해야 서버가 끊지 않음
        session.transport(irc_protocol.format_pong(msg.trailing))

    def _on_welcome(self, session, msg):
        # 서버가 001 응답 첫 파라미터로 실제로 확정된 닉네임을 알려줌 - 우리가 보낸 닉네임과
        # 다를 수 있음(길이 제한/치환 등). 이걸 안 읽고 우리가 보낸 값을 쓰면 엉뚱한 이름이 남음
        confirmed = msg.params[0] if msg.params else session.pending_irc_nick
        session.set_identity(confirmed)
        # SASL로 이미 인증했으면 귓속말을 또 보내지 않는다. 인증이 **실패**한 경우도
        # 마찬가지다 - 같은 비밀번호로 다시 시도해봐야 똑같이 실패하고 서버 오류 문구만
        # 한 줄 더 쌓인다(사용자에게는 안내를 이미 한 줄 보냈다)
        if (session.irc_password and not session.irc_identified
                and session.sasl_state != "실패"):
            session.irc_identified = True
            session.transport(
                irc_protocol.format_privmsg("NickServ", f"IDENTIFY {session.irc_password}")
            )

    def _on_nick_collision(self, session, msg):
        if session.nick_reclaim_pending:
            # 원래 이름을 되찾으려던 시도가 막힌 것 - 유령 세션이 아직 안 사라졌다.
            # 사용자가 한 일이 아니므로 알리지 않고, 다음 기회에 다시 시도한다
            session.nick_reclaim_pending = False
            return
        if session.nick_change_pending:
            # 접속 후 명시적으로 요청한 닉네임 변경이 거부된 경우 - 연결은 끊지 않고 실패만 알림
            session.nick_change_pending = False
            session.emit(events.NicknameChangeFailed(msg.trailing or "이미 사용 중인 닉네임입니다."))
            return
        if not session.my_id and session.irc_nick_retries < irc_protocol.MAX_NICK_RETRIES:
            # 접속 중에 이름이 막힌 것 - 유령이 쥐고 있을 수 있으니 서비스에 한 번 부탁해
            # 본다(비밀번호가 있을 때만 의미가 있다). 그래도 안 되면 _를 붙여 들어간 뒤
            # 나중에 되찾는다
            if session.irc_nick_retries == 0:
                self._ask_services_to_recover(session)
            # 아직 등록(RPL_WELCOME) 전이면 밑줄을 붙여 자동 재시도
            session.irc_nick_retries += 1
            session.pending_irc_nick += "_"
            session.emit(events.NicknameRetrying(session.pending_irc_nick))
            session.transport(irc_protocol.format_nick(session.pending_irc_nick))
        else:
            session.emit(events.AuthFailed("사용 가능한 닉네임이 없습니다. 다른 닉네임으로 다시 시도하세요."))

    @staticmethod
    def _names_key(session, channel: str) -> str:
        """IRC 채널 이름은 대소문자를 구분하지 않는다.

        서버가 353과 366에서 다른 표기로 돌려주면(`#pdlab` / `#PDLab`) 버퍼 키가 어긋나
        모아둔 이름이 통째로 유실된다. 내가 들어가 있는 채널 이름으로 맞춰준다.
        """
        for joined in session.joined_channels:
            if joined.lower() == channel.lower():
                return joined
        return channel

    def _names_drop(self, session, channel: str, nick: str):
        """모으던 이름 목록에서 그 사람을 뺀다(353~366 사이에 나간 사람, C-C17)."""
        key = self._names_key(session, channel)
        if key in session.irc_names_buffer:
            session.irc_names_buffer[key] = [u for u in session.irc_names_buffer[key] if u != nick]

    def _on_namreply(self, session, msg):
        channel = msg.params[2] if len(msg.params) > 2 else ""
        key = self._names_key(session, channel)
        session.irc_names_buffer.setdefault(key, []).extend(irc_protocol.parse_names_reply(msg))

    def _on_endofnames(self, session, msg):
        # NAMREPLY는 여러 줄로 쪼개져 오므로 모아뒀다가 ENDOFNAMES에서 한 번에 확정함.
        # 이 버퍼링을 안 하고 NAMREPLY마다 누적만 하면(예전 CLI가 그랬음) 채널을 나간 사람이
        # 멤버 목록에서 영영 안 지워지는 버그가 생김
        channel = msg.params[1] if len(msg.params) > 1 else ""
        key = self._names_key(session, channel)
        members = session.irc_names_buffer.pop(key, [])
        if key not in session.joined_channels:
            # 나간 뒤에 늦게 온 목록이거나 안 들어간 방을 /names 로 본 것 - 그 방 참여자 목록을
            # 되살리지 않는다(C-C27)
            return
        if not members:
            # 353 없이 366만 날아오는 경우가 있다(다른 데서 NAMES를 부르거나, 요청이
            # 겹쳐서 두 번째 366이 빈 버퍼를 만나거나). 그걸 그대로 반영하면 **참여자
            # 목록이 통째로 비어버린다** - "참여자가 다 사라져서 빈 공간으로 보인다"는
            # 제보의 원인. 내가 들어가 있는 채널이 빈 목록일 수는 없으므로(최소한 내가
            # 있다) 빈 결과는 반영하지 않는다.
            return
        session.replace_members(key, sorted(set(members)))

    def _on_join(self, session, msg):
        nick = msg.source_nick
        channel = msg.trailing or (msg.params[0] if msg.params else "")
        if nick == session.my_id:
            session.add_member(channel, nick)
            session.enter_channel(channel, f"{channel} 입장 완료")
            session.transport(irc_protocol.format_names(channel))
            my_avatar = session.avatars.get(session.my_id)
            if my_avatar:
                # 방금 입장한 채널의 기존 멤버들에게 내 아이콘을 알려줌
                self._send_avatar(session, channel, my_avatar)
        else:
            # 이름 목록을 모으는 중이면(353~366 사이) 거기에도 넣는다 - 안 그러면 366 이
            # 모아 둔 옛 목록으로 덮어 방금 들어온 사람이 빠진다(C-C17)
            key = self._names_key(session, channel)
            if key in session.irc_names_buffer:
                session.irc_names_buffer[key].append(nick)
            session.add_member(channel, nick)
            session.emit(events.SystemNotice(
                channel, f"{nick}님이 입장했습니다.", ts=time.time()))
            my_avatar = session.avatars.get(session.my_id)
            if my_avatar:
                # 새로 들어온 사람에게만 1:1로 알려줌(채널 전체에 다시 뿌릴 필요 없음)
                self._send_avatar(session, nick, my_avatar)

    def _on_part(self, session, msg):
        nick = msg.source_nick
        channel = msg.params[0] if msg.params else ""
        self._names_drop(session, channel, nick)
        session.remove_member(channel, nick)
        session.emit(events.SystemNotice(channel, f"{nick}님이 나갔습니다.", ts=time.time()))
        if nick == session.my_id:
            session.forget_channel(channel)
            session.emit(events.ChannelLeft(channel))

    def _on_quit(self, session, msg):
        # QUIT은 채널 정보가 없으므로 그 닉네임이 있던 모든 채널에 반영
        nick = msg.source_nick
        for key in list(session.irc_names_buffer):
            session.irc_names_buffer[key] = [u for u in session.irc_names_buffer[key] if u != nick]
        for channel in list(session.members.keys()):
            if nick in session.members.get(channel, set()):
                session.remove_member(channel, nick)
                session.emit(events.SystemNotice(
                    channel, f"{nick}님이 접속을 종료했습니다.", ts=time.time()))

    def _on_nick(self, session, msg):
        old_nick = msg.source_nick
        new_nick = msg.trailing or (msg.params[0] if msg.params else "")
        for key in list(session.irc_names_buffer):
            session.irc_names_buffer[key] = [new_nick if u == old_nick else u
                                             for u in session.irc_names_buffer[key]]
        if old_nick == session.my_id:
            session.nick_change_pending = False
            # 되찾기가 성공한 것이면 여기서 정리된다(원하는 이름이 되었으므로)
            session.nick_reclaim_pending = False
            if new_nick == session.wanted_nick:
                session.nick_reclaim_attempts = 0
                session.nick_reclaim_next_at = 0.0
            session.set_identity(new_nick)
        for channel in list(session.members.keys()):
            if old_nick in session.members.get(channel, set()):
                session.remove_member(channel, old_nick)
                session.add_member(channel, new_nick)
                session.emit(events.SystemNotice(
                    channel, f"{old_nick}님이 {new_nick}(으)로 닉네임을 변경했습니다."
                ))

    def request_client_version(self, session, user_id: str) -> None:
        session.transport(irc_protocol.format_ctcp_version_request(user_id))

    @staticmethod
    def _ask_services_to_recover(session) -> bool:
        """유령이 잡고 있는 내 이름을 **즉시** 되찾아 달라고 서비스에 부탁한다.

        회선이 뽑히듯 끊기면(와이파이<->랜선 전환 등) 서버는 그 연결이 죽은 줄 모르고
        최대 180초 동안 이름을 붙잡고 있다. 그동안 재접속하면 이름 뒤에 _가 붙는다.

        실측(home.pdlab.kr, 2026-08-14): 이 서버의 NickServ는 GHOST가 없고 RECOVER를
        쓴다 - "다른 사람이 내 이름을 쥐고 있으면 죽인다(옛 GHOST와 같음)".
        **다만 그 이름이 등록돼 있어야 하고 비밀번호가 필요하다.** 비밀번호가 없으면
        할 수 있는 게 없으므로 조용히 넘어가고, 유령이 저절로 사라질 때까지 기다린다.
        """
        if not session.irc_password or not session.wanted_nick:
            return False
        session.transport(irc_protocol.format_privmsg(
            "NickServ", f"RECOVER {session.wanted_nick} {session.irc_password}"))
        return True

    def reclaim_nickname(self, session) -> None:
        """원래 이름을 다시 요청해 본다. 실패해도 조용히 넘어간다.

        유령 세션은 서버가 핑 타임아웃(실측 180초)으로 정리하므로, 그전까지는 계속
        거절당한다. 거절을 오류로 보여주면 사용자는 영문도 모르고 놀라기만 하므로,
        되찾기 중의 거절은 조용히 삼키고 다음 기회에 다시 시도한다.
        """
        if session.nick_reclaim_pending:
            return
        if session.nick_reclaim_attempts >= constants.NICK_RECLAIM_MAX_ATTEMPTS:
            # 여기까지 왔으면 유령이 아니라 **진짜 다른 사람**이 그 이름을 쓰는 중이다.
            # 계속 두드려봐야 안 되고, 서버 눈에는 닉네임 변경 홍수로 보인다
            return
        now = time.time()
        if now < session.nick_reclaim_next_at:
            return
        # 시도할수록 간격을 늘린다(최대 5분). 비밀번호가 있으면 서비스가 유령을 바로
        # 죽여주므로 처음 몇 번은 아주 짧게 - 그래야 _가 붙은 채로 머물지 않는다
        base = (constants.NICK_RECLAIM_FAST_DELAY_SEC if session.irc_password
                else constants.NICK_RECLAIM_FIRST_DELAY_SEC)
        delay = min(constants.NICK_RECLAIM_MAX_DELAY_SEC,
                    base * (2 ** session.nick_reclaim_attempts))
        session.nick_reclaim_next_at = now + delay
        session.nick_reclaim_attempts += 1
        session.nick_reclaim_pending = True
        # 비밀번호가 있으면 유령을 즉시 쫓아낼 수 있다(등록된 이름일 때). 없으면 그냥
        # 요청만 해보고, 유령이 사라지는 순간 성공한다
        self._ask_services_to_recover(session)
        session.transport(irc_protocol.format_nick(session.wanted_nick))

    def keepalive(self, session) -> None:
        # 서버가 물어보기를 기다리지 않고 우리가 먼저 확인한다. 답(PONG)이 오면 살아
        # 있는 것이고, 계속 조용하면 죽은 연결이라 다시 붙어야 한다
        session.transport(irc_protocol.format_ping(session.host or "keepalive"))

    def disconnect_gracefully(self, session, reason: str) -> None:
        """나가기 전에 QUIT을 보낸다.

        안 보내고 그냥 소켓을 끊으면 서버는 한참 뒤에야(핑 응답이 없어서) 나간 걸 알아챈다.
        그동안 채널 사람들 목록에는 유령처럼 남아 있고, 나중에 "Ping timeout"으로 나갔다고
        뜬다. QUIT을 보내면 그 자리에서 깔끔하게 빠지고 남긴 말도 함께 보인다.
        """
        session.transport(irc_protocol.format_quit(reason or None))

    def request_client_versions_in_channel(self, session, channel: str) -> None:
        """채널 전체에 **한 줄**로 물어본다.

        개인 메시지를 여러 명에게 보내는 것을 막아둔 서버(실제 사례: UnrealIRCd의
        "Multi-target messaging is not allowed")에서 쓰는 우회로다. 대상이 채널 하나뿐이라
        그 규칙에 걸리지 않고, 답할 수 있는 클라이언트는 각자 NOTICE로 답한다.

        대신 채널에 있는 모두의 클라이언트에 요청이 한 번 도달하므로 **꼭 필요할 때
        한 번만** 쓴다(개인별로 묻는 길이 막혔을 때, 채널당 한 번).
        """
        session.transport(irc_protocol.format_ctcp_version_request(channel))

    def _on_privmsg(self, session, msg):
        sender = msg.source_nick
        target = msg.params[0] if msg.params else ""
        text = msg.trailing
        if irc_protocol.is_ctcp_version_request(text):
            # 남이 우리에게 "무슨 프로그램 쓰냐"고 물어온 것 - 예의상 답한다.
            # (이 답이 있어야 우리 사용자끼리도 서로를 알아본다)
            # **같은 사람에게는 3초에 한 번만**(C-C04, 12-16) - 연달아 물어 우리 답으로 서버
            # 폭주 한도를 채우게 하면 우리가 끊긴다. 다른 사람의 물음은 따로 센다
            if self._version_reply_allowed(sender):
                session.transport(
                    irc_protocol.format_ctcp_version_reply(sender, constants.our_client_version()))
            return
        if (irc_protocol.is_ctcp_frame(text)
                and commands.classify_message(text)[0] != commands.KIND_ACTION):
            # (/me 는 틀로 시작해도 사람 말이다 - 숨기지 않고 아래에서 보여 준다, C-C05)
            # 우리끼리 쓰는 숨김 프레임은 채팅으로 표시하거나 기록에 남기지 않음.
            # 해석에 실패해도 여기서 끝내는 게 중요함 - 서버가 512바이트에서 잘라버린
            # 프레임을 그냥 흘려보내면 잘린 base64 쓰레기가 채널에 그대로 뜬다
            # (실측으로 확인한 실제 증상)
            if battle_protocol.is_battle_notice(text):
                self._handle_battle_notice(session, sender, target, text)
                return
            self._handle_avatar_frame(session, sender, text)
            return
        ts = time.time()
        if not target.startswith(("#", "&", "+", "!")):
            # 귓속말은 별도 채널이 없으므로 지금 보고 있는 채널에 표시(기존 동작 유지).
            # **채널 모양이 아닌 대상은 모두 귓속말로 본다**(C-C01, 12-16) - 내 닉네임과 글자
            # 크기가 다르거나 닉네임이 막 바뀌는 중이면 예전엔 그 이름을 "채널"로 기록해 올렸다.
            # "@#방"(방장에게만) 같은 대상도 방 전체 말이 아니므로 여기로 온다
            if session.active_channel:
                session.deliver_message(
                    session.active_channel, f"{sender} (귓속말)", text,
                    mine=False, ts=ts, record_history=False,
                )
        else:
            # 들어가 있는 채널 이름으로 맞추고(대소문자), **들어가 있는 채널 말만** 기록한다
            # (C-C26, 12-16) - 안 들어간 방 말이 그 방 하루치 기록으로 올라가지 않게
            channel = self._names_key(session, target)
            session.deliver_message(channel, sender, text, mine=False, ts=ts,
                                    record_history=channel in session.joined_channels)

    VERSION_REPLY_GAP_SEC = 3.0

    def _version_reply_allowed(self, sender: str) -> bool:
        """이 사람에게 지금 VERSION 답을 보내도 되는가(전략 객체는 세션마다 하나다)."""
        if not sender:
            return False
        now = time.monotonic()
        replied = getattr(self, "_version_replied", None)
        if replied is None:
            replied = self._version_replied = {}
        if now < replied.get(sender, float("-inf")):
            return False
        if len(replied) > 200:
            # 오래 묻지 않은 사람은 잊는다(끝없이 쌓이지 않게)
            for nick in [n for n, until in replied.items() if until <= now]:
                del replied[nick]
        replied[sender] = now + self.VERSION_REPLY_GAP_SEC
        return True

    @staticmethod
    def _handle_battle_notice(session, sender: str, target: str, text: str):
        """"이 방으로 와라" - 배틀크루저 전투 방 번호.

        내가 연 방 알림이 나에게 되돌아오는 일은 없지만(IRC는 보낸 걸 안 돌려준다),
        다른 클라이언트가 흉내낸 값일 수도 있으므로 방 번호 모양을 먼저 검사한다.
        """
        room = battle_protocol.parse_room_notice(text)
        if not room or sender == session.my_id:
            return
        channel = target if target.startswith("#") else session.active_channel
        if channel:
            session.emit(events.BattleRoomOpened(channel, sender, room))

    def announce_battle_room(self, session, channel: str, room: str) -> None:
        """채널에 방 번호를 알린다. **주소는 안 실린다.**"""
        session.transport(irc_protocol.format_privmsg(
            channel, battle_protocol.format_room_notice(room)))

    def _handle_avatar_frame(self, session, sender: str, text: str):
        """조각난 아이콘 프레임을 모아서 다 오면 반영.

        조각이 하나라도 빠지면(잘렸거나 유실) 아무 것도 하지 않는다 - 아이콘이 안 보이는
        건 사소하지만, 깨진 데이터를 아이콘이라고 우기면 더 이상하므로.
        """
        parsed = irc_protocol.parse_ctcp_avatar(text)
        if parsed is None:
            return  # 잘렸거나 우리가 모르는 CTCP - 조용히 버림(채팅으로 새면 안 됨)
        transfer_id, index, total, chunk = parsed
        # 크기를 먼저 본다(C-C03, 12-16). 우리 앱은 300자씩 최대 7조각(2000자)만 보낸다
        if not sender or total > MAX_AVATAR_PARTS or len(chunk) > self.avatar_limit:
            return
        if total > 1 and (not chunk or len(chunk) > irc_protocol.AVATAR_CHUNK_PAYLOAD):
            return
        # 이 프레임은 우리 클라이언트만 보낸다. 즉 **한 줄도 안 물어보고** 상대가 춥채팅인
        # 것을 알 수 있다 - 물어보기가 막힌 서버에서도 우리끼리는 서로 알아본다
        if sender not in session.client_versions:
            session.apply_client_version(sender, constants.our_client_version())
        if total == 1:
            session.apply_avatar(sender, chunk)
            return

        # 총수까지 열쇠에 넣는다 - 같은 전송 번호에 총수가 다른 조각이 섞이면 예전엔 빈
        # 번호를 꺼내다 KeyError 가 났다(남이 보낸 한 줄로 받는 쪽 처리가 터짐)
        key = (sender, transfer_id, total)
        parts = session.irc_avatar_chunks.setdefault(key, {})
        parts[index] = chunk
        if len(parts) < total:
            # 아직 덜 왔음. 미완성 전송이 계속 쌓이면 메모리를 먹으므로 상한을 둠
            if len(session.irc_avatar_chunks) > MAX_PENDING_AVATARS:
                oldest = next(iter(session.irc_avatar_chunks))
                session.irc_avatar_chunks.pop(oldest, None)
            return
        session.irc_avatar_chunks.pop(key, None)
        joined = "".join(parts[i] for i in range(1, total + 1))
        if len(joined) <= self.avatar_limit:
            session.apply_avatar(sender, joined)

    def _on_notice(self, session, msg):
        version = irc_protocol.parse_ctcp_version_reply(msg.trailing)
        if version is not None:
            # 우리가 물어본 것에 대한 답 - 채팅창에 띄우지 않고 조용히 기록만 한다
            session.apply_client_version(msg.source_nick, version)
            return
        if irc_protocol.is_ctcp_frame(msg.trailing):
            # 우리가 모르는 CTCP 응답(예: "ERRMSG that is an unknown CTCP query").
            # 기계끼리 주고받는 말이라 사람에게 보여줄 것이 아니다 - 실제로 이게 채팅창에
            # 그대로 뜬 적이 있다
            return
        # 등록 전에는 채널이 없으므로 빈 채널로 보냄 - 어댑터가 로그인 화면 등에 표시
        channel = session.active_channel if session.my_id else ""
        session.emit(events.SystemNotice(channel, msg.trailing))

    def _on_error(self, session, msg):
        session.emit(events.ConnectionClosed(msg.trailing or ""))

    def _on_cap(self, session, msg):
        """서버의 CAP 응답. 지원하면 SASL을 요청하고, 아니면 협상을 바로 끝낸다."""
        sub, items, more = irc_protocol.parse_cap(msg)
        if sub == "LS":
            # 목록이 여러 줄로 나뉘어 올 수 있다 - 다 모은 뒤에 판단해야 한다
            session.cap_available.extend(items)
            if more:
                return
            supports_sasl = any(item.split("=")[0].lower() == "sasl"
                                for item in session.cap_available)
            if supports_sasl and session.irc_password:
                session.sasl_state = "요청함"
                session.transport(irc_protocol.format_cap_req("sasl"))
                return
            self._end_cap(session)          # 못 쓰면 붙잡고 있지 않는다
        elif sub == "ACK" and any("sasl" in item.lower() for item in items):
            session.sasl_state = "진행중"
            session.transport(irc_protocol.format_authenticate("PLAIN"))
        elif sub == "NAK":
            self._end_cap(session)

    def _on_authenticate(self, session, msg):
        """서버가 "+"를 보내면 계정과 비밀번호를 실어 보낸다."""
        token = (msg.params[0] if msg.params else "") or msg.trailing
        if token.strip() != "+":
            return
        session.transport(irc_protocol.format_authenticate(
            irc_protocol.sasl_plain_payload(session.wanted_nick or session.pending_irc_nick,
                                            session.irc_password)))

    def _on_sasl_done(self, session, msg):
        """인증 성공(903). 이제 서버가 나를 그 이름의 주인으로 안다."""
        session.sasl_state = "성공"
        session.irc_identified = True       # NickServ에게 또 보낼 필요가 없다
        self._end_cap(session)

    def _on_sasl_failed(self, session, msg):
        """인증 실패(904 등). 접속 자체는 계속한다 - 로그인 못 했다고 채팅까지 막을
        이유는 없다.

        **무엇을 하면 되는지까지 알려준다.** 서버가 주는 말은 "SASL authentication
        failed" 한 줄이라, 그대로 띄우면 사용자는 뭐가 잘못됐는지 알 수 없다. 실제로
        가장 흔한 이유는 **그 이름이 서버에 등록돼 있지 않은 것**이다(실측: 이 서버의
        NickServ가 "Nick ... isn't registered"라고 답한다). 등록하지 않았다면 비밀번호는
        아무 소용이 없으므로, 등록 방법과 "비워도 접속된다"는 사실을 함께 알린다.
        """
        session.sasl_state = "실패"
        self._end_cap(session)
        # 그냥 지나가면 로그인된 것처럼 보인다. 접속을 멈추고 사용자에게 돌려보낸다
        session.emit(events.AuthFailed(constants.SASL_FAILED_HELP))

    @staticmethod
    def _end_cap(session):
        if session.cap_negotiating:
            session.cap_negotiating = False
            session.transport(irc_protocol.format_cap_end())

    _HANDLERS = {
        "PING": _on_ping,
        "CAP": _on_cap,
        "AUTHENTICATE": _on_authenticate,
        "903": _on_sasl_done,
        "904": _on_sasl_failed,
        "905": _on_sasl_failed,
        "906": _on_sasl_failed,
        "907": _on_sasl_failed,
        irc_protocol.RPL_WELCOME: _on_welcome,
        irc_protocol.RPL_NAMREPLY: _on_namreply,
        irc_protocol.RPL_ENDOFNAMES: _on_endofnames,
        "JOIN": _on_join,
        "PART": _on_part,
        "QUIT": _on_quit,
        "NICK": _on_nick,
        "PRIVMSG": _on_privmsg,
        "NOTICE": _on_notice,
        "TOPIC": _on_topic,
        "KICK": _on_kick,
        "INVITE": _on_invite,
        "MODE": _on_mode,
        "ERROR": _on_error,
    }


# 실제 IRC 서버가 상대라 표준 명령을 거의 다 그대로 쓸 수 있음.
# 표를 클래스 밖에 두는 이유: 클래스 본문 안에서는 위에서 정의한 메서드를 참조할 수 있지만
# 상속받은 COMMON_COMMANDS(부모 클래스 속성)는 아직 이름공간에 없어서 합칠 수 없음.
_COMMANDS = {
    **CommonCommands.COMMON_COMMANDS,
    commands.NOTICE: IrcProtocol._cmd_notice,
    commands.MSG: IrcProtocol._cmd_msg,
    commands.NAMES: IrcProtocol._cmd_names,
    commands.TOPIC: IrcProtocol._cmd_topic,
    commands.WHOIS: IrcProtocol._cmd_whois,
    commands.REGISTER: IrcProtocol._cmd_register,
    commands.AWAY: IrcProtocol._cmd_away,
    commands.INVITE: IrcProtocol._cmd_invite,
    commands.KICK: IrcProtocol._cmd_kick,
    commands.MODE: IrcProtocol._cmd_mode,
    commands.LIST: IrcProtocol._cmd_list,
    commands.QUIT: IrcProtocol._cmd_quit,
    commands.RAW: IrcProtocol._cmd_raw,
}
_SPECS = sorted(_COMMANDS, key=lambda spec: spec.name)
_HANDLERS_BY_NAME = {spec.name: handler for spec, handler in _COMMANDS.items()}

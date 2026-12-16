"""참여자 프로필을 중계 서버로 주고받기 - 상대가 없어도 얼굴이 보이게.

## 무엇을 푸는가
아이콘은 지금까지 **채팅 통로로** 오갔다. IRC는 한 줄이 512바이트를 못 넘어서 아이콘
하나를 300자씩 쪼개 보내야 했고(CLAUDE.md 2-2), 조각이 하나라도 빠지면 아무것도 안 떴다.
게다가 **상대가 접속해 있어야만** 받을 수 있어서, 새로 들어온 사람이 생길 때마다 모두가
자기 아이콘을 다시 뿌려야 했다.

여기 두면 조각낼 일이 없고, 그 사람이 지금 없어도 얼굴을 볼 수 있다.

## 채팅으로 주고받는 길은 그대로 둔다
`chat_core/protocols/irc.py`의 CTCP 아바타 코드는 **하나도 안 건드렸다.** 중계 서버가
내려갔거나 상대가 옛 버전이면 지금처럼 동작해야 하고, 나중에 다시 쓸 수도 있다.
둘 다 들어오면 나중에 온 것이 이긴다 - 둘 다 그 사람이 스스로 올린 것이라 우열이 없다.

## 내 얼굴을 남이 못 바꾸게
중계 서버에는 계정이 없다. 채팅 통로로 주고받을 때는 IRC 서버가 닉네임을 지켜줬는데,
여기로 옮기면서 그 보호가 사라진다. 그래서 처음 올릴 때 서버가 주는 표(token)를 받아
**내 컴퓨터에 적어두고** 다음부터 같이 보낸다. 표가 없으면 서버가 안 고쳐준다.

## 물어보는 횟수를 아낀다
참여자 여섯이면 요청도 여섯 번이 된다. 한 번에 묶어 묻고, **한 번 받아온 사람은 다시
묻지 않는다**(CTCP VERSION을 아껴 묻는 것과 같은 이유).
"""
import json
import shutil
import tempfile
import os

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

import app_paths
import relay

TOKEN_FILE = os.path.join(app_paths.data_dir(), "profile_tokens.json")

# 서버가 한 번에 받아주는 수(features/profiles.py의 batch_size와 맞춘 값)
MAX_LOOKUP = 60

REQUEST_TIMEOUT_MS = 15_000

# 참여자 목록이 바뀔 때마다 곧바로 묻지 않고 조금 모은다(들락거릴 때 요청이 쏟아진다)
LOOKUP_DELAY_MS = 900


def load_tokens() -> dict[str, str]:
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fp:
            saved = json.load(fp)
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def save_token(who: str, token: str):
    """표를 잃으면 내 얼굴을 내가 못 고치게 되므로 반드시 남긴다.

    A-015 12번 뒤로는 표를 잃으면 관리자가 풀어 줘야 한다. 그래서(C-C20, 12-16)
    - 있는 파일을 **못 읽으면 덮지 않는다**(잠깐 잠긴 파일을 빈 것으로 보고 새 표 하나만 적으면
      다른 서버·이름의 표가 다 사라진다). 깨진 파일은 옆에 `.broken` 으로 남기고 새로 쓴다
    - 임시 파일에 다 쓴 뒤 바꿔 끼운다(쓰다가 꺼져도 반쯤 쓴 파일이 남지 않게)
    """
    if not who or not token:
        return
    try:
        with open(TOKEN_FILE, encoding="utf-8") as fp:
            tokens = json.load(fp)
        if not isinstance(tokens, dict):
            raise ValueError("표 파일 모양이 아님")
    except FileNotFoundError:
        tokens = {}
    except (ValueError, RecursionError):
        try:
            shutil.copyfile(TOKEN_FILE, TOKEN_FILE + ".broken")
        except OSError:
            return              # 깨진 원본을 남기지 못하면 덮지 않는다
        tokens = {}
    except OSError:
        return                  # 지금은 못 읽는다(잠김 등) - 다음에 다시 받으면 그때 적는다
    if tokens.get(who) == token:
        return
    tokens[who] = token
    folder = os.path.dirname(os.path.abspath(TOKEN_FILE))
    temp = ""
    try:
        os.makedirs(folder, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder,
                                         suffix=".tmp", delete=False) as fp:
            temp = fp.name
            json.dump(tokens, fp)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(temp, TOKEN_FILE)
        temp = ""
    except OSError:
        pass
    finally:
        if temp:
            try:
                os.remove(temp)
            except OSError:
                pass


class ProfileSync(QObject):
    """내 프로필을 올리고, 남의 프로필을 받아온다."""

    profile_known = Signal(str, str, str)   # 닉네임, 아이콘(base64), 표시이름
    client_known = Signal(str, dict)        # 닉네임, {app, version, platform}

    def __init__(self, protocol: str, host: str, port: int, parent=None):
        super().__init__(parent)
        self._protocol = protocol
        self._host = host
        self._port = port
        self._manager = QNetworkAccessManager(self)
        self._asked: set[str] = set()      # 이미 물어본 사람 - 다시 안 묻는다
        self._pending: list[str] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(LOOKUP_DELAY_MS)
        self._timer.timeout.connect(self._ask_now)

    # ------------------------------------------------------------ 올리기
    def publish(self, nick: str, avatar_b64=None, client=None, on_refused=None):
        """내 프로필을 올린다. 처음이면 서버가 주는 표를 받아 적어둔다.

        **안 넘긴 칸은 보내지 않는다.** 서버는 안 온 칸을 그대로 두므로, 아이콘만
        바꿀 때 프로그램 정보가 지워지거나 그 반대가 되는 일이 없다.

        [on_refused] 를 주면 서버가 거절했을 때 (HTTP 상태, 서버 문구)로 부른다. 사람이 아이콘을
        고친 때만 준다 - 로그인 때마다 알리면 시끄럽다(A-016 헷갈림 막기, 프로필 1.2.0)
        """
        if not nick:
            return
        who = self._who(nick)
        body = {"nick": nick, "token": load_tokens().get(who, "")}
        if avatar_b64 is not None:
            body["avatar"] = avatar_b64 or ""
        if client is not None:
            body["client"] = client
        request = QNetworkRequest(QUrl(f"{relay.PROFILES_URL}/{who}"))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        reply = self._manager.put(
            request, QByteArray(json.dumps(body, ensure_ascii=False).encode("utf-8")))
        self._guard(reply)

        def done():
            if reply.error() == reply.NetworkError.NoError:
                try:
                    answer = json.loads(bytes(reply.readAll()).decode("utf-8"))
                except (ValueError, RecursionError):
                    answer = {}
                # 사전이 아닌 답(목록 등)에 .get 을 부르면 신호 처리 중에 터졌다(C-C09)
                token = answer.get("token") if isinstance(answer, dict) else None
                if isinstance(token, str):
                    save_token(who, token)
            elif on_refused is not None:
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                try:
                    answer = json.loads(bytes(reply.readAll()).decode("utf-8"))
                except (ValueError, RecursionError, UnicodeDecodeError):
                    answer = {}
                text = answer.get("error") if isinstance(answer, dict) else ""
                on_refused(int(status or 0), text if isinstance(text, str) else "")
            reply.deleteLater()

        reply.finished.connect(done)

    # ---------------------------------------------------------- 받아오기
    def want(self, nicks):
        """이 사람들 얼굴이 필요하다. 이미 물어본 사람은 알아서 건너뛴다."""
        fresh = [nick for nick in nicks
                 if nick and nick not in self._asked and nick not in self._pending]
        if not fresh:
            return
        self._pending.extend(fresh)
        self._timer.start()

    def forget(self, nick: str):
        """그 사람 얼굴을 다시 물어보게 한다(프로필을 바꿨다는 걸 알았을 때)."""
        self._asked.discard(nick)

    def _ask_now(self):
        batch, self._pending = self._pending[:MAX_LOOKUP], self._pending[MAX_LOOKUP:]
        if not batch:
            return
        self._asked.update(batch)
        by_id = {self._who(nick): nick for nick in batch}
        request = QNetworkRequest(QUrl(f"{relay.PROFILES_URL}/lookup"))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        body = QByteArray(json.dumps({"who": list(by_id)}).encode("utf-8"))
        reply = self._manager.post(request, body)
        self._guard(reply)

        def done():
            found = None
            if reply.error() == reply.NetworkError.NoError:
                try:
                    answer = json.loads(bytes(reply.readAll()).decode("utf-8"))
                except (ValueError, RecursionError):
                    answer = None
                found = answer.get("profiles") if isinstance(answer, dict) else None
            if not isinstance(found, dict):
                # 못 받았다 - "물어봤다"고 기억하면 이 창에서는 영영 다시 안 묻는다(C-C09).
                # 바로 다시 묻지는 않고, 다음에 그 사람이 필요할 때(want) 다시 묻는다
                self._asked.difference_update(batch)
            else:
                for who, profile in found.items():
                    nick = by_id.get(who)
                    if not nick or not isinstance(profile, dict):
                        continue
                    avatar = profile.get("avatar")
                    if isinstance(avatar, str) and avatar:
                        self.profile_known.emit(nick, avatar, str(profile.get("nick") or ""))
                    # 무슨 프로그램을 쓰는지도 같은 조회로 같이 온다 - 이것 때문에
                    # IRC 로 아무에게도 물어볼 필요가 없어졌다
                    client = profile.get("client")
                    if isinstance(client, dict) and client.get("app"):
                        self.client_known.emit(nick, client)
            reply.deleteLater()
            if self._pending:
                self._timer.start()

        reply.finished.connect(done)

    # ------------------------------------------------------------ 도구
    def _who(self, nick: str) -> str:
        return relay.who_id(self._protocol, self._host, self._port, nick)

    def _guard(self, reply):
        # 시계는 그 요청에 붙인다 - 이 객체에 붙이면 요청마다 멈춘 시계가 쌓인다(C-C09)
        timer = QTimer(reply)
        timer.setSingleShot(True)
        timer.timeout.connect(reply.abort)
        timer.start(REQUEST_TIMEOUT_MS)
        reply.finished.connect(timer.stop)

"""놓친 대화 따라잡기 - 받아본 줄을 중계 서버에 올리고, 다시 켤 때 빈 자리를 받아온다.

## 무엇을 푸는가
지금까지 대화는 **자기 컴퓨터에만** 쌓였다(history.json). 그래서 앱을 꺼둔 동안 오간
이야기는 다시 켜도 볼 수 없다 - 그 시간만 통째로 비어 있다.

여기서 하는 일은 둘뿐이다:
  올리기   내가 받아본 줄을 모아서 이따금 한 번에 올린다
  받아오기 채널에 들어갈 때, 내가 마지막으로 본 시각 뒤엣것만 받아온다

## 모아서 올리는 이유
말 한마디마다 요청을 하나씩 보내면 수다 떨 때 서버로 나가는 요청이 그대로 대화 속도가
된다. 몇 초 모았다가 한 번에 보낸다. 앱을 닫을 때는 모아둔 것을 마지막으로 한 번 밀어낸다
(안 그러면 방금 나눈 대화가 통째로 안 올라간다).

## 내가 보낸 말도 올린다
내 말이 빠지면 남이 받아갈 기록에 구멍이 생긴다("쟤 혼자 떠들었네"처럼 보인다).

## 같은 말을 연달아 두 번 한 경우
서버는 짧은 시간 안의 같은 말을 한 줄로 본다(사람마다 받은 시각이 다르기 때문). 그래서
"ㅋㅋ"를 두 번 치면 한 줄로 뭉칠 수 있다 - 창 안에서 몇 번째로 본 같은 말인지를 `seq`로
붙여 보낸다. 두 번 본 사람은 0,1을 붙이고 한 번 본 사람은 0을 붙이므로 서로 어긋나지 않는다.

## 열쇠 채널과 위조 가려내기 (R-02, 12-15)
- 열쇠가 있는 채널은 열쇠까지 섞은 자리(`relay.room_id(..., key)`)에 올리고 받는다. 열쇠를
  모르는 사람은 그 자리를 계산할 수 없다.
- 내가 한 말에는 `who`(내 프로필 자리)를 붙이고, 올릴 때 프로필 표(token)를 머리에 실어
  "말한 본인이 올렸다"를 서버가 확인하게 한다.
- 받을 때 서버가 `seen`(올린 주소 수)·`own`(본인이 올렸나)을 주면 `is_vouched` 로 가린다.
  옛 서버는 이 칸이 없다 - 그러면 예전처럼 다 믿는다.

## 못 올려도 아무 일도 안 일어나야 한다
중계 서버는 있으면 좋은 것이지 없으면 안 되는 것이 아니다. 실패는 조용히 넘어가고
채팅은 그대로 돌아간다.
"""
import json
import time
from collections.abc import Callable

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest

import relay

# 모아서 보내는 간격과, 기다리지 않고 바로 보내는 줄 수
FLUSH_MS = 6_000
FLUSH_LINES = 40

# 서버가 한 번에 받아주는 줄 수(features/logs.py의 post_lines와 맞춘 값)
MAX_LINES_PER_POST = 200

# 올리려고 들고 있을 수 있는 최대 줄 수. 서버가 오래 닫혀 있어도 메모리가 늘지 않게
QUEUE_LIMIT = 1000

REQUEST_TIMEOUT_MS = 15_000

# 서버가 같은 줄로 보는 시간 창(features/logs.py의 same_line_seconds와 맞춘 값).
# 이 안에 든 같은 말에만 seq를 매긴다
SAME_LINE_SECONDS = 5.0

# 받아온 줄 시각의 상한(3000-01-01). 윈도의 시각 변환은 3001년을 넘으면 오류가 나서, 서버가
# 이상한 시각을 주면 그 줄을 그리다 받아오기 전체가 멈췄다(H-A23, 12-16)
MAX_TS = 32_503_680_000


class ChatLogSync(QObject):
    """채널별로 올리고 받아온다. 화면은 신호로만 안다."""

    missed = Signal(str, list)     # 채널, 놓쳤던 줄들(시간 순)

    def __init__(self, protocol: str, host: str, port: int, parent=None,
                 key_for: Callable[[str], str] | None = None,
                 token_for: Callable[[str], str] | None = None,
                 me: Callable[[], str] | None = None):
        super().__init__(parent)
        self._protocol = protocol
        self._host = host
        self._port = port
        # 채널 → 열쇠(없으면 ""), 내 프로필 자리 → 표(없으면 ""). 둘 다 없어도 예전처럼 돈다
        self._key_for = key_for or (lambda channel: "")
        self._token_for = token_for or (lambda who: "")
        self._me = me or (lambda: "")      # 로그인한 내 이름(본인 표를 고르는 데)
        self._manager = QNetworkAccessManager(self)
        self._queued: dict[str, list[dict]] = {}   # 올릴 자리(room) → 줄들
        self._recent: dict[str, list[dict]] = {}   # seq를 매기려고 최근 줄만 기억
        # 채널마다 마지막으로 보낸 받아오기 요청 - 늦게 온 옛 답은 버린다(B34)
        self._fetching: dict[str, object] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(FLUSH_MS)
        self._timer.timeout.connect(self.flush)

    # ------------------------------------------------------------ 올리기
    def who(self, nick: str) -> str:
        return relay.who_id(self._protocol, self._host, self._port, nick)

    def record(self, channel: str, sender: str, text: str, ts: float | None = None,
               mine: bool = False):
        """받아본 줄 하나를 올릴 목록에 넣는다."""
        if not channel or not sender or not text:
            return
        when = time.time() if ts is None else float(ts)
        line = {"ts": when, "sender": sender, "text": text,
                "seq": self._seq_for(channel, sender, text, when)}
        if mine:
            line["who"] = self.who(sender)     # "이건 내 말" - 서버가 표로 확인한다
        # 올릴 자리(열쇠를 섞은 room)는 **넣을 때** 정한다(H-A05, 12-16). 올릴 때 다시 계산하면
        # 모아 두는 6초 사이 열쇠가 바뀐 경우 앞 대화가 다른 자리로 올라간다
        queue = self._queued.setdefault(self._room(channel), [])
        queue.append(line)
        if len(queue) > QUEUE_LIMIT:
            # 넘치면 **오래된 것부터** 버린다. 최근 것이 따라잡는 데 더 쓸모 있다
            del queue[:len(queue) - QUEUE_LIMIT]
        if len(queue) >= FLUSH_LINES:
            self.flush()
        elif not self._timer.isActive():
            self._timer.start()

    def _seq_for(self, channel: str, sender: str, text: str, when: float) -> int:
        """창 안에서 몇 번째로 본 같은 말인가.

        서버가 짧은 시간 안의 같은 말을 한 줄로 보기 때문에 필요하다(사람마다 받은 시각이
        다르므로 시각으로는 못 가른다). 이 번호는 **받은 순서만** 타므로, 같은 대화를 본
        사람들은 서로 같은 번호를 매긴다.
        """
        recent = self._recent.setdefault(channel, [])
        cutoff = when - SAME_LINE_SECONDS
        recent[:] = [line for line in recent if line["ts"] >= cutoff]
        seq = sum(1 for line in recent
                  if line["sender"] == sender and line["text"] == text)
        recent.append({"ts": when, "sender": sender, "text": text})
        return min(seq, 99)

    def flush(self):
        """모아둔 것을 자리마다 한 번씩 보낸다."""
        self._timer.stop()
        for room, queue in list(self._queued.items()):
            if not queue:
                continue
            batch, self._queued[room] = queue[:MAX_LINES_PER_POST], queue[MAX_LINES_PER_POST:]
            self._post(room, batch)
            if self._queued[room]:
                self._timer.start()   # 남은 것은 다음 차례에

    def _post(self, room: str, lines: list[dict]):
        url = f"{relay.LOGS_URL}/{room}"
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        nick = self._me()
        if nick:
            me = self.who(nick)
            token = self._token_for(me)
            if token:
                # 본인 확인용. 같은 중계 서버의 /profiles 에 이미 보내는 표다
                request.setRawHeader(b"X-Chup-Who", me.encode("ascii"))
                request.setRawHeader(b"X-Chup-Token", token.encode("utf-8"))
        body = QByteArray(json.dumps({"lines": lines}, ensure_ascii=False).encode("utf-8"))
        reply = self._manager.post(request, body)
        self._guard(reply)
        # 올리기는 **결과를 안 본다.** 실패해도 사람이 할 수 있는 일이 없고, 안내를
        # 띄우면 서버가 잠깐 닫힐 때마다 채팅창이 경고로 덮인다
        reply.finished.connect(reply.deleteLater)

    # ---------------------------------------------------------- 받아오기
    def fetch(self, channel: str, since: float):
        """마지막으로 본 시각 뒤엣것을 받아온다. 끝나면 missed(채널, 줄들)."""
        # 시각을 셋째 자리로 반올림하면 경계의 줄이 한 번 더 오거나(내림) 빠졌다(올림).
        # 받은 그대로 보낸다(B34)
        url = f"{relay.LOGS_URL}/{self._room(channel)}?since={float(since)!r}"
        marker = self._fetching[channel] = object()
        reply = self._manager.get(QNetworkRequest(QUrl(url)))
        self._guard(reply)

        def done():
            lines = []
            if reply.error() == reply.NetworkError.NoError:
                try:
                    answer = json.loads(bytes(reply.readAll()).decode("utf-8"))
                    rows = answer.get("lines") if isinstance(answer, dict) else None
                    # 모양이 맞고 since 뒤엣것만(옛 서버가 경계 줄을 다시 줘도 두 번 안 보이게).
                    # 시각 상한은 두지 않는다 - 친구 PC 시계가 빠르면 그 말이 통째로 빠진다
                    lines = [line for line in rows
                             if isinstance(line, dict) and isinstance(line.get("text"), str)
                             and line["text"] and isinstance(line.get("sender", ""), str)
                             and isinstance(line.get("ts"), (int, float))
                             and not isinstance(line.get("ts"), bool)
                             and since < line["ts"] < MAX_TS] if isinstance(rows, list) else []
                except (ValueError, UnicodeDecodeError, RecursionError):
                    lines = []
            reply.deleteLater()
            if self._fetching.get(channel) is not marker:
                return          # 같은 채널에 더 새 요청이 나갔다 - 늦게 온 옛 답은 버린다
            self._fetching.pop(channel, None)
            if lines:
                lines.sort(key=lambda line: line.get("ts", 0))
                self.missed.emit(channel, lines)

        reply.finished.connect(done)

    # ------------------------------------------------------------ 도구
    def _room(self, channel: str) -> str:
        return relay.room_id(self._protocol, self._host, self._port, channel,
                             self._key_for(channel))

    def is_vouched(self, line: dict) -> bool:
        """이 밀린 줄을 그대로 믿어도 되나(R-02).

        새 서버는 `seen`(서로 다른 주소 몇 곳이 올렸나)과 `own`(말한 본인이 표로 확인하고
        올렸나)을 준다. 두 곳 이상이 봤거나 본인이 올린 줄만 믿는다. 옛 서버는 이 칸이
        없으므로 예전처럼 믿는다(새 앱이 옛 서버에서도 똑같이 돌게).
        """
        if "seen" not in line:
            return True
        # 모양이 다른 값(글자 "5", 소수, true, Infinity)은 믿지 않는다 - int() 로 바꿔 보면
        # "5"가 5가 되고 Infinity 는 예외가 났다(H-A09, 12-16). 우리 서버는 정수·참거짓만 준다
        seen = line["seen"]
        if type(seen) is int and seen >= 2:
            return True
        sender = str(line.get("sender", ""))
        return line.get("own") is True and line.get("who") == self.who(sender)

    def _guard(self, reply):
        """매달려 있지 않게 시간 제한을 건다."""
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(reply.abort)
        timer.start(REQUEST_TIMEOUT_MS)
        reply.finished.connect(timer.stop)

    def stop(self):
        """앱을 닫을 때 - 모아둔 것을 마지막으로 밀어낸다."""
        self._fetching.clear()      # 닫는 중에 온 받아오기 답은 버린다
        self.flush()

"""메시지 입력줄 - 이모티콘 버튼 + 입력창 + 전송 버튼, 그리고 자동완성.

`@닉네임`과 `/명령` 자동완성이 여기 함께 있는 이유: 둘 다 "입력창에 지금 치고 있는 토큰"을
보고 판단하는 일이라, 입력창과 떨어뜨려 두면 서로의 상태(커서 위치, 팝업이 떠 있는지)를
계속 주고받아야 한다.

이 컴포넌트는 후보를 **직접 만들지 않는다.** 참여자 목록도 명령 목록도 모르기 때문에,
후보를 돌려주는 함수를 바깥에서 받아 쓴다(candidate_source). 그래서 채널이 바뀌든
참여자가 들락거리든 이 파일은 손댈 일이 없다.

이모티콘은 **보이는 것과 보내는 것이 다르다.** 입력창에는 `[:이름:]`처럼 사람이 읽을 수
있는 토큰을 넣고, 보낼 때 그 토큰을 실제 주소로 바꾼다. 주소를 그대로 보여주면 한 줄이
주소로 가득 차서 무엇을 쓰고 있는지 안 보인다.

바깥으로 나가는 신호:
  submitted(글자)   Enter 또는 전송 버튼 (이때는 이미 주소로 바뀐 글자)
  emoji_requested() 이모티콘 버튼 눌림
  clicked()         입력창을 눌렀다(이모티콘 창을 닫는 데 씀)
"""
from PySide6.QtCore import QSize, QStringListModel, Qt, Signal
from PySide6.QtWidgets import QCompleter, QHBoxLayout, QLineEdit, QPushButton, QWidget

from PySide6.QtCore import QEvent

from chat_core.commands import COMMAND_PREFIX, format_emoji
from gui.helpers import _clip_icon, _photo_icon, _smiley_icon

# 입력창과 같은 높이의 정사각형 버튼. 글자 버튼("이모티콘")은 폭을 많이 먹고 높이도 안 맞았음
EMOJI_BTN_PX = 34
EMOJI_BTN_ICON_PX = 20

MENTION_PREFIX = "@"


class MessageInput(QWidget):
    """한 줄 입력 + 이모티콘 버튼 + 전송 버튼."""

    submitted = Signal(str)
    emoji_requested = Signal()
    photo_requested = Signal()   # 사진 올리기 버튼
    file_requested = Signal()    # 파일 올리기 버튼
    clicked = Signal()

    def __init__(self, candidate_source, parent=None):
        """candidate_source(트리거문자) -> 후보 목록. 트리거는 '@' 또는 '/'."""
        super().__init__(parent)
        self._candidate_source = candidate_source
        self._completion_start = -1
        # 입력창에 보이는 이모티콘 토큰 -> 실제 주소. 보낼 때 되돌린다
        self._emoji_tokens: dict[str, str] = {}

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)

        self.emoji_btn = QPushButton()
        self.emoji_btn.setObjectName("emojiBtn")
        self.emoji_btn.setIcon(_smiley_icon(EMOJI_BTN_ICON_PX))
        self.emoji_btn.setIconSize(QSize(EMOJI_BTN_ICON_PX, EMOJI_BTN_ICON_PX))
        self.emoji_btn.setFixedSize(EMOJI_BTN_PX, EMOJI_BTN_PX)
        self.emoji_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.emoji_btn.setToolTip("이모티콘")
        self.emoji_btn.clicked.connect(self.emoji_requested.emit)
        row.addWidget(self.emoji_btn)

        # 사진과 파일을 따로 둔다 - 고르는 창에서 걸러주는 게 다르고(사진은 그림만 보임),
        # 무엇이 올라갈지 누르기 전에 알 수 있다
        self.photo_btn = QPushButton()
        self.photo_btn.setObjectName("attachBtn")
        self.photo_btn.setIcon(_photo_icon(EMOJI_BTN_ICON_PX))
        self.photo_btn.setIconSize(QSize(EMOJI_BTN_ICON_PX, EMOJI_BTN_ICON_PX))
        self.photo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.photo_btn.setToolTip("사진 올리기")
        self.photo_btn.clicked.connect(self.photo_requested.emit)
        row.addWidget(self.photo_btn)

        self.file_btn = QPushButton()
        self.file_btn.setObjectName("attachBtn")
        self.file_btn.setIcon(_clip_icon(EMOJI_BTN_ICON_PX))
        self.file_btn.setIconSize(QSize(EMOJI_BTN_ICON_PX, EMOJI_BTN_ICON_PX))
        self.file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.file_btn.setToolTip("파일 올리기")
        self.file_btn.clicked.connect(self.file_requested.emit)
        row.addWidget(self.file_btn)

        self.line = QLineEdit()
        self.line.setPlaceholderText("메시지 입력 후 Enter (@닉네임으로 호출 가능)")
        self.line.returnPressed.connect(self.submit)
        self.line.installEventFilter(self)   # 입력창을 누르면 알리기 위해
        row.addWidget(self.line)

        # 높이를 못박으면 글꼴에 따라 글자 아래가 잘린다(실측: 필요한 높이와 딱 같아서
        # 여유가 0이었음). 최소 높이만 주고 필요하면 더 커지게 두고, 버튼이 그 높이를 따라간다
        input_height = max(EMOJI_BTN_PX, self.line.sizeHint().height() + 4)
        self.line.setMinimumHeight(input_height)
        self.emoji_btn.setFixedSize(input_height, input_height)
        for button in (self.photo_btn, self.file_btn):
            button.setFixedSize(input_height, input_height)

        self.send_btn = QPushButton("전송")
        self.send_btn.clicked.connect(self.submit)
        row.addWidget(self.send_btn)

        # QCompleter는 원래 "위젯 전체 텍스트"를 접두사로 보기 때문에 문장 중간의 @토큰에는
        # 그대로 쓸 수 없다. 지금 입력 중인 토큰만 setCompletionPrefix()로 직접 넘기고
        # complete()로 팝업을 띄우는 방식으로 쓴다.
        # 한글도 일반 접두사 매칭은 그대로 동작함("몽"->"몽키"). 못 하는 건 초성 검색뿐.
        self._model = QStringListModel([], self)
        self._completer = QCompleter(self._model, self)
        self._completer.setWidget(self.line)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        self._completer.activated.connect(self._insert_completion)
        self.line.textEdited.connect(self._update_completer)

    # ---------------- 입력 ----------------

    def text(self) -> str:
        return self.line.text()

    def set_text(self, text: str):
        self.line.setText(text)
        self.line.setCursorPosition(len(text))

    def swap_draft(self, draft):
        previous = (self.text(), self._emoji_tokens.copy(), self.line.cursorPosition())
        self._hide_popup()
        self.clear()
        if draft is not None:
            text, tokens, cursor = draft
            self._emoji_tokens.update(tokens)
            self.line.setText(text)
            self.line.setCursorPosition(cursor)
        return previous

    def clear(self):
        self.line.clear()
        self._emoji_tokens.clear()

    def eventFilter(self, obj, event):
        if obj is self.line and event.type() == QEvent.Type.MouseButtonPress:
            self.clicked.emit()
        return super().eventFilter(obj, event)

    def set_enabled(self, enabled: bool):
        self.line.setEnabled(enabled)

    def set_attach_enabled(self, enabled: bool, why: str = ""):
        """사진·파일 버튼을 켜고 끈다. 꺼져 있을 때 **왜인지**를 말풍선으로 보여준다.

        입력줄은 "왜 막혔는지" 판단하지 않는다 - 화면이 알려준 그대로 보여주기만 한다.
        """
        for button, tip in ((self.photo_btn, "사진 올리기"), (self.file_btn, "파일 올리기")):
            button.setEnabled(enabled)
            button.setToolTip(tip if enabled else (why or tip))

    def focus(self):
        self.line.setFocus()

    def insert_emoji(self, url: str, name: str = ""):
        """고른 이모티콘을 이름 토큰으로 넣음. 실제 주소는 보낼 때 되돌린다."""
        if not url:
            return
        token = self._token_for(url, name)
        text = self.line.text()
        if text and not text.endswith(" "):
            text += " "
        self.set_text(text + token + " ")

    def _token_for(self, url: str, name: str) -> str:
        """그 이모티콘을 가리키는 표시 토큰. 이름이 겹치면 번호를 붙여 구분한다."""
        for token, saved in self._emoji_tokens.items():
            if saved == url:
                return token
        label = (name or "").strip() or "이모티콘"
        token = f"[:{label}:]"
        suffix = 2
        while token in self._emoji_tokens:
            token = f"[:{label}{suffix}:]"
            suffix += 1
        self._emoji_tokens[token] = url
        return token

    def _expand_emojis(self, text: str) -> str:
        """보이는 이름 토큰을 실제 주소로 되돌린다(보내기 직전)."""
        for token, url in self._emoji_tokens.items():
            if token in text:
                text = text.replace(token, format_emoji(url))
        return text

    def submit(self):
        """Enter/전송. 자동완성 팝업이 떠 있으면 그 Enter는 '후보 선택'이지 '전송'이 아니다.

        이 가드가 없으면 Enter 한 번에 후보 선택과 전송이 같이 일어나서 완성 전 상태의
        글자("@Mo")가 그대로 나간다(실제 키 이벤트 테스트로 발견한 버그).
        """
        if self._completer.popup().isVisible():
            return
        text = self.line.text().strip()
        if not text:
            return
        self.submitted.emit(self._expand_emojis(text))

    # ---------------- 자동완성 ----------------

    def completion_token(self) -> tuple[int, str] | None:
        """커서 바로 앞에서 입력 중인 토큰이 자동완성 대상이면 (시작위치, 토큰).

        - '@'는 문장 어디서든(앞이 공백이거나 맨 앞일 때만 - 이메일 주소 오인 방지)
        - '/'는 맨 앞에서만(명령은 줄 맨 앞에만 올 수 있음)
        - 토큰 안에 공백이 들어가면 더 이상 완성 대상이 아님
        """
        text = self.line.text()
        head = text[:self.line.cursorPosition()]
        for trigger in (MENTION_PREFIX, COMMAND_PREFIX):
            start = head.rfind(trigger)
            if start < 0:
                continue
            token = head[start:]
            if " " in token:
                continue
            if trigger == COMMAND_PREFIX and start != 0:
                continue
            if trigger == MENTION_PREFIX and start > 0 and not head[start - 1].isspace():
                continue
            return start, token
        return None

    def _update_completer(self, _text: str = ""):
        found = self.completion_token()
        if found is None:
            self._hide_popup()
            return
        start, token = found
        candidates = self._candidate_source(token[0])
        if not candidates:
            self._hide_popup()
            return
        self._completion_start = start
        # 후보 목록을 매번 새로 세팅해야 참여자가 들어오고 나간 게 바로 반영됨
        self._model.setStringList(candidates)
        self._completer.setCompletionPrefix(token)
        if self._completer.completionCount() == 0:
            self._hide_popup()
            return
        popup = self._completer.popup()
        popup.setCurrentIndex(self._completer.completionModel().index(0, 0))
        self._completer.complete()

    def _hide_popup(self):
        self._completion_start = -1
        self._completer.popup().hide()

    def _insert_completion(self, chosen: str):
        """팝업에서 고른 항목으로 입력 중이던 토큰을 교체하고 뒤에 공백 하나를 붙임"""
        if self._completion_start < 0:
            return
        text = self.line.text()
        cursor = self.line.cursorPosition()
        new_text = text[:self._completion_start] + chosen + " " + text[cursor:]
        self.line.setText(new_text)
        self.line.setCursorPosition(self._completion_start + len(chosen) + 1)
        self._completion_start = -1

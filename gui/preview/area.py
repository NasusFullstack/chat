"""한 메시지에 딸린 링크들의 미리보기 자리.

이미지 직링크면 바로 그림을, 그 외 링크면 <head>의 og 태그를 읽어 카드를 만든다.
어느 단계에서 실패하든 조용히 포기하고 평소의 하이퍼링크만 남긴다 - 미리보기는 덤이라
실패했다고 오류 문구를 채팅에 남기면 오히려 지저분해진다.

**바깥 주소는 저절로 받지 않는다**(A-015 3번). 받으면 그 주소 주인에게 방 사람 전부의 IP 가
찍힌다. 우리 중계 서버 파일만 바로 받고, 바깥 주소는 「미리보기 불러오기」를 눌렀을 때 받는다.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QPushButton, QSizePolicy, QVBoxLayout, QWidget

import link_meta
from gui.components import relayout
from gui.preview.fetcher import UNKNOWN_LIMIT_BYTES
from gui.preview import youtube
import relay
from gui.preview import file_card
from gui.preview.image_preview import ImagePreview, is_image_url
from gui.preview.link_card import CARD_MAX_WIDTH, LinkCard


# 바깥 주소 미리보기를 누를 때만 받는 단추(A-015 3번). 시험이 이름으로 찾아 누른다
EXTERNAL_BUTTON_NAME = "externalLoadButton"
EXTERNAL_PREVIEW_TEXT = "미리보기 불러오기"
EXTERNAL_PREVIEW_TIP = ("바깥 사이트에서 미리보기를 받아 옵니다.\n"
                        "받으면 그 사이트에 내 IP 주소가 남습니다.")
# 메시지마다 붙으므로 눈에 덜 띄게(테두리만). 글자색은 테마를 따른다
EXTERNAL_BUTTON_STYLE = (
    f"QPushButton#{EXTERNAL_BUTTON_NAME} {{ background: transparent; "
    "border: 1px solid rgba(128, 128, 128, 0.45); border-radius: 6px; "
    "padding: 2px 10px; font-size: 9pt; }"
    f"QPushButton#{EXTERNAL_BUTTON_NAME}:hover {{ border-color: rgba(128, 128, 128, 0.9); }}")


class _PreviewLayout(QVBoxLayout):
    """미리보기들을 담는 세로 레이아웃 - 폭을 물으면 실제 필요한 높이를 답한다.

    **여기가 없으면 그림이 늦게 도착한 메시지 자리가 통째로 빈칸이 된다.**

    Qt는 부모 레이아웃이 자식 위젯의 높이를 물을 때, 그 위젯에 자체 레이아웃이 있으면
    위젯의 heightForWidth()가 아니라 **안쪽 레이아웃**에 묻는다(QWidgetItem 규칙).
    그런데 보통의 QVBoxLayout은 담긴 것들(고정 크기 그림 라벨)이 heightForWidth를
    갖고 있지 않으면 -1을 돌려주고, 부모는 그걸 0으로 받아들여 높이를 0으로 잡는다.

    실측(2026-08-06): 그림은 320x320으로 멀쩡히 들어와 있는데 메시지 줄 높이는 34.
    안쪽 레이아웃이 답한 값이 0이었기 때문이다. 그림이 레이아웃 계산보다 먼저 도착하면
    sizeHint 경로를 타서 정상으로 보였고, 늦게 도착하면 이 경로를 타서 빈칸이 됐다 -
    "어떤 이미지는 되고 어떤 이미지는 안 되는" 증상의 정체.
    """

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt 규약
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        height = super().heightForWidth(width)
        if height > 0:
            return height
        # 담긴 것들이 폭과 무관한 고정 크기(그림)라면 그것들의 높이 합이 곧 답이다
        return self.sizeHint().height()


class LinkPreviewArea(QWidget):
    """메시지 하나에 딸린 미리보기들을 담는 칸. 받아오는 일까지 전부 여기서 한다.

    - 우리 서버에 올린 파일: 이름·크기·언제까지 받을 수 있는지를 물어 **카드**로 보여줌
      (주소만 보면 무슨 파일인지도, 아직 살아 있는지도 알 수 없다)
    - 이미지 직링크: 주소가 곧 그림이므로 바로 받아서 보여줌
    - 그 외 링크: HTML을 받아 og 태그를 읽고 카드를 만든 뒤, 거기 적힌 이미지 주소로
      그림을 한 번 더 받아 붙임

    끝까지 아무 것도 못 받으면 계속 높이 0이라 평소 메시지와 똑같이 보인다.
    fetcher를 안 주면 아무 요청도 하지 않는다(테스트/오프라인에서 안전).
    """

    def __init__(self, urls, fetcher: "ImageFetcher | None" = None, parent=None,
                 on_preview_shown=None, on_url_shown=None):
        super().__init__(parent)
        self.setObjectName("linkPreviewArea")
        self.setStyleSheet("QWidget#linkPreviewArea { background: transparent; }")
        self._fetcher = fetcher
        # 미리보기가 실제로 하나라도 그려졌을 때 알려주는 콜백(메시지가 주소 문자열을
        # 지울지 판단하는 데 씀). 끝내 아무것도 못 받으면 호출되지 않으므로 주소가 남음
        self._on_preview_shown = on_preview_shown
        # 파일 카드가 떴을 때 "이 주소는 이제 카드가 대신한다"고 알린다. 카드에 이름도
        # 크기도 남은 기간도 다 적혀 있는데 그 위에 부호화된 주소가 또 있으면 지저분하다
        self._on_url_shown = on_url_shown
        self._filled = set()
        # 채팅창에서 쓸 수 있는 폭. 나중에 도착하는 미리보기에도 그대로 적용해야
        # 좁은 창에서 이미지가 삐져나가지 않음
        self._max_width = 0
        self._layout = _PreviewLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        # 세로를 Fixed로 두면 안 된다 - 안에 들어가는 카드는 폭에 따라 높이가 달라지는데
        # Fixed면 폭을 반영 못 한 높이(한 줄 기준)로 굳어 카드가 눌린다
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

        self._load_button = None
        if fetcher is None:
            return
        own = [url for url in urls if relay.auto_load_allowed(url)]
        # 사설망 주소 등 어차피 받지 않을 것은 단추도 안 띄운다(눌러도 아무 일이 없으면 고장 같다)
        outside = [url for url in urls if not relay.auto_load_allowed(url)
                   and link_meta.is_safe_public_url(url)]
        self._start(own)
        if outside:
            # 바깥 주소는 누를 때만(A-015 3번). 단추 하나로 그 메시지의 바깥 링크를 다 받는다
            button = QPushButton(EXTERNAL_PREVIEW_TEXT, self)
            button.setObjectName(EXTERNAL_BUTTON_NAME)
            button.setToolTip(EXTERNAL_PREVIEW_TIP)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(EXTERNAL_BUTTON_STYLE)
            button.clicked.connect(lambda: self.load_outside(outside))
            self._layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
            self._load_button = button

    def load_outside(self, urls):
        """사람이 눌렀다 - 이제 바깥 주소를 받는다."""
        button, self._load_button = self._load_button, None
        if button is not None:
            self._layout.removeWidget(button)
            button.hide()
            button.deleteLater()
            relayout.size_changed(self)
        self._start(urls)

    def _start(self, urls):
        fetcher = self._fetcher
        if fetcher is None:
            return
        for url in urls:
            if relay.file_id_from(url) and not is_image_url(url):
                # 우리가 올린 파일이다. **그림인지는 확장자로 못 가른다** - 이름이
                # .dat여도 사진일 수 있다. 서버에 물어보고 그 답으로 정한다
                # (그림이면 미리보기, 아니면 무엇인지 알 수 있게 카드)
                fetcher.fetch(relay.meta_url(relay.file_id_from(url)),
                              lambda data, u=url: self._on_file_meta(u, data))
            elif youtube.is_youtube(url):
                # 유튜브는 페이지에서 못 뽑는다(og 태그가 문서 한참 뒤에 있다).
                # 공식으로 열어둔 oEmbed를 쓰면 제목/채널/그림을 작은 JSON 하나로 준다
                fetcher.fetch(youtube.oembed_url(url),
                              lambda data, u=url: self._on_youtube(u, data))
            elif is_image_url(url):
                fetcher.fetch(url, lambda data, u=url: self._on_direct_image(u, data))
            else:
                # 확장자만 보고 웹페이지로 단정하지 않는다 - 받아본 뒤 내용으로 정한다.
                # 그래서 넉넉한 한도로 받는다(그림이면 그대로 보여줄 수 있게)
                fetcher.fetch(url, lambda data, u=url: self._on_unknown(u, data),
                              limit=UNKNOWN_LIMIT_BYTES)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt 규약
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """**이 함수만 고쳐서는 소용이 없다.** 아래 _PreviewLayout 설명을 반드시 볼 것.

        위젯에 자체 레이아웃이 있으면 부모 레이아웃은 위젯의 이 함수가 아니라 그 안쪽
        레이아웃에 높이를 묻는다. 그래서 진짜 답은 _PreviewLayout이 해야 한다.
        """
        return self._layout.heightForWidth(width)

    def set_max_width(self, width: int):
        """채팅창 폭이 바뀌었을 때 - 이미 그려진 미리보기와 앞으로 올 것 모두에 적용."""
        if width <= 0 or width == self._max_width:
            return
        self._max_width = width
        for child in self.findChildren(ImagePreview):
            child.set_max_width(width)
        for card in self.findChildren(LinkCard):
            card.setMaximumWidth(min(CARD_MAX_WIDTH, width))
            card.adjust_height()
        for card in self.findChildren(file_card.FileCard):
            card.setMaximumWidth(min(file_card.CARD_MAX_WIDTH, width))

    def _on_file_meta(self, url: str, data):
        """우리 서버 파일의 정보가 왔다 - 카드로 그린다.

        못 받았거나 이미 사라진 파일이면 아무것도 안 그린다. 그러면 주소 글자가 그대로
        남는데, 그게 '없는 파일 카드'를 그리는 것보다 낫다.
        """
        if url in self._filled or not data:
            return
        info = file_card.parse_meta(data)
        if info is None:
            return
        if info.get("image"):
            # 이름이 무엇이든 내용이 그림이면 그림으로 보여준다
            if self._fetcher is not None:
                self._fetcher.fetch(url, lambda got, u=url: self._on_direct_image(u, got))
            return
        card = file_card.FileCard(url, info, self)
        card.setMaximumWidth(min(file_card.CARD_MAX_WIDTH, self._max_width or
                                 file_card.CARD_MAX_WIDTH))
        self._layout.addWidget(card)
        self._filled.add(url)
        if self._on_url_shown is not None:
            self._on_url_shown(url)
        self._notify_shown()

    def _on_direct_image(self, url: str, data):
        if url in self._filled or not data:
            return
        preview = ImagePreview(url, self)
        preview.set_max_width(self._max_width)
        if not preview.set_image_data(data):
            preview.deleteLater()
            return
        self._filled.add(url)
        self._layout.addWidget(preview, 0, Qt.AlignmentFlag.AlignTop)
        self._notify_shown()

    def _notify_shown(self):
        # 미리보기는 네트워크로 나중에 도착하므로, 그때 이 칸의 크기가 바뀐다는 걸
        # 위쪽 레이아웃에 알려야 한다. 안 알리면 메시지 높이가 도착 전 값으로 굳어
        # 그림이 잘리거나 아래에 빈 공간이 남는다(relayout.py에 실측표가 있다).
        relayout.size_changed(self)
        # 주소 글자를 지우는 것도 높이를 바꾸므로 지운 **뒤에** 한 번 더 알린다.
        # 예전엔 지우기 전에만 알려서, 주소가 여러 줄이던 메시지가 그만큼 부풀어 있었다
        if self._on_preview_shown is not None:
            self._on_preview_shown()
            relayout.size_changed(self)

    def _on_youtube(self, url: str, data):
        """유튜브 oEmbed 응답으로 카드를 만든다(그림은 영상 대표 이미지)."""
        if url in self._filled or not data:
            return
        info = youtube.parse_oembed(bytes(data), url)
        if not info.get("title"):
            return
        self._add_card(url, info)

    def _on_unknown(self, url: str, data):
        """주소만 봐서는 뭔지 모를 때 - 받아온 내용을 보고 정한다.

        그림이면 그림으로 보여주고, 아니면 웹페이지로 보고 미리보기 카드를 만든다.
        주소가 `.png`로 끝나야만 그림으로 치던 예전 방식은, 요즘 흔한 썸네일/서명 주소를
        전부 놓쳤다(실제로 다음 썸네일 주소가 통째로 안 떴다).
        """
        if link_meta.looks_like_image(data or b""):
            self._on_direct_image(url, data)
            return
        self._on_html(url, data)

    def _on_html(self, url: str, data):
        """받아온 HTML에서 메타태그를 뽑아 카드를 만듦. 제목이 없으면 아무 것도 안 함."""
        if url in self._filled or not data:
            return
        info = link_meta.parse_meta(
            link_meta.decode_html(link_meta.head_only(data)), base_url=url)
        if not info.get("title"):
            return  # 보여줄 게 없으면 하이퍼링크만 남김
        self._add_card(url, info)

    def _add_card(self, url: str, info: dict):
        """제목/설명/그림으로 미리보기 카드를 붙인다(HTML에서 뽑았든 유튜브든 같다)."""
        self._filled.add(url)
        card = LinkCard(url, info["title"], info.get("description", ""), self)
        if self._max_width > 0:
            card.setMaximumWidth(min(CARD_MAX_WIDTH, self._max_width))
        card.adjust_height()
        self._layout.addWidget(card, 0, Qt.AlignmentFlag.AlignTop)
        self._notify_shown()
        # 화면에 붙은 뒤 실제 글꼴로 한 번 더 재게 함(카드당 딱 한 번).
        # showEvent에서 하면 다시 보일 때마다 예약이 쌓여 스택이 넘쳤다
        QTimer.singleShot(0, card.remeasure)
        image_url = info.get("image_url", "")
        if image_url:
            self._fetcher.fetch(image_url, lambda d: self._on_card_image(card, d))

    @staticmethod
    def _on_card_image(card: LinkCard, data):
        if not data:
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(data) and not pixmap.isNull():
            card.set_thumbnail(pixmap)

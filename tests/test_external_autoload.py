"""바깥 주소의 이모티콘·링크 미리보기는 **누를 때만** 받는다 (A-015 3번, R-04·G03·B19).

남이 채팅에 적은 바깥 주소를 앱이 저절로 받으면, 그 주소 주인 서버에 방 사람 전부의 IP 와
접속 시각이 찍힌다. 우리 중계 서버(jsserv)에 올린 파일만 바로 받고, 바깥 것은 단추를
눌렀을 때 받는지 본다. 받는 일은 가짜 fetcher 가 기록만 한다 - 아무 데도 접속하지 않는다.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, REPO)

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

app = QApplication.instance() or QApplication([])

import relay  # noqa: E402
from gui.emoji_view import EmojiRow  # noqa: E402
from gui.preview.area import EXTERNAL_BUTTON_NAME, LinkPreviewArea  # noqa: E402

checks = []


def check(name, passed, detail=""):
    checks.append((name, passed, detail))
    print(f"[{'OK' if passed else 'FAIL'}] {name}", flush=True)


class RecordingFetcher:
    """요청만 적어 둔다(답은 안 한다)."""

    def __init__(self):
        self.asked = []

    def fetch(self, url, on_done, limit=0):
        self.asked.append(url)


OWN = f"{relay.SERVER}/files/{'a1' * 12}/사진.png"
OWN_FILE = f"{relay.SERVER}/files/{'b2' * 12}/문서.pdf"
OUTSIDE = "https://example.com/news/article"
OUTSIDE_IMG = "https://example.com/e1.png"
PRIVATE = "http://192.168.0.1/router.png"

# ---------- 1) 저절로 받아도 되는 주소 ----------
check("우리 중계 서버 파일은 저절로 받는다", relay.auto_load_allowed(OWN))
check("바깥 주소는 저절로 안 받는다", not relay.auto_load_allowed(OUTSIDE))
check("이모티콘 목록 같은 다른 경로는 파일이 아니다",
      not relay.auto_load_allowed(f"{relay.SERVER}/files/emoji?group=x"))
check("파일 주소에서 다른 자리로 빠지는 모양(..)은 안 받는다",
      not relay.auto_load_allowed(f"{relay.SERVER}/files/{'a1' * 12}/../../logs"))
check("암호화 안 된 주소는 우리 서버 이름이어도 안 받는다",
      not relay.auto_load_allowed(OWN.replace("https://", "http://")))
check("우리 서버 이름을 흉내 낸 다른 서버는 안 받는다",
      not relay.auto_load_allowed(f"https://jsserv.pdlab.kr.evil.example/files/{'a1' * 12}/x.png"))

# ---------- 2) 링크 미리보기 ----------
fetcher = RecordingFetcher()
area = LinkPreviewArea([OWN, OWN_FILE, OUTSIDE, PRIVATE], fetcher=fetcher)
check(f"우리 서버 파일은 바로 받는다({len(fetcher.asked)}건)",
      OWN in fetcher.asked and relay.meta_url("b2" * 12) in fetcher.asked, fetcher.asked)
check("바깥 링크는 누르기 전에 요청하지 않는다",
      not any("example.com" in url or "192.168" in url for url in fetcher.asked), fetcher.asked)
buttons = area.findChildren(QPushButton, EXTERNAL_BUTTON_NAME)
check("「미리보기 불러오기」 단추가 하나 있다", len(buttons) == 1, len(buttons))
check("단추에 왜 누르는지(IP 가 남는다) 설명이 있다",
      bool(buttons) and "IP" in buttons[0].toolTip(), buttons[0].toolTip() if buttons else "")
before = len(fetcher.asked)
buttons[0].click()
app.processEvents()
check("누르면 바깥 링크를 받는다", OUTSIDE in fetcher.asked[before:], fetcher.asked)
check("눌러도 사설망 주소는 받지 않는다", PRIVATE not in fetcher.asked, fetcher.asked)
check("누른 뒤 단추가 사라진다",
      not [b for b in area.findChildren(QPushButton, EXTERNAL_BUTTON_NAME) if not b.isHidden()])

only_private = LinkPreviewArea([PRIVATE], fetcher=RecordingFetcher())
check("받을 수 없는 주소뿐이면 단추도 없다",
      not only_private.findChildren(QPushButton, EXTERNAL_BUTTON_NAME))
offline = LinkPreviewArea([OUTSIDE], fetcher=None)
check("받을 길이 없으면(시험·오프라인) 단추도 없다",
      not offline.findChildren(QPushButton, EXTERNAL_BUTTON_NAME))

# ---------- 3) 이모티콘 ----------
fetcher = RecordingFetcher()
row = EmojiRow([OWN, OUTSIDE_IMG, "https://example.org/e2.gif"], fetcher)
check("우리 서버 이모티콘은 바로 받는다", fetcher.asked == [OWN], fetcher.asked)
buttons = row.findChildren(QPushButton, EXTERNAL_BUTTON_NAME)
check("외부 이모티콘은 단추 하나로 모인다",
      len(buttons) == 1 and "2개" in buttons[0].text(), [b.text() for b in buttons])
check("주소 목록에는 바깥 것도 들어 있다(저장·복사용)", len(row.urls()) == 3, row.urls())
buttons[0].click()
app.processEvents()
check("누르면 바깥 이모티콘을 받는다",
      fetcher.asked[1:] == [OUTSIDE_IMG, "https://example.org/e2.gif"], fetcher.asked)
check("받은 뒤에는 그림 자리가 세 개", len(row._previews) == 3, len(row._previews))

offline_row = EmojiRow([OUTSIDE_IMG], None)
check("받을 길이 없으면 예전처럼 자리만 잡는다", len(offline_row._previews) == 1)

print("\n=== 검증 결과 (바깥 주소는 누를 때만) ===")
all_ok = True
for name, passed, *detail in checks:
    if not passed:
        print(f"[FAIL] {name}  <- {detail[0] if detail else ''}")
    all_ok = all_ok and passed
print(f"\n검사 {len(checks)}개")
print("전체 통과:", all_ok)
sys.exit(0 if all_ok else 1)

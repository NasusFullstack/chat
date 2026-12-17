"""입력줄 한 줄을 **명령으로 읽는지** 답안지로 뜬다(폰 /me 보내기, 12-17).

PC 는 `/me 춤춘다` 를 행동으로 보내고 `//글` 은 `/글` 로 보낸다. 폰이 이걸 다르게
읽으면 같은 말을 쳐도 한쪽에서는 행동이, 다른 쪽에서는 `/me 춤춘다` 라는 글자가
채널에 나간다. 그래서 까다로운 경우 위주로 모았다.

쓰는 법:
    python tests/dump_command_cases.py        # mobile/test/command_cases.json 을 뜬다
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

from chat_core import commands  # noqa: E402

OUT = os.path.join(REPO, "mobile", "test", "command_cases.json")

TEXTS = [
    "그냥 글",
    "/me 춤춘다",
    "/me   여러 칸 띄움  ",
    "/ME 큰 글자",
    "/me",
    "/me ",
    "//me 명령 아님",
    "//",
    "/",
    "/ 빗금 뒤 띄움",
    "/join #일반",
    "/Nick 새이름",
    "/me@몽키 붙여 씀",
    "/행동 한글 명령",
    "a/me 가운데 빗금",
    "/me 🙂 그림 문자",
]


def main() -> int:
    cases = {
        "prefix": commands.COMMAND_PREFIX,
        "action_empty": commands.format_action(""),
        "action": commands.format_action("손을 흔든다"),
        "me_usage": commands.ME.usage,
        "parse": [
            {"text": text,
             "command": (list(parsed) if (parsed := commands.parse_command(text)) else None),
             "literal": commands.escape_literal(text)}
            for text in TEXTS
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fp:
        json.dump(cases, fp, ensure_ascii=False, indent=1)
    print(f"답안지를 떴습니다: {OUT} ({len(cases['parse'])}개)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

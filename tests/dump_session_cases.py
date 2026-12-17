"""파이썬이 받은 줄을 보고 **무슨 일이라고 판단하는지**를 답안지로 뜬다.

`dump_irc_cases.py`가 "한 줄을 어떻게 뜯는가"를 떴다면, 여기는 그 다음 단계다 -
"그래서 무슨 일이 일어난 것인가". 참여자 목록이 바뀌었는지, 누가 말을 한 것인지,
저 줄은 화면에 보이면 안 되는 것인지.

양쪽이 같은 서버에 붙어 있으므로 **판단이 갈리면 한쪽 사람에게만 다르게 보인다.**
예를 들어 빈 366 응답을 반영해버리면 그 사람 화면에서만 참여자가 전부 사라진다
(PC에서 실제로 났던 버그다).

쓰는 법:
    python tests/dump_session_cases.py        # mobile/test/session_cases.json 을 뜬다
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import irc_protocol  # noqa: E402
from chat_core import events as domain_events  # noqa: E402
from chat_core.history_adapter import NullHistoryStore  # noqa: E402
from chat_core.session import build_session  # noqa: E402

OUT = os.path.join(REPO, "mobile", "test", "session_cases.json")

ME = "몽키"

# 한 묶음 = 접속부터 시작해서 줄들을 차례로 먹인 시나리오.
# **순서가 중요하다** - 상태가 쌓이면서 판단이 달라지기 때문이다
SCENARIOS = [
    {
        "name": "접속하고 채널에 들어가 이야기한다",
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
            f":irc.test 353 {ME} = #일반 :@{ME} 두리 앨리스",
            f":irc.test 366 {ME} #일반 :End of /NAMES list.",
            ":두리!d@h PRIVMSG #일반 :안녕",
            f":두리!d@h PRIVMSG #일반 :@{ME} 밥 먹었어?",
            ":앨리스!a@h JOIN #일반",
            ":앨리스!a@h PART #일반 :간다",
        ],
    },
    {
        "name": "빈 참여자 응답은 반영하지 않는다",
        # 353 없이 366만 오는 경우. 그대로 반영하면 참여자가 통째로 사라진다
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
            f":irc.test 353 {ME} = #일반 :@{ME} 두리",
            f":irc.test 366 {ME} #일반 :End of /NAMES list.",
            f":irc.test 366 {ME} #일반 :End of /NAMES list.",
        ],
    },
    {
        "name": "숨김 프레임은 채팅으로 새면 안 된다",
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
            ":두리!d@h PRIVMSG #일반 :\x01VERSION\x01",
            ":두리!d@h PRIVMSG #일반 :\x01FCAVATAR abc 1/3 ZZZ",
            ":두리!d@h NOTICE #일반 :\x01VERSION ChupChat\x01",
            ":두리!d@h PRIVMSG #일반 :이건 보여야 한다",
        ],
    },
    {
        "name": "나간 사람과 접속 끊은 사람",
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
            f":irc.test 353 {ME} = #일반 :{ME} 두리 앨리스",
            f":irc.test 366 {ME} #일반 :End of /NAMES list.",
            ":두리!d@h QUIT :Ping timeout",
            f":{ME}!~m@h PART #일반",
        ],
    },
    {
        "name": "남이 보낸 /me 는 행동으로 보인다(C-C05)",
        # 예전 폰은 모르는 틀이라고 버려서 PC 에서 친 /me 가 폰에 안 보였다
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
            ":두리!d@h PRIVMSG #일반 :\x01ACTION 손을 흔든다\x01",
            f":두리!d@h PRIVMSG #일반 :\x01ACTION @{ME} 쿡 찌른다\x01",
            ":두리!d@h PRIVMSG #일반 :\x01ACTION 닫는 표시 없음",
        ],
    },
    {
        "name": "내가 친 /me 는 행동으로 나가고 내 화면에도 행동으로 보인다(폰 /me 보내기)",
        # 예전 폰은 「/」를 가르지 않아 `/me 춤춘다` 가 글자 그대로 채널에 나갔다.
        # 긴 행동은 몸통을 나눈 뒤 조각마다 틀을 씌운다(틀째로 나누면 조각마다 틀이 깨진다)
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
        ],
        "say": [
            ["#일반", "/me 손을 흔든다"],
            ["#일반", "/me " + "아주 길게 늘어놓는 행동 " * 30],
            ["#일반", "//me 는 명령이 아니라 글자"],
            ["#일반", "/me"],
            # 폰이 모르는 명령(/join 등)은 PC 와 일부러 다르다 - 보내지 않고 안내만 한다.
            # 그래서 여기 넣지 않고 mobile/test/action_send_test.dart 가 따로 본다
        ],
    },
    {
        "name": "이름을 모으는 사이 들고 난 사람도 맞게 남는다(C-C17)",
        # 353 과 366 사이에 들어오고·나가고·쫓겨나고·이름 바꾸고·접속 끊은 사람
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #일반",
            f":irc.test 353 {ME} = #일반 :@{ME} 두리 앨리스 밥 고양이",
            ":새사람!s@h JOIN #일반",
            ":앨리스!a@h PART #일반",
            f":{ME}!~m@h KICK #일반 밥 :그만",
            ":두리!d@h NICK :두리2",
            ":고양이!c@h QUIT :Ping timeout",
            f":irc.test 366 {ME} #일반 :End of /NAMES list.",
        ],
    },
    {
        "name": "안 들어간 방·나간 방의 늦은 이름 목록은 반영하지 않는다(C-C27)",
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":irc.test 353 {ME} = #남의방 :철수 영희",
            f":irc.test 366 {ME} #남의방 :End of /NAMES list.",
            f":{ME}!~m@h JOIN #일반",
            f":irc.test 353 {ME} = #일반 :{ME} 두리",
            f":{ME}!~m@h PART #일반",
            f":irc.test 366 {ME} #일반 :End of /NAMES list.",
        ],
    },
    {
        "name": "이름 목록이 다른 대소문자로 와도 들어간 방에 모은다",
        "lines": [
            f":irc.test 001 {ME} :Welcome",
            f":{ME}!~m@h JOIN #Dev",
            f":irc.test 353 {ME} = #dev :{ME} 두리",
            f":irc.test 353 {ME} = #DEV :앨리스",
            f":irc.test 366 {ME} #dev :End of /NAMES list.",
        ],
    },
    {
        "name": "닉네임이 밀리면 다시 시도한다",
        "lines": [
            f":irc.test 433 * {ME} :Nickname is already in use",
            f":irc.test 001 {ME}_ :Welcome",
        ],
    },
]


def _event_to_map(event) -> dict | None:
    """Dart 쪽과 맞춰볼 수 있는 모양으로. 모바일이 아직 안 쓰는 건 None(건너뜀)."""
    if isinstance(event, domain_events.LoggedIn):
        return {"type": "LoggedIn", "user_id": event.user_id}
    if isinstance(event, domain_events.ChannelJoined):
        return {"type": "ChannelJoined", "channel": event.channel, "text": event.text}
    if isinstance(event, domain_events.ChannelLeft):
        return {"type": "ChannelLeft", "channel": event.channel}
    if isinstance(event, domain_events.MessageReceived):
        return {"type": "MessageReceived", "channel": event.channel,
                "sender": event.sender, "text": event.text, "mine": event.mine,
                "is_mention": event.is_mention, "kind": event.kind}
    if isinstance(event, domain_events.SystemNotice):
        return {"type": "SystemNotice", "channel": event.channel,
                "text": event.text, "has_time": bool(event.ts)}
    if isinstance(event, domain_events.UserlistUpdated):
        return {"type": "UserlistUpdated", "channel": event.channel,
                "users": list(event.users)}
    if isinstance(event, domain_events.NicknameRetrying):
        return {"type": "NicknameRetrying", "new_nickname": event.new_nickname}
    if isinstance(event, domain_events.ConnectionClosed):
        return {"type": "ConnectionClosed", "text": event.text}
    return None


def run(lines: list[str], says: list[list[str]] = ()) -> dict:
    """줄들을 차례로 먹이고, 그다음 내가 친 말(says)을 입력줄처럼 보낸다.
    나온 이벤트와 서버로 나간 줄을 기록한다."""
    sent: list[str] = []
    got: list[dict] = []

    session = build_session(
        "irc", "test.invalid", 6697,
        transport=sent.append,
        on_event=lambda event: got.append(event),
        history_store=NullHistoryStore(),
    )
    session.pending_irc_nick = ME
    for line in lines:
        session.handle_incoming(irc_protocol.parse_line(line))
    before_say = len(sent)
    for channel, text in says:
        session.send_message(channel, text)

    events_out = [m for m in (_event_to_map(e) for e in got) if m is not None]
    return {"events": events_out, "sent": sent, "sent_by_say": sent[before_say:]}


def main() -> int:
    cases = []
    for scenario in SCENARIOS:
        result = run(scenario["lines"], scenario.get("say", []))
        cases.append({
            "name": scenario["name"],
            "lines": scenario["lines"],
            "say": scenario.get("say", []),
            "sent_by_say": result["sent_by_say"],
            "events": result["events"],
            "sent": result["sent"],
        })
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fp:
        json.dump({"me": ME, "cases": cases}, fp, ensure_ascii=False, indent=1)
    print(f"답안지를 떴습니다: {OUT}")
    for case in cases:
        print(f"  {case['name']}: 이벤트 {len(case['events'])}개 / 보낸 줄 {len(case['sent'])}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

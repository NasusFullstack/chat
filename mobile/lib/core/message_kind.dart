/// 받은 말의 종류를 가르고, 입력줄 한 줄을 무엇으로 보낼지 정한다 - PC
/// `chat_core/commands.py`(`classify_message` · `parse_command` · `escape_literal` ·
/// `format_action`)와 같은 규칙. 답안지 `test/command_cases.json` 으로 맞춘다.
///
/// /me(행동)는 `\x01ACTION …\x01`, 우리끼리 쓰는 공지는 `\x01FCNOTICE …\x01` 틀에 담겨
/// 온다. 틀을 벗기지 않으면 폰에서는 /me 가 아예 안 보이거나(IRC - 모르는 틀은 버린다)
/// 제어 글자가 섞인 채로 보였다(서버 채팅). 판정은 여기 한 곳에서 하고 화면은 그리기만 한다.
library;

const String _ctcpDelim = '\x01';
const String actionTag = 'ACTION';
const String noticeTag = 'FCNOTICE';

const String kindChat = 'chat';
const String kindAction = 'action';
const String kindNotice = 'notice';

String? _unframe(String tag, String text) {
  if (text.length < 2 || !text.startsWith(_ctcpDelim) || !text.endsWith(_ctcpDelim)) {
    return null;
  }
  final inner = text.substring(1, text.length - 1);
  final prefix = '$tag ';
  if (!inner.startsWith(prefix)) return null;
  return inner.substring(prefix.length);
}

/// (종류, 보여 줄 본문). 틀이 아니면 그대로 보통 말이다
(String, String) classifyMessage(String text) {
  final action = _unframe(actionTag, text);
  if (action != null) return (kindAction, action);
  final notice = _unframe(noticeTag, text);
  if (notice != null) return (kindNotice, notice);
  return (kindChat, text);
}

// ------------------------------------------------------------------ 보내기

const String commandPrefix = '/';

/// /me 한 줄을 보낼 모양으로 감싼다(IRC 표준 CTCP ACTION - 다른 IRC 프로그램도 알아본다)
String formatAction(String text) => '$_ctcpDelim$actionTag $text$_ctcpDelim';

/// `/me 춤춘다` -> `('me', '춤춘다')`. 명령이 아니면 null.
///
/// `//abc` 처럼 빗금을 두 번 쓰면 명령이 아니라 `/abc` 라는 말을 보내겠다는 뜻이라
/// null 이다 - 앞 빗금 하나를 떼는 것은 [escapeLiteral] 이 한다.
(String, String)? parseCommand(String text) {
  if (!text.startsWith(commandPrefix)) return null;
  final body = text.substring(1);
  if (body.isEmpty || body[0].trim().isEmpty || body.startsWith(commandPrefix)) {
    return null;
  }
  final space = body.indexOf(' ');
  final name = space < 0 ? body : body.substring(0, space);
  final args = space < 0 ? '' : body.substring(space + 1);
  return (name.toLowerCase(), args.trim());
}

/// `//공지` -> `/공지` (명령으로 읽히지 않게 하는 표기)
String escapeLiteral(String text) =>
    text.startsWith('$commandPrefix$commandPrefix') ? text.substring(1) : text;

/// 폰에서 되는 명령. PC 는 서버마다 더 있지만(/join /whois ...) 폰 입력줄은 아직 이것뿐이다
const String meUsage = '/me <행동>';

/// 입력줄 한 줄을 **무엇으로 보낼지** 정한다. 보낼 것이면 `wire`, 못 보내면 `error`.
///
/// PC `ChatSession.send_message` + `common_commands._cmd_me` 와 같은 갈래다:
/// 명령이 아니면 그대로(`//` 는 빗금 하나 떼고), `/me` 는 행동 틀로, 그 밖의 명령은
/// **보내지 않고 왜인지 말한다** - `/join #방` 같은 것이 채팅으로 새 나가면 안 된다.
({String? wire, String? error}) resolveOutgoing(String text) {
  final cmd = parseCommand(text);
  if (cmd == null) return (wire: escapeLiteral(text), error: null);
  final (name, args) = cmd;
  if (name == 'me') {
    if (args.isEmpty) return (wire: null, error: '사용법: $meUsage');
    return (wire: formatAction(args), error: null);
  }
  return (
    wire: null,
    error: '/$name 은(는) 폰에서는 아직 안 되는 명령입니다. 폰에서는 /me 만 됩니다. '
        '「/」로 시작하는 말을 그대로 보내려면 //처럼 두 번 쓰세요.',
  );
}

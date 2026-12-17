/// 받은 말의 종류를 가른다 - PC `chat_core/commands.py` 의 `classify_message` 와 같은 규칙.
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

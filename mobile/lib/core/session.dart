/// 받은 줄을 보고 **무슨 일이 일어났는지** 판단한다. 화면도 소켓도 모른다.
///
/// PC 앱의 `chat_core/session.py` + `chat_core/protocols/irc.py`를 명세서로 읽고
/// 채팅에 필요한 만큼 옮긴 것이다. 화면은 여기서 나온 이벤트만 보고 그린다 -
/// "무슨 일인지"를 화면이 또 판단하면 PC와 모바일이 서로 다르게 해석하게 된다.
///
/// 여기 담긴 규칙 몇 개는 **실제 사고에서 나온 것**이라 지워서는 안 된다.
/// 각각 주석에 이유를 적어뒀다.
library;

import 'dart:convert';

import 'battle_protocol.dart' as bp;
import 'chat_port.dart';
import 'events.dart';
import 'irc_protocol.dart';
import 'message_kind.dart';

/// 서버로 한 줄 보내는 통로. 소켓을 여기 끌어들이지 않으려고 함수로 받는다.
typedef SendLine = void Function(String line);

// `EmitEvent` 는 events.dart 로 옮겼다 - 서버 채팅 판단도 같은 것을 쓴다

class ChatSession implements ChatPort {
  ChatSession({
    required this.send,
    required this.emit,
    required this.wantedNick,
    this.appVersion = '0.0.0',
  });


  final SendLine send;
  final EmitEvent emit;

  /// 서버가 확정해준 내 이름. 접속 전에는 비어 있다.
  @override
  String myId = '';

  /// 내가 쓰려던 이름. 밀리면 여기에 `_`를 붙여 다시 시도한다.
  String wantedNick;

  /// 지금 앱 버전. "무슨 프로그램 쓰세요?"에 답할 때 같이 알려준다
  final String appVersion;

  int _nickTries = 0;

  /// VERSION 물음에 마지막으로 답한 때(사람마다). 같은 사람에게는 3초에 한 번만 답한다
  /// (C-E09) - 연달아 물어 우리 답으로 서버 폭주 한도를 채우게 하면 우리가 끊긴다
  final Map<String, DateTime> _versionReplied = {};

  /// 채널마다 지금 누가 있는가.
  final Map<String, Set<String>> members = {};

  /// 지금 보고 있는 채널(서버가 채널을 안 알려주는 경우에 쓴다).
  String activeChannel = '';

  /// 353은 여러 줄로 쪼개져 오므로 모아뒀다가 366에서 한 번에 확정한다.
  final Map<String, List<String>> _namesBuffer = {};

  // ------------------------------------------------------------------ 보내기
  @override
  void login({String? password, String realname = ''}) {
    if (password != null && password.isNotEmpty) {
      send(formatPass(password));
    }
    send(formatNick(wantedNick));
    send(formatUser(wantedNick, realname.isEmpty ? wantedNick : realname));
  }

  @override
  void joinChannel(String name, {String key = ''}) {
    final channel = normalizeChannel(name);
    if (channel.isEmpty) return;
    send(formatJoin(channel, key));
  }

  /// IRC 에도 방 목록을 묻는 길(LIST)은 있지만 **쓰지 않는다.**
  ///
  /// 큰 서버는 방이 수만 개라 한 번 물으면 그만큼이 쏟아지고, 서버가 폭주로 보고
  /// 끊기도 한다(CLAUDE.md 2-4 와 같은 함정). 사람이 방 이름을 알고 들어가는 것이
  /// IRC 의 쓰임새다.
  @override
  bool get canListRooms => false;

  @override
  void requestRoomList() {}

  @override
  void leaveChannel(String channel) => send(formatPart(channel));

  /// 한 줄 보낸다. 긴 글은 나눠 보내고, **보낸 것은 내가 직접 화면에 올린다**.
  ///
  /// IRC 서버는 내가 보낸 말을 나에게 되돌려주지 않는다. 그래서 여기서 올리지 않으면
  /// 내 말만 화면에 안 보인다(PC 앱의 `IrcProtocol.send_chat`과 같은 이유).
  ///
  /// /me(행동 틀)는 틀째로 나누면 조각마다 틀이 깨진다 - **몸통을 나눈 뒤** 조각마다 틀을
  /// 씌운다(PC `IrcProtocol.send_chat`, C-C05). 화면에는 틀을 벗긴 행동으로 올린다.
  @override
  void sendChat(String channel, String text) {
    if (channel.isEmpty || text.isEmpty) return;
    final (kind, body) = classifyMessage(text);
    if (kind == kindAction) {
      final limit = maxMessageBytes - utf8.encode(formatAction('')).length;
      for (final piece in splitMessage(body, limit: limit)) {
        send(formatPrivmsg(channel, formatAction(piece)));
        emit(MessageReceived(
          channel: channel,
          sender: myId,
          text: piece,
          mine: true,
          kind: kindAction,
        ));
      }
      return;
    }
    for (final piece in splitMessage(text)) {
      send(formatPrivmsg(channel, piece));
      emit(MessageReceived(
        channel: channel,
        sender: myId,
        text: piece,
        mine: true,
      ));
    }
  }

  /// IRC 는 **서버가** 먼저 물어본다(90초마다). 우리가 보탤 것이 없다.
  @override
  void keepalive() {}

  @override
  void quit([String reason = '종료']) => send(formatQuit(reason));

  /// 전투 방 번호를 채널에 알린다. **주소는 안 실린다**(번호만).
  ///
  /// CTCP 프레임으로 보낸다 - 글자로 보이지 않아야 한다(CLAUDE.md 2-2).
  @override
  void announceBattleRoom(String channel, String room) =>
      send(formatPrivmsg(channel, bp.formatRoomNotice(room)));

  // ------------------------------------------------------------------ 받기
  /// 약속이 부르는 이름. IRC 로 오는 것은 **줄 하나**다.
  ///
  /// 받는 모양이 프로토콜마다 다른 것을 여기서 끝낸다 - 상태가 "지금 무슨 모양이
  /// 오지"를 알면 거기서 또 갈라진다.
  @override
  void handleIncoming(Object raw) {
    if (raw is String) handleLine(raw);
  }

  void handleLine(String raw) {
    final msg = parseLine(raw);
    final handler = _handlers[msg.command];
    if (handler != null) {
      handler(this, msg);
      return;
    }
    if (msg.command == '464' && myId.isEmpty) {
      // 서버 비밀번호가 틀렸다 - 25초 기다릴 것 없이 바로 알린다(C-E28)
      emit(const AuthFailed('서버 비밀번호를 확인해 주세요.'));
    } else if (nickCollisionNumerics.contains(msg.command)) {
      _onNickCollision(this, msg);
    } else if (channelJoinErrorNumerics.contains(msg.command)) {
      emit(ChannelJoinFailed('', channelJoinErrorText(msg.command, msg.trailing)));
    } else if (_isReportableNumeric(msg.command)) {
      // 명령을 보냈는데 답이 화면에 하나도 안 뜨면 먹통처럼 보인다.
      // 그래서 4xx/5xx 와 몇몇 안내 응답은 그대로 보여준다
      emit(SystemNotice(activeChannel, _numericText(msg)));
    }
  }

  static bool _isReportableNumeric(String command) {
    final n = int.tryParse(command);
    return n != null && n >= 400 && n <= 599;
  }

  static String _numericText(IrcMessage msg) {
    // 숫자 응답은 첫 칸이 항상 내 닉네임이라 빼고 나머지를 이어 붙인다
    final parts = msg.params.skip(1).where((p) => p.isNotEmpty).toList();
    return parts.isEmpty ? msg.raw.trim() : parts.join(' ');
  }

  static final Map<String, void Function(ChatSession, IrcMessage)> _handlers = {
    'PING': _onPing,
    rplWelcome: _onWelcome,
    rplNamReply: _onNamReply,
    rplEndOfNames: _onEndOfNames,
    'JOIN': _onJoin,
    'PART': _onPart,
    'KICK': _onKick,
    'QUIT': _onQuit,
    'NICK': _onNick,
    'PRIVMSG': _onPrivmsg,
    'NOTICE': _onNotice,
    'ERROR': _onError,
  };

  static void _onPing(ChatSession s, IrcMessage msg) {
    s.send(formatPong(msg.trailing));
  }

  static void _onWelcome(ChatSession s, IrcMessage msg) {
    // 서버가 **실제로 확정한 이름**을 001 첫 칸으로 알려준다. 길이 제한이나 치환 때문에
    // 우리가 보낸 것과 다를 수 있어서, 우리 값을 그냥 쓰면 엉뚱한 이름이 남는다
    s.myId = msg.params.isNotEmpty ? msg.params.first : s.wantedNick;
    s.emit(LoggedIn(s.myId));
  }

  static void _onNickCollision(ChatSession s, IrcMessage msg) {
    s._nickTries += 1;
    if (s._nickTries > maxNickRetries) {
      final reason = '닉네임을 정하지 못했습니다: ${msg.trailing}';
      // 아직 들어가기 전이면 로그인 실패다 - 기다리는 쪽을 바로 깨운다(C-E28)
      s.emit(s.myId.isEmpty ? AuthFailed(reason) : SystemNotice('', reason));
      return;
    }
    s.wantedNick = '${s.wantedNick}_';
    s.emit(NicknameRetrying(s.wantedNick));
    s.send(formatNick(s.wantedNick));
  }

  static void _onNamReply(ChatSession s, IrcMessage msg) {
    final channel = s._namesKey(msg.params.length > 2 ? msg.params[2] : '');
    s._namesBuffer.putIfAbsent(channel, () => []).addAll(parseNamesReply(msg));
  }

  static void _onEndOfNames(ChatSession s, IrcMessage msg) {
    final channel = s._namesKey(msg.params.length > 1 ? msg.params[1] : '');
    final found = s._namesBuffer.remove(channel) ?? const <String>[];
    if (!s.members.containsKey(channel)) {
      // 나간 뒤에 늦게 온 목록이거나 안 들어간 방의 목록이다 - 그 방 참여자 목록을
      // 만들지 않는다(PC C-C27). 만들면 안 들어간 방에 남의 이름이 생긴다
      return;
    }
    if (found.isEmpty) {
      // **빈 목록은 반영하지 않는다.** 353 없이 366만 오는 경우가 있는데(요청이 겹치거나
      // 다른 데서 NAMES를 부르거나), 그걸 그대로 쓰면 참여자 목록이 통째로 비어버린다.
      // PC 앱에서 "참여자가 다 사라져서 빈 공간으로 보인다"는 제보의 원인이었다.
      // 내가 들어가 있는 채널이 빈 목록일 수는 없다 - 최소한 내가 있다
      return;
    }
    s.members[channel] = found.toSet();
    s.emit(UserlistUpdated(channel, s._sortedMembers(channel)));
  }

  static void _onJoin(ChatSession s, IrcMessage msg) {
    final nick = msg.sourceNick;
    final channel =
        msg.trailing.isNotEmpty ? msg.trailing : (msg.params.isNotEmpty ? msg.params.first : '');
    s._addMember(channel, nick);
    if (nick == s.myId) {
      s.activeChannel = channel;
      s.emit(ChannelJoined(channel, '$channel 입장 완료'));
      s.send(formatNames(channel));
    } else {
      // 이름 목록을 모으는 중이면(353~366 사이) 거기에도 넣는다 - 안 그러면 366 이
      // 모아 둔 옛 목록으로 덮어 방금 들어온 사람이 빠진다(PC C-C17)
      s._namesBuffer[s._namesKey(channel)]?.add(nick);
      s.emit(SystemNotice(channel, '$nick님이 입장했습니다.', hasTime: true));
    }
  }

  static void _onPart(ChatSession s, IrcMessage msg) {
    final nick = msg.sourceNick;
    final channel = msg.params.isNotEmpty ? msg.params.first : '';
    s._removeMember(channel, nick);
    s._namesDrop(channel, nick);
    s.emit(SystemNotice(channel, '$nick님이 나갔습니다.', hasTime: true));
    if (nick == s.myId) {
      // 모으던 이름 목록도 버린다 - 늦게 온 366 이 나간 방 목록을 되살리지 않게(PC C-C17·27).
      // 열쇠는 방 목록에서 빼기 **전에** 구한다(빼고 나면 대소문자를 맞출 곳이 없다)
      s._namesBuffer.remove(s._namesKey(channel));
      s.members.remove(channel);
      s.emit(ChannelLeft(channel));
    }
  }

  /// 강제 퇴장(C-E21, PC `_on_kick` 과 같게). 나면 그 방을 나온 것으로, 남이면 목록에서 뺀다
  static void _onKick(ChatSession s, IrcMessage msg) {
    if (msg.params.length < 2) return;
    final channel = msg.params.first;
    final target = msg.params[1];
    final reason = msg.params.length > 2 ? msg.trailing : '';
    s._removeMember(channel, target);
    s._namesDrop(channel, target);
    s.emit(SystemNotice(channel,
        '$target님이 내보내졌습니다${reason.isEmpty ? '' : ' ($reason)'}.', hasTime: true));
    if (target == s.myId) {
      s.members.remove(channel);
      s._namesBuffer.remove(channel);
      if (s.activeChannel == channel) s.activeChannel = '';
      s.emit(ChannelLeft(channel));
    }
  }

  static void _onQuit(ChatSession s, IrcMessage msg) {
    // QUIT은 채널 정보가 없다. 그 사람이 있던 **모든 채널**에 반영해야 한다
    final nick = msg.sourceNick;
    // 모으던 이름 목록에서도 뺀다(PC C-C17)
    for (final names in s._namesBuffer.values) {
      names.removeWhere((u) => u == nick);
    }
    for (final channel in s.members.keys.toList()) {
      if (s.members[channel]?.contains(nick) ?? false) {
        s._removeMember(channel, nick);
        s.emit(SystemNotice(channel, '$nick님이 접속을 종료했습니다.', hasTime: true));
      }
    }
  }

  static void _onNick(ChatSession s, IrcMessage msg) {
    final oldNick = msg.sourceNick;
    final newNick =
        msg.trailing.isNotEmpty ? msg.trailing : (msg.params.isNotEmpty ? msg.params.first : '');
    if (oldNick == s.myId) {
      s.myId = newNick;
      s.wantedNick = newNick;
      s.emit(LoggedIn(newNick));
    }
    // 모으던 이름 목록에서도 바꾼다(PC C-C17)
    for (final names in s._namesBuffer.values) {
      for (var i = 0; i < names.length; i++) {
        if (names[i] == oldNick) names[i] = newNick;
      }
    }
    for (final channel in s.members.keys.toList()) {
      final set = s.members[channel]!;
      if (set.remove(oldNick)) {
        set.add(newNick);
        s.emit(UserlistUpdated(channel, s._sortedMembers(channel)));
        s.emit(SystemNotice(channel, '$oldNick님이 $newNick(으)로 이름을 바꿨습니다.',
            hasTime: true));
      }
    }
  }

  static void _onPrivmsg(ChatSession s, IrcMessage msg) {
    final target = msg.params.isNotEmpty ? msg.params.first : '';
    final text = msg.trailing;
    if (isVersionRequest(text)) {
      // "무슨 프로그램 쓰세요?" - 답해야 상대 화면에 춥채팅 + 폰으로 보인다.
      // 사람에게는 아무것도 안 보여준다(기계끼리 주고받는 것이다)
      final who = msg.sourceNick;
      final now = DateTime.now();
      final last = s._versionReplied[who];
      if (who.isEmpty || (last != null && now.difference(last).inMilliseconds < 3000)) {
        return;
      }
      if (s._versionReplied.length > 200) {
        s._versionReplied.removeWhere((_, at) => now.difference(at).inSeconds >= 3);
      }
      s._versionReplied[who] = now;
      s.send(formatVersionReply(who, ourClientVersion(s.appVersion)));
      return;
    }
    final (kind, body) = classifyMessage(text);
    // /me 는 틀로 시작해도 사람 말이다 - 숨기지 않고 아래에서 보여 준다(PC C-C05)
    if (isCtcpFrame(text) && kind != kindAction) {
      // 전투 방 알림이면 알려준다 - 이걸 못 알아들으면 폰에서는 전투에 아예 못 들어간다.
      // **방 번호 모양을 먼저 검사한다** - 다른 클라이언트가 흉내낸 값일 수 있다
      final room = bp.parseRoomNotice(text);
      if (room.isNotEmpty && msg.sourceNick != s.myId) {
        final where = target.startsWith('#') ? target : s.activeChannel;
        if (where.isNotEmpty) {
          s.emit(BattleRoomOpened(where, msg.sourceNick, room));
        }
        return;
      }
      // **해석 못 해도 채팅으로 흘리지 않는다.** PC 앱에서 잘린 base64 483자가
      // 채널에 그대로 쏟아진 사고가 있었다. 모르는 프레임은 조용히 버린다
      return;
    }
    final isWhisper = !target.startsWith('#') && !target.startsWith('&');
    final channel = isWhisper ? s.activeChannel : target;
    final sender = isWhisper ? '${msg.sourceNick} (귓속말)' : msg.sourceNick;
    s.emit(MessageReceived(
      channel: channel,
      sender: sender,
      text: body,
      mine: false,
      isMention: s.myId.isNotEmpty && body.contains('@${s.myId}'),
      // 귓속말은 지금 보는 채널에 보일 뿐 그 채널 말이 아니다 - 채널 기록에 안 올린다(G01).
      // 귓속말로 온 /me 도 귓속말로 둔다(PC 는 행동으로 그리고 따로 안 올린다 - 폰은 종류 하나로
      // 둘 다 나타낼 수 없어서 안 올리는 쪽을 지킨다)
      kind: isWhisper ? 'whisper' : kind,
    ));
  }

  static void _onNotice(ChatSession s, IrcMessage msg) {
    final text = msg.trailing;
    if (isCtcpFrame(text)) {
      // 기계끼리 주고받는 답(CTCP VERSION 응답 등)은 사람에게 보이면 안 된다
      return;
    }
    final target = msg.params.isNotEmpty ? msg.params.first : '';
    final channel = target.startsWith('#') ? target : s.activeChannel;
    s.emit(SystemNotice(channel, text));
  }

  static void _onError(ChatSession s, IrcMessage msg) {
    s.emit(ConnectionClosed(msg.trailing));
  }

  /// IRC 채널 이름은 대소문자를 가리지 않는다. 353·366 이 다른 표기로 오면(`#Dev`/`#dev`)
  /// 모아 둔 이름이 통째로 엇갈리므로 들어가 있는 방 이름으로 맞춘다(PC `_names_key`)
  String _namesKey(String channel) {
    final low = channel.toLowerCase();
    for (final joined in members.keys) {
      if (joined.toLowerCase() == low) return joined;
    }
    return channel;
  }

  /// 모으던 이름 목록에서 그 사람을 뺀다(353~366 사이에 나간 사람, PC C-C17)
  void _namesDrop(String channel, String nick) {
    _namesBuffer[_namesKey(channel)]?.removeWhere((u) => u == nick);
  }

  /// 참여자가 하나 늘었다. **바로 알린다** - 알리는 시점이 곳곳으로 갈라지면
  /// 화면에 뜨는 차례가 PC와 달라진다(파이썬도 add_member 안에서 바로 알린다).
  void _addMember(String channel, String nick) {
    members.putIfAbsent(channel, () => <String>{}).add(nick);
    emit(UserlistUpdated(channel, _sortedMembers(channel)));
  }

  void _removeMember(String channel, String nick) {
    members[channel]?.remove(nick);
    emit(UserlistUpdated(channel, _sortedMembers(channel)));
  }

  List<String> _sortedMembers(String channel) {
    final list = (members[channel] ?? const <String>{}).toList();
    list.sort();
    return list;
  }
}

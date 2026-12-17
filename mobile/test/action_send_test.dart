/// 폰에서 /me 보내기(12-17) - 입력줄에서 친 것이 **화면과 서버에 무엇으로** 가는가.
///
/// 판정 규칙은 `command_cases_test.dart`·`session_test.dart` 가 PC 답안지로 맞추고,
/// 여기서는 화면 상태(AppState)를 거친 결과를 본다: 행동으로 나가는가, 모르는 명령은
/// 채널에 안 나가고 안내가 남는가, 끊겨 있을 때 모아 두는가, 서버 채팅도 같은가.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/events.dart';
import 'package:chupchat/core/server_session.dart';
import 'package:chupchat/core/session.dart';
import 'package:chupchat/net/chat_link.dart';
import 'package:chupchat/ui/chat_page.dart';

const _me = 'monkey7';

/// IRC 에 붙어 #general 에 들어가 있는 상태. 세션이 낸 이벤트는 화면 상태로 간다
(AppState, List<String>) _ircChatting() {
  final state = AppState();
  final sent = <String>[];
  final session = ChatSession(send: sent.add, emit: state.handleEvent, wantedNick: _me);
  state.sessionForTest = session;
  session.handleLine(':irc.test 001 $_me :Welcome');
  session.handleLine(':$_me!~m@h JOIN #general');
  state.current = '#general';
  state.link = LinkState.connected;
  sent.clear();
  return (state, sent);
}

void main() {
  test('/me 는 행동으로 나가고 내 화면에 「행동」 줄로 남는다', () {
    final (state, sent) = _ircChatting();
    state.sendChat('/me 손을 흔든다');

    expect(sent, ['PRIVMSG #general :\x01ACTION 손을 흔든다\x01']);
    final line = state.lines['#general']!.last;
    expect(line.kind, 'action');
    expect(line.text, '손을 흔든다', reason: '제어 글자나 「/me」가 보이면 안 된다');
    expect(line.mine, isTrue);
  });

  test('//로 시작하면 빗금 하나 뗀 글자 그대로 나간다', () {
    final (state, sent) = _ircChatting();
    state.sendChat('//me 는 명령이 아님');
    expect(sent, ['PRIVMSG #general :/me 는 명령이 아님']);
    expect(state.lines['#general']!.last.kind, 'chat');
  });

  test('폰이 모르는 명령과 빈 /me 는 채널에 안 나가고 안내만 남는다', () {
    final (state, sent) = _ircChatting();
    state.sendChat('/join #random');
    state.sendChat('/me   ');
    expect(sent, isEmpty, reason: '「/join #random」이 채팅으로 새면 안 된다');
    final notes = state.lines['#general']!.where((l) => l.isSystem).map((l) => l.text).toList();
    expect(notes.any((t) => t.contains('/join') && t.contains('/me 만')), isTrue);
    expect(notes.any((t) => t.contains('사용법')), isTrue);
    expect(state.hasUnsent, isFalse);
  });

  test('끊겨 있으면 /me 도 모아 두고, 모르는 명령은 모으지 않는다', () {
    final state = AppState();
    state.handleEvent(const LoggedIn('나'));
    state.handleEvent(const ChannelJoined('#일반', '입장'));
    state.current = '#일반';

    state.sendChat('/join #잡담');
    expect(state.hasUnsent, isFalse, reason: '못 보내는 것을 모아 두면 다시 붙을 때 또 막힌다');
    expect(state.reconnect.active, isFalse);

    state.sendChat('/me 돌아왔다');
    expect(state.hasUnsent, isTrue);
    state.reconnect.cancel();
  });

  test('서버 채팅도 행동 틀로 보낸다(서버가 돌려준 것을 행동으로 그린다)', () {
    final state = AppState();
    final sent = <Map<String, Object?>>[];
    final session = ServerSession(
      send: (m) => sent.add(Map<String, Object?>.from(m as Map)),
      emit: state.handleEvent,
      userId: _me,
    )..myId = _me;
    state.sessionForTest = session;
    state.handleEvent(const LoggedIn(_me));
    state.handleEvent(const ChannelJoined('#general', '입장'));
    state.current = '#general';
    state.link = LinkState.connected;

    state.sendChat('/me 손을 흔든다');
    expect(sent.single['cmd'], 'msg');
    expect(sent.single['text'], '\x01ACTION 손을 흔든다\x01');

    // 서버가 그대로 돌려준다 - 화면에는 행동으로
    session.handleIncoming({
      'type': 'chat', 'channel': '#general', 'sender': _me, 'text': sent.single['text'],
    });
    expect(state.lines['#general']!.last.kind, 'action');
    expect(state.lines['#general']!.last.text, '손을 흔든다');
  });

  testWidgets('내가 보낸 행동도 「* 이름 행동」으로 그린다', (tester) async {
    final (state, _) = _ircChatting();
    state.sendChat('/me 손을 흔든다');
    await tester.pumpWidget(MaterialApp(home: ChatPage(state: state)));
    await tester.pump();
    expect(find.textContaining('* $_me 손을 흔든다', findRichText: true), findsOneWidget);
  });
}

/// 다음 묶음 - 폰의 /me(행동) 표시. 판정은 `session_test.dart` 가 PC 답안지와 대조하고,
/// 여기서는 PC 답안지로 못 보는 것을 본다: 화면에 「* 이름 행동」으로 그리는가, 서버 채팅
/// 쪽도 같은 틀을 벗기는가, 귓속말로 온 /me 는 귓속말로 남는가.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/events.dart';
import 'package:chupchat/core/message_kind.dart';
import 'package:chupchat/core/server_session.dart';
import 'package:chupchat/core/session.dart';
import 'package:chupchat/ui/chat_page.dart';

const _me = 'monkey7';

List<MessageReceived> _ircSays(List<String> lines) {
  final got = <MessageReceived>[];
  final session = ChatSession(
    send: (_) {},
    emit: (event) {
      if (event is MessageReceived) got.add(event);
    },
    wantedNick: _me,
  );
  session.handleLine(':irc.test 001 $_me :Welcome');
  session.handleLine(':$_me!~m@h JOIN #general');
  for (final line in lines) {
    session.handleLine(line);
  }
  return got;
}

void main() {
  group('틀 가르기(PC classify_message 와 같다)', () {
    test('ACTION·FCNOTICE 틀을 벗기고, 아니면 그대로', () {
      expect(classifyMessage('\x01ACTION 손을 흔든다\x01'), (kindAction, '손을 흔든다'));
      expect(classifyMessage('\x01FCNOTICE 점검합니다\x01'), (kindNotice, '점검합니다'));
      expect(classifyMessage('안녕'), (kindChat, '안녕'));
      // 닫는 표시가 없거나 다른 틀이면 행동이 아니다
      expect(classifyMessage('\x01ACTION 반쪽').$1, kindChat);
      expect(classifyMessage('\x01VERSION\x01').$1, kindChat);
      expect(classifyMessage('').$1, kindChat);
    });
  });

  group('IRC', () {
    test('귓속말로 온 /me 는 귓속말로 남는다 - 채널 기록에 안 올라가게', () {
      final got = _ircSays([':dori!d@h PRIVMSG $_me :\x01ACTION 몰래 손짓\x01']);
      expect(got, hasLength(1));
      expect(got.single.kind, 'whisper');
      expect(got.single.text, '몰래 손짓', reason: '제어 글자가 보이면 안 된다');
    });
  });

  group('서버 채팅', () {
    List<MessageReceived> serverSays(List<Map<String, Object?>> msgs) {
      final got = <MessageReceived>[];
      final session = ServerSession(
        send: (_) {},
        emit: (event) {
          if (event is MessageReceived) got.add(event);
        },
        userId: _me,
      )..myId = _me; // 로그인을 마친 뒤처럼(@이름 판정은 로그인한 이름으로 한다)
      for (final msg in msgs) {
        session.handleIncoming(msg);
      }
      return got;
    }

    test('PC 가 보낸 /me 를 틀째로 보이지 않는다', () {
      final got = serverSays([
        {'type': 'chat', 'channel': '#general', 'sender': 'dori', 'text': '\x01ACTION 손을 흔든다\x01'},
        {'type': 'chat', 'channel': '#general', 'sender': 'dori', 'text': '\x01ACTION @$_me 쿡\x01'},
      ]);
      expect(got.map((m) => (m.kind, m.text)).toList(),
          [('action', '손을 흔든다'), ('action', '@$_me 쿡')]);
      expect(got.last.isMention, isTrue, reason: '틀 안의 @이름도 부른 것이다');
    });

    test('입장 때 따라온 지난 기록도 같다', () {
      final got = serverSays([
        {
          'type': 'channel_result',
          'ok': true,
          'channel': '#general',
          'history': [
            {'sender': 'dori', 'text': '\x01ACTION 어제 손짓\x01'},
            {'sender': 'dori', 'text': '보통 말'},
          ],
        },
      ]);
      expect(got.map((m) => (m.kind, m.text)).toList(),
          [('action', '어제 손짓'), ('chat', '보통 말')]);
    });
  });

  group('화면', () {
    Future<void> pumpLines(WidgetTester tester, AppState state) async {
      tester.view.physicalSize = const Size(393, 851);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: ChatPage(state: state)));
      await tester.pump();
    }

    testWidgets('/me 는 「* 이름 행동」, 공지는 「-이름- 내용」, 보통 말은 「이름: 내용」', (tester) async {
      final state = AppState();
      state.channels.add('#general');
      state.current = '#general';
      for (final (kind, text) in [
        ('action', '손을 흔든다'),
        ('notice', '점검합니다'),
        ('chat', '안녕'),
      ]) {
        state.handleEvent(MessageReceived(
            channel: '#general', sender: 'dori', text: text, mine: false, kind: kind));
      }
      expect(state.lines['#general']!.map((l) => l.kind).toList(), ['action', 'notice', 'chat'],
          reason: '종류가 화면 줄까지 따라가야 그릴 수 있다');

      await pumpLines(tester, state);
      expect(find.text('* dori 손을 흔든다', findRichText: true), findsOneWidget);
      expect(find.text('-dori- 점검합니다', findRichText: true), findsOneWidget);
      expect(find.text('dori: 안녕', findRichText: true), findsOneWidget);
      expect(find.text('dori: 손을 흔든다', findRichText: true), findsNothing);
    });
  });
}

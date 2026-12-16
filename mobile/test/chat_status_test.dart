/// 채팅 화면 위 상태줄과 「채널 들어가기」 단추(A-015 4번, G07).
///
/// 예전에는 끊김·입장 실패·보낼 글 대기가 로그인 화면에만 떠서, 채팅 화면에서는 왜 말이
/// 안 나가는지 알 수 없었다. 그리고 그 말들이 **묵어서 남지 않는지**도 본다.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/events.dart';
import 'package:chupchat/ui/chat_page.dart';
import 'package:chupchat/ui/room_picker.dart' show channelNameField;

const Size narrow = Size(393, 851);

Future<void> pumpChat(WidgetTester tester, AppState state) async {
  tester.view.devicePixelRatio = 1.0;
  tester.view.physicalSize = narrow;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: ChatPage(state: state)));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('채널이 없으면 화면 가운데에 「채널 들어가기」 단추 - 눌러서 들어간다', (tester) async {
    final state = AppState()..handleEvent(const LoggedIn('몽키'));
    final asked = <String>[];
    state.onJoinForTest = asked.add;
    await pumpChat(tester, state);

    final button = find.widgetWithText(FilledButton, '채널 들어가기');
    expect(button, findsOneWidget, reason: '서랍을 안 열어도 보여야 한다');
    await tester.tap(button);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(channelNameField), 'pdlab');
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, '들어가기'));
    await tester.pumpAndSettle();
    expect(asked, ['pdlab']);
  });

  testWidgets('채널에 들어가 있으면 단추는 없다', (tester) async {
    final state = AppState()
      ..handleEvent(const LoggedIn('몽키'))
      ..handleEvent(const ChannelJoined('#pdlab', '입장'));
    await pumpChat(tester, state);
    expect(find.widgetWithText(FilledButton, '채널 들어가기'), findsNothing);
    expect(find.byType(ChatStatusBar), findsNothing, reason: '알릴 것이 없으면 줄도 없다');
  });

  testWidgets('입장 실패를 채팅 화면에 보이고, 다음에 들어가면 지운다', (tester) async {
    final state = AppState()
      ..handleEvent(const LoggedIn('몽키'))
      ..handleEvent(const ChannelJoined('#pdlab', '입장'));
    await pumpChat(tester, state);
    state.handleEvent(const ChannelJoinFailed('#잠김', '채널 비밀번호가 다릅니다'));
    await tester.pump();
    expect(find.text('채널 입장 실패 · 채널 비밀번호가 다릅니다'), findsOneWidget);
    state.handleEvent(const ChannelJoined('#다른방', '입장'));
    await tester.pump();
    expect(find.byType(ChatStatusBar), findsNothing, reason: '묵은 실패 문구가 남으면 안 된다');
  });

  testWidgets('끊긴 동안 보낸 글이 기다린다고 알린다', (tester) async {
    final state = AppState()
      ..handleEvent(const LoggedIn('몽키'))
      ..handleEvent(const ChannelJoined('#pdlab', '입장'));
    await pumpChat(tester, state);
    state.sendChat('안녕');       // 소켓이 없으므로 보내지 못하고 기다린다
    await tester.pump();
    expect(find.textContaining('보낼 글 1개가 연결을 기다립니다'), findsOneWidget);
    state.reconnect.cancel();     // 다시 붙기 예약은 이 시험의 일이 아니다(아무 데도 안 붙는다)
  });

  test('로그인 단계의 말은 로그인하면 지운다', () {
    final state = AppState();
    state.statusText = '닉네임이 사용 중이라 몽키_(으)로 다시 시도합니다.';
    state.handleEvent(const LoggedIn('몽키_'));
    expect(state.chatStatus, isEmpty);
  });

  test('채널 밖 서버 알림도 채널에 들어가면 지운다', () {
    final state = AppState()..handleEvent(const LoggedIn('몽키'));
    state.handleEvent(const SystemNotice('', '서버 알림: 오늘 점검'));
    expect(state.chatStatus, contains('서버 알림'));
    state.handleEvent(const ChannelJoined('#pdlab', '입장'));
    expect(state.chatStatus, isEmpty);
  });
}

/// A-017 - 채팅 화면 「로그아웃」: 한 번 묻고, 「로그아웃」일 때만 끊고 로그인 화면으로 간다.
///
/// 예전에는 폰에 채팅에서 로그인 화면으로 가는 길이 아예 없었다. 이름·서버·암호화를
/// 바꾸려면 설정에서 자동 접속을 끄고 앱을 다시 켜야 했다.
///
/// 아무 데도 접속하지 않는다 - 로그인 화면이 부르는 접속은 가짜가 세기만 한다.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/chat_port.dart';
import 'package:chupchat/login_store.dart';
import 'package:chupchat/net/chat_link.dart';
import 'package:chupchat/ui/chat_page.dart';
import 'package:chupchat/ui/login_page.dart';

/// 접속하려 한 횟수만 센다(진짜 소켓을 열지 않는다)
class _CountingState extends AppState {
  int connects = 0;

  @override
  Future<bool> connect({
    required String host,
    required int port,
    required String nick,
    String password = '',
    bool secure = true,
    String appVersion = '0.0.0',
    ChatKind kind = ChatKind.irc,
    bool makeAccount = false,
  }) async {
    connects++;
    return false;
  }
}

AppState _inRoom() {
  final state = AppState();
  state.myId = 'monkey7';
  state.channels.addAll(['#일반', '#잡담']);
  state.current = '#일반';
  state.members['#일반'] = ['monkey7', 'dori'];
  state.unread['#잡담'] = 2;
  return state;
}

Future<void> _pumpChat(WidgetTester tester, AppState state, VoidCallback onLogout) async {
  tester.view.physicalSize = const Size(393, 851);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: ChatPage(state: state, onLogout: onLogout)));
  await tester.pump();
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    PackageInfo.setMockInitialValues(
      appName: '춥채팅',
      packageName: 'kr.example.chupchat',
      version: '0.0.0',
      buildNumber: '0',
      buildSignature: '',
    );
  });

  testWidgets('채팅 화면 위쪽에 「로그아웃」이 있고, 누르면 먼저 묻는다', (tester) async {
    var left = 0;
    final state = _inRoom();
    await _pumpChat(tester, state, () => left++);

    expect(find.byTooltip('로그아웃'), findsOneWidget);
    await tester.tap(find.byTooltip('로그아웃'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text(logoutConfirmText), findsOneWidget, reason: '바로 끊지 않고 묻는다');

    // 「아니오」 - 아무것도 안 바뀐다
    await tester.tap(find.text('아니오'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.text(logoutConfirmText), findsNothing);
    expect(left, 0);
    expect(state.autoLoginHeld, isFalse);
    expect(state.myId, 'monkey7');
    expect(state.channels, ['#일반', '#잡담']);
  });

  testWidgets('「로그아웃」을 고르면 끊고 비운 뒤 로그인 화면으로 보낸다', (tester) async {
    var left = 0;
    final state = _inRoom();
    await _pumpChat(tester, state, () => left++);

    await tester.tap(find.byTooltip('로그아웃'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    await tester.tap(find.widgetWithText(FilledButton, '로그아웃'));
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 50)));
    await tester.pump();

    expect(left, 1, reason: '부른 쪽(main.dart)이 로그인 화면으로 바꾼다');
    expect(state.autoLoginHeld, isTrue, reason: '로그인 화면에서 방금 나온 이름으로 다시 들어가면 안 된다');
    expect(state.myId, isEmpty);
    expect(state.channels, isEmpty);
    expect(state.unread, isEmpty);
    expect(state.link, LinkState.idle);
  });

  testWidgets('부른 쪽이 없으면 단추를 흐리게 둔다(눌러도 갈 곳이 없다)', (tester) async {
    tester.view.physicalSize = const Size(393, 851);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(home: ChatPage(state: _inRoom())));
    await tester.pump();
    final button = tester.widget<IconButton>(
        find.ancestor(of: find.byTooltip('로그아웃'), matching: find.byType(IconButton)));
    expect(button.onPressed, isNull);
  });

  group('로그인 화면의 알아서 들어가기', () {
    Future<_CountingState> openLogin(WidgetTester tester, {required bool held}) async {
      await saveLastLogin(
          host: 'irc.example.org', port: 6697, nick: 'monkey7', secure: true, auto: true);
      final state = _CountingState()..autoLoginHeld = held;
      tester.view.physicalSize = const Size(393, 851);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(home: LoginPage(state: state, onDone: () {})));
      for (var i = 0; i < 6; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      return state;
    }

    testWidgets('평소에는 기억한 이름으로 알아서 들어간다', (tester) async {
      final state = await openLogin(tester, held: false);
      expect(state.connects, 1);
    });

    testWidgets('로그아웃하고 왔으면 알아서 들어가지 않는다 - 저장된 설정은 그대로', (tester) async {
      final state = await openLogin(tester, held: true);
      expect(state.connects, 0, reason: '방금 나온 이름으로 다시 들어가면 이름·서버를 못 바꾼다');
      expect((await loadLastLogin(ChatKind.irc)).auto, isTrue,
          reason: '다음에 앱을 켜면 평소처럼 들어가야 한다');
    });
  });
}

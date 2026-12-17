/// A-016 - 바뀐 규칙에 헷갈리지 않게: 미리 보이는 설명과 막힐 때 「왜 + 어떻게」.
///
/// 사용자 결정(12-16): 추천대로 바꾸되, 예전 사용자가 헷갈리지 않게 미리 알 수 있는 곳에는
/// 설명을 달고, 막히면 왜 안 되는지와 해결 방법을 알린다. 여기서는 그 설명·안내가 실제로
/// 뜨는지 본다. 서버에는 붙지 않는다(가짜 기록 창구·SharedPreferences 흉내만).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/events.dart';
import 'package:chupchat/core/irc_protocol.dart';
import 'package:chupchat/core/server_session.dart';
import 'package:chupchat/login_store.dart';
import 'package:chupchat/net/relay_api.dart';
import 'package:chupchat/ui/chat_page.dart';
import 'package:chupchat/ui/login_page.dart';
import 'package:chupchat/ui/room_picker.dart';
import 'package:chupchat/ui/settings_page.dart';

const String host = 'home.pdlab.kr';
const int port = 6697;

AppState loggedIn() {
  final state = AppState()
    ..host = host
    ..port = port;
  state.handleEvent(const LoggedIn('몽키'));
  return state;
}

class FakeLogs extends ChatLogApi {
  FakeLogs(this.answer) : super('irc', host, port);

  final List<Map<String, Object?>> answer;

  @override
  Future<List<Map<String, Object?>>> missed(String channel, double since) async => answer;

  @override
  Future<void> flush() async {}
}

Future<void> openJoinDialog(WidgetTester tester, AppState state) async {
  tester.view.devicePixelRatio = 1.0;
  tester.view.physicalSize = const Size(750, 832);
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(home: ChatPage(state: state)));
  await tester.pumpAndSettle();
  await tester.tap(find.byTooltip('채널 들어가기'));
  await tester.pumpAndSettle();
}

void main() {
  setUp(() {
    TestWidgetsFlutterBinding.ensureInitialized();
    SharedPreferences.setMockInitialValues({});
    PackageInfo.setMockInitialValues(
      appName: '춥채팅',
      packageName: 'kr.pdlab.chupchat',
      version: '2.6.6',
      buildNumber: '1',
      buildSignature: '',
    );
  });

  group('8번 - 암호화 없는 연결에서는 채널 비밀번호를 보내지 않는다', () {
    test('막고, 상태줄에 왜·어떻게를 보인다', () {
      final state = loggedIn()..secureForTest = false;
      final asked = <String>[];
      state.onJoinForTest = asked.add;

      state.joinChannel('#비밀', key: '열쇠');
      expect(asked, isEmpty, reason: '열쇠가 실린 입장이 나갔다');
      expect(state.chatStatus, contains(plainKeyBlockedText));
      expect(plainKeyBlockedText, contains('「암호화해서 연결」'));
      // 가는 길은 채팅 화면의 진짜 단추 이름이어야 한다(A-017 - 앱을 다시 켜는 먼 길 대신)
      expect(plainKeyBlockedText, contains('「로그아웃」'));
      expect(plainKeyBlockedText, isNot(contains('다시 켠')));

      state.joinChannel('#일반');
      expect(asked, ['#일반'], reason: '열쇠 없는 방은 그대로 들어간다');
      state.handleEvent(const ChannelJoined('#일반', '입장'));
      expect(state.chatStatus, isNot(contains(plainKeyBlockedText)),
          reason: '들어간 뒤에는 묵은 안내가 남지 않아야 한다(입장하면 지운다)');
    });

    test('암호화된 연결이면 그대로 보낸다', () {
      final state = loggedIn();
      final asked = <String>[];
      state.onJoinForTest = asked.add;
      state.joinChannel('#비밀', key: '열쇠');
      expect(asked, ['#비밀']);
      expect(state.keysAllowed, isTrue);
    });

    testWidgets('채널 들어가기 창의 비밀번호 칸이 잠기고 이유가 보인다', (tester) async {
      final state = loggedIn()..secureForTest = false;
      await openJoinDialog(tester, state);
      final keyField = tester.widget<TextField>(find.byKey(channelKeyField));
      expect(keyField.enabled, isFalse);
      expect(find.text(plainKeyBlockedText), findsOneWidget);
    });
  });

  group('11번 - 방 이름 칸에는 방 하나만', () {
    test('쉼표·띄어쓰기는 보내지 않고 이유를 보인다', () {
      final state = loggedIn();
      final asked = <String>[];
      state.onJoinForTest = asked.add;
      state.joinChannel('#a,#b');
      expect(asked, isEmpty);
      expect(state.chatStatus, contains(multiChannelText));
      state.joinChannel('#방 열쇠');
      expect(asked, isEmpty);
      expect(state.chatStatus, contains(spaceInChannelText));
    });

    testWidgets('치는 자리에서 이유를 보이고 「들어가기」를 잠근다', (tester) async {
      final state = loggedIn();
      final asked = <String>[];
      state.onJoinForTest = asked.add;
      await openJoinDialog(tester, state);

      expect(find.text(channelNameHelp), findsOneWidget, reason: '미리 보이는 설명');
      await tester.enterText(find.byKey(channelNameField), '#a,#b');
      await tester.pumpAndSettle();
      expect(find.text(multiChannelText), findsOneWidget);
      final button = tester.widget<FilledButton>(find.widgetWithText(FilledButton, '들어가기'));
      expect(button.onPressed, isNull, reason: '틀린 이름이면 누를 수 없어야 한다');

      await tester.enterText(find.byKey(channelNameField), '#a');
      await tester.enterText(find.byKey(channelKeyField), '열쇠');
      await tester.pumpAndSettle();
      expect(find.text(multiChannelText), findsNothing);
      await tester.tap(find.widgetWithText(FilledButton, '들어가기'));
      await tester.pumpAndSettle();
      expect(asked, ['#a']);
    });
  });

  group('10번 - 이름 기억을 끄면 방 목록·옛 이름도 지운다', () {
    test('끄고 들어가면 이 이름의 방 목록과 옛 열쇠 이름이 사라진다', () async {
      SharedPreferences.setMockInitialValues({'login_nick': 'mong22'});
      await saveRooms(host, port, 'mong22', ['#pdlab']);
      await saveRooms('irc.example.com', 6697, 'Mong22', ['#딴곳']);
      await saveRooms(host, port, '두리', ['#두리방']);

      await saveLastLogin(
          host: host, port: port, nick: 'mong22', secure: true, remember: false);

      final store = await SharedPreferences.getInstance();
      expect(store.getString('login_nick'), isNull, reason: '옛 열쇠의 이름이 남았다');
      expect(await loadRooms(host, port, 'mong22'), isEmpty);
      expect(await loadRooms('irc.example.com', 6697, 'mong22'), isEmpty,
          reason: '다른 서버에 적어 둔 같은 이름의 방도 지운다');
      expect(await loadRooms(host, port, '두리'), ['#두리방'],
          reason: '다른 사람(이름)의 방 목록은 건드리지 않는다');
      expect((await loadLastLogin()).nick, isEmpty);
    });

    test('끈 채로 들어가 있는 동안에는 방 목록을 적지 않는다', () async {
      final state = loggedIn()..rememberLogin = false;
      state.handleEvent(const ChannelJoined('#pdlab', '입장'));
      await state.roomsWritten;
      expect(await loadRooms(host, port, '몽키'), isEmpty);
    });

    testWidgets('끄기 전에 무엇이 지워지는지 보인다(로그인 화면)', (tester) async {
      // 목록이 길어 기본 크기 화면에서는 아래쪽 칸이 아직 안 그려진다 - 키 큰 화면으로 본다
      tester.view.devicePixelRatio = 1.0;
      tester.view.physicalSize = const Size(420, 1800);
      addTearDown(tester.view.reset);
      await tester.pumpWidget(MaterialApp(
          home: LoginPage(state: AppState(), onDone: () {})));
      await tester.pumpAndSettle();
      expect(find.text(rememberHelp), findsOneWidget);
      expect(find.text(secureSwitchHelp), findsOneWidget,
          reason: '「암호화해서 연결」을 끄면 무엇이 안 되는지도 미리 보인다');
    });
  });

  group('6번 - 폰이 프로필 표를 잃었을 때', () {
    test('서버가 403 으로 거절하면 그 번호를 기억한다(화면이 풀어 줄 수 있게)', () async {
      final api = ProfileApi('irc', 'chat.invalid', 6697);
      await http.runWithClient(
          () => api.publish('몽키', token: ''),
          () => MockClient((request) async =>
              http.Response('{"error": "taken"}', 403)));
      expect(api.lastStatus, 403);
      await http.runWithClient(
          () => api.publish('몽키', token: 'tok'),
          () => MockClient((request) async => http.Response('{"token": "tok"}', 200)));
      expect(api.lastStatus, 200);
    });

    testWidgets('설정 화면에 왜·어떻게를 보인다(거절됐을 때만)', (tester) async {
      final state = loggedIn();
      await tester.pumpWidget(MaterialApp(home: SettingsPage(state: state)));
      await tester.pumpAndSettle();
      expect(find.text(profileLockedNoteText), findsNothing);

      state.profileLocked = true;
      await tester.pumpWidget(MaterialApp(home: SettingsPage(state: state)));
      await tester.pumpAndSettle();
      expect(find.text(profileLockedNoteText), findsOneWidget);
      expect(profileLockedNoteText, contains('「프로필 표 되돌리기」'));
      expect(profileLockedNoteText, contains('껐다 켜도 다시 막히지 않아요'),
          reason: '표를 폰에 남기게 고친 뒤로는 「다음 업데이트에서 고칩니다」가 틀린 말이다');
      expect(profileLockedNoteText, isNot(contains('다음 업데이트')));
    });
  });

  group('헷갈림 막기', () {
    test('「(확인 안 됨)」 줄이 있으면 뜻을 한 번 풀어 준다', () async {
      final state = loggedIn();
      state.handleEvent(const ChannelJoined('#pdlab', '입장'));
      state.logsForTest = FakeLogs([
        {'ts': 1.0, 'sender': '두리', 'text': '수상한 말', 'seen': 1, 'own': false},
        {'ts': 2.0, 'sender': '두리', 'text': '꾸민 말 둘', 'seen': 1, 'own': false},
      ]);
      await state.fetchMissed('#pdlab');
      final texts = state.lines['#pdlab']!.map((l) => l.text).toList();
      expect(texts.where((t) => t == unvouchedNoteText).length, 1, reason: texts.toString());
    });

    test('모두 확인된 줄이면 풀이를 안 붙인다', () async {
      final state = loggedIn();
      state.handleEvent(const ChannelJoined('#pdlab', '입장'));
      state.logsForTest = FakeLogs([
        {'ts': 1.0, 'sender': '두리', 'text': '여럿이 본 말', 'seen': 2, 'own': false},
      ]);
      await state.fetchMissed('#pdlab');
      final texts = state.lines['#pdlab']!.map((l) => l.text).toList();
      expect(texts.contains(unvouchedNoteText), isFalse);
    });

    test('서버 채팅 거절은 들어간 방이 없어도 상태줄에 보인다', () {
      final state = loggedIn();
      final session = ServerSession(send: (_) {}, emit: state.handleEvent, userId: '몽키');
      session.handleIncoming({'type': 'error', 'text': '방은 20개까지 만들 수 있어요.'});
      expect(state.chatStatus, contains('방은 20개까지'),
          reason: '예전엔 들어간 방이 없으면 말없이 버렸다');
    });

    test('이모티콘을 못 받았을 때 설명 - http 는 왜 안 여는지까지', () {
      expect(emojiLoadFailedText('http://example.com/a.png'), contains('https://'));
      expect(emojiLoadFailedText('https://example.com/a.png'), isNotEmpty);
      expect(emojiLoadFailedText('https://example.com/a.png'), isNot(contains('http://')));
    });
  });
}

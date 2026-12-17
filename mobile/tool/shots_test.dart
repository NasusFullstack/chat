/// 폰 앱 미리보기 그림을 만든다 - 포트폴리오·소개 페이지용.
///
/// 실행(mobile/ 에서):
///
///     SHOTS_OUT=<그림을 둘 폴더> flutter test tool/shots_test.dart        (bash)
///     $env:SHOTS_OUT = '<폴더>'; flutter test tool\shots_test.dart        (PowerShell)
///
/// 만드는 것(폴더를 안 정하면 build/shots):
///
///     4_phone_chat.png    채팅 화면
///     5_phone_login.png   로그인 화면
///     6_phone_rooms.png   채팅 화면에서 채널 목록 서랍을 연 모습
///
/// **test/ 가 아니라 tool/ 에 둔 이유**: 그림을 만드는 도구이지 검사가 아니다. test/ 에
/// 두면 평소의 `flutter test` 와 CI 가 매번 돌린다. 여기서는 일부러 부를 때만 돈다.
///
/// 안전: 이 파일은 어디에도 접속하지 않는다. 상태(AppState)에 지어낸 이름과 대화를 직접
/// 넣고, 접속 함수(connect)는 부르지 않는다. 시험이 진짜 서버에 붙지 않게 막는
/// test/flutter_test_config.dart 는 tool/ 에는 적용되지 않으므로, 아래에서 HTTP 를 아예
/// 끊어 둔다. 화면에 나오는 이름·주소(몽키, 앨리스, irc.example.org 등)는 전부 지어낸 것이다.
///
/// 글꼴: 시험은 기본으로 글자를 네모로 그린다. 한글(맑은 고딕)·Roboto·아이콘 글꼴을 이
/// 컴퓨터에서 읽어 등록해야 실제 앱처럼 보인다. 맑은 고딕은 윈도우 글꼴 폴더, 나머지는
/// Flutter 설치 폴더(bin/cache/artifacts/material_fonts)에서 읽는다.
library;

import 'dart:io';
import 'dart:ui' as ui;

// ignore: deprecated_member_use
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/login_store.dart';
import 'package:chupchat/ui/chat_page.dart';
import 'package:chupchat/ui/login_page.dart';

/// 폰 화면 - 논리 390x844, 화소 비율 2 (그림은 780x1688)
const Size phoneLogical = Size(390, 844);
const double pixelRatio = 2.0;

// ---------------------------------------------------------------- 지어낸 도트 아이콘
// 16x16 PNG 를 base64 로 적은 것(PC 쪽 docs/make_shots.py 가 만든 것과 같다)
const String iconMonkey =
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAACXBIWXMAAA9hAAAPYQGoP6dpAAAAf0lEQVQ4jWNgGGjAiMyZlWXznxhNadOOwPXBGcRqRjeEkRzNyIYwomuOLCrBq2l5Xw8KnwmbZk2HCgZNhwq4ODIf3QIUA8gBlHsBOUrQwdsppxjeTjmF07C0aUcYmWAMbAqEc8wYhHPMcGpmYMCTkNC9gux0rAkJmyH4bB5GAAD5wjSUwqTzcwAAAABJRU5ErkJggg==';
const String iconAlice =
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAACXBIWXMAAA9hAAAPYQGoP6dpAAAAaklEQVQ4jWNgoBb4sDju/4fFcf9JVceETQE+zehiLMQqxAUYSdWADARiFzFieIFUgGKATuUpBp3KUzgVY5On2AW0DYMPZ2UYPpyVwWsI1miE22D8hKArGOG2kegNgdhFjCgGkGIITPMwAQCtiy88Xi9pCAAAAABJRU5ErkJggg==';
const String iconSquirrel =
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAACXBIWXMAAA9hAAAPYQGoP6dpAAAAaklEQVQ4jWNgoBboX3nyf//Kk/9JVceETQE+zehiLMQqxAUYSdWADArDzRkxvEAqQDGgtzieobc4HqdibPIUu4C2YRB4fCND4PGNeA3BGo0wsN7Sn6ArGGEMUr1RGG7OiGIAKYbANA8TAACKki9cYf5SqAAAAABJRU5ErkJggg==';
const String iconCat =
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAACXBIWXMAAA9hAAAPYQGoP6dpAAAAYUlEQVQ4jWNgoBa4efPx/5s3H/8nVR0TNgX4NKOLsRCrEBdgJFUDMlBXl2XE8AKpAMUAZ2dXBmdnV5yKsclT7ALahgH79OkM7NOn09YFjDAOqYaoq8sywl1AqiEwzcMEAAAEoDK2aKJcyQAAAABJRU5ErkJggg==';
const String iconRaccoon =
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAACXBIWXMAAA9hAAAPYQGoP6dpAAAAf0lEQVQ4jWNgGGjAiMypre36T4ym5uYyuD44g1jN6IYwkqMZ2RBGdM1BQX54Na1btwmFz4RNs69vAIOvbwBcHJmPbgGKAeQAyr2AHCXoQHDhIgbBhYtwGtbcXMbIBGNgU/A+Po7hfXwcTs0MDHgSErpXkJ2ONSFhMwSfzcMIAAArETOWm/W3RgAAAABJRU5ErkJggg==';

// ---------------------------------------------------------------- 글꼴
/// 윈도우 글꼴 폴더
String get _windowsFonts => '${Platform.environment['WINDIR'] ?? r'C:\Windows'}\\Fonts';

/// Flutter 설치 폴더의 material_fonts. FLUTTER_ROOT 가 없으면 시험 실행기(flutter_tester)의
/// 위치에서 거슬러 올라가 찾는다
String get _materialFonts {
  final root = Platform.environment['FLUTTER_ROOT'];
  if (root != null && root.isNotEmpty) {
    final dir = Directory('$root/bin/cache/artifacts/material_fonts');
    if (dir.existsSync()) return dir.path;
  }
  var dir = File(Platform.resolvedExecutable).parent;
  for (var i = 0; i < 8; i++) {
    final candidate = Directory('${dir.path}/artifacts/material_fonts');
    if (candidate.existsSync()) return candidate.path;
    dir = dir.parent;
  }
  throw StateError('material_fonts 폴더를 못 찾았습니다(FLUTTER_ROOT 를 정해 주세요)');
}

Future<void> _loadFont(String family, List<String> files) async {
  final loader = FontLoader(family);
  for (final path in files) {
    final bytes = File(path).readAsBytesSync();
    loader.addFont(Future.value(ByteData.sublistView(bytes)));
  }
  await loader.load();
}

Future<void> loadFonts() async {
  final material = _materialFonts;
  // 라틴 글자는 안드로이드의 기본 글꼴과 같은 Roboto, 한글은 맑은 고딕으로 받친다
  await _loadFont('Roboto', [
    '$material/roboto-regular.ttf',
    '$material/roboto-medium.ttf',
    '$material/roboto-bold.ttf',
    '$material/roboto-light.ttf',
  ]);
  await _loadFont('KR', [
    '$_windowsFonts\\malgun.ttf',
    '$_windowsFonts\\malgunbd.ttf',
  ]);
  await _loadFont('MaterialIcons', ['$material/materialicons-regular.otf']);
}

// ---------------------------------------------------------------- 화면 틀
/// main.dart 의 테마와 같다(씨앗색·어두운 쪽). 글꼴 이름만 위에서 등록한 것으로 지정한다.
/// 앱의 테마가 바뀌면 여기도 맞춰야 한다 - main.dart 는 테마를 밖으로 내놓지 않는다
ThemeData appTheme() => ThemeData(
      useMaterial3: true,
      colorScheme: ColorScheme.fromSeed(
        seedColor: const Color(0xFF7C6CF0),
        brightness: Brightness.dark,
      ),
      fontFamily: 'Roboto',
      fontFamilyFallback: const ['KR'],
    );

void useRealPhone(WidgetTester tester) {
  tester.view.devicePixelRatio = pixelRatio;
  tester.view.physicalSize = phoneLogical * pixelRatio;
  addTearDown(tester.view.reset);
}

Widget frame(GlobalKey key, Widget home) => RepaintBoundary(
      key: key,
      child: MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: appTheme(),
        home: home,
      ),
    );

/// 아직 안 풀린 그림(로고·얼굴 아이콘)이 풀리도록 진짜 시간을 조금 준다.
/// 시험의 가짜 시계는 이미지 해독을 기다려 주지 않는다
Future<void> letImagesDecode(WidgetTester tester) async {
  for (var i = 0; i < 3; i++) {
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 150)));
    await tester.pump();
  }
}

Future<void> saveShot(WidgetTester tester, GlobalKey key, String name) async {
  final out = Directory(Platform.environment['SHOTS_OUT'] ?? 'build/shots');
  out.createSync(recursive: true);
  await tester.runAsync(() async {
    final boundary = key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
    final image = await boundary.toImage(pixelRatio: pixelRatio);
    final bytes = (await image.toByteData(format: ui.ImageByteFormat.png))!;
    File('${out.path}/$name').writeAsBytesSync(bytes.buffer.asUint8List());
    // ignore: avoid_print
    print('$name  ${image.width}x${image.height}');
  });
}

// ---------------------------------------------------------------- 지어낸 대화
DateTime at(int minute) => DateTime(2026, 12, 16, 14, 20 + minute);

AppState fakeChat() {
  final state = AppState();
  // 접속하지 않는다 - 값을 직접 넣을 뿐이다
  state.myId = '몽키';
  state.host = 'irc.example.org';
  state.port = 6697;
  state.channels.addAll(['#일반', '#잡담', '#개발', '#게임', '#음악']);
  state.current = '#일반';
  state.unread['#잡담'] = 3;
  state.unread['#개발'] = 12;
  state.unread['#음악'] = 1;
  state.members['#일반'] = ['몽키', '앨리스', '다람쥐', '고양이', '너구리', '펭귄', 'Bob'];
  state.avatars.addAll({
    '몽키': iconMonkey,
    '앨리스': iconAlice,
    '다람쥐': iconSquirrel,
    '고양이': iconCat,
    '너구리': iconRaccoon,
  });

  ChatLine said(String who, String text, int minute, {bool mention = false}) =>
      ChatLine.message(
        sender: who,
        text: text,
        mine: who == '몽키',
        isMention: mention,
        at: at(minute),
      );

  state.lines['#일반'] = [
    ChatLine.system(text: '#일반 입장 완료', at: at(0)),
    said('앨리스', '다들 주말에 뭐 했어?', 1),
    said('Bob', '나는 이 채팅 프로그램 붙잡고 있었지', 2),
    said('펭귄', 'IRC 서버에 그대로 붙는 거라 아무 서버나 다 되더라', 3),
    said('몽키', '폰으로도 되던데 ㅋㅋ 방금 들어왔어', 4),
    said('다람쥐', '그러면 다른 IRC 프로그램 쓰는 사람이랑도 같이 대화되는 거야?', 5),
    said('펭귄', '응. 아이콘이랑 닉네임은 우리끼리만 보이고, 저쪽에는 안 깨져서 나가', 6),
    said('앨리스', '오 그거 어떻게 한 거야', 7),
    said('Bob', '@몽키 너도 아이콘 좀 바꿔봐. PC 앱에서 프로필 변경 누르면 돼', 8,
        mention: true),
    said('몽키', '지금 바꿨는데 어때', 9),
    said('앨리스', '귀엽다 ㅋㅋ', 10),
    ChatLine.system(text: '너구리님이 입장했습니다.', at: at(11)),
    said('너구리', '안녕하세요! 여기 처음이에요', 12),
    said('다람쥐', '어서 와~ 채널 목록은 왼쪽에서 밀면 나와', 13),
    said('몽키', '오 진짜네 편하다', 14),
    said('고양이', '나도 PC에서 같이 켜 놨는데 둘이 같은 방이 보여', 16),
    said('너구리', '창 닫아도 알림 계속 오는 거 맞죠?', 17),
    said('펭귄', '그건 PC 앱 얘기고 폰은 앱을 열어야 다시 붙어. 대신 그동안 오간 얘기는 채워 줘', 19),
    said('앨리스', '아 그래서 아까 "내가 없는 동안" 줄이 떴구나', 20),
    said('몽키', '맞아 ㅋㅋ 신기하더라', 21),
    ChatLine.system(text: '── 내가 없는 동안 오간 이야기 2줄 ──', at: at(22)),
    said('Bob', '다음 주에 같이 점심 먹을 사람?', 23),
    said('다람쥐', '나 갈래!', 24),
    ChatLine.system(text: '── 여기까지 ──', at: at(24)),
  ];
  return state;
}

Future<void> scrollToBottom(WidgetTester tester) async {
  final list = tester.widget<ListView>(find.byType(ListView).first);
  list.controller!.jumpTo(list.controller!.position.maxScrollExtent);
  await tester.pump();
}

/// HTTP 를 아예 끊어 둔다 - 어느 주소로든 나가려 하면 예외다
class _NoNetwork extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) =>
      throw StateError('shots_test: 네트워크 사용 금지');
}

/// 화면에 찍히는 버전은 pubspec.yaml 에서 읽는다(배포마다 고칠 필요 없게).
final (String, String) _pubspecVersion = () {
  final m = RegExp(r'^version:\s*([0-9.]+)\+(\d+)', multiLine: true)
      .firstMatch(File('pubspec.yaml').readAsStringSync());
  if (m == null) throw StateError('pubspec.yaml 에서 version 을 못 읽음');
  return (m.group(1)!, m.group(2)!);
}();

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    HttpOverrides.global = _NoNetwork();
    await loadFonts();
  });

  setUp(() {
    // ignore: invalid_use_of_visible_for_testing_member
    SharedPreferences.setMockInitialValues({});
    // ignore: invalid_use_of_visible_for_testing_member
    PackageInfo.setMockInitialValues(
      appName: '춥채팅',
      packageName: 'example.chupchat',
      version: _pubspecVersion.$1,
      buildNumber: _pubspecVersion.$2,
      buildSignature: '',
    );
  });

  testWidgets('4 - 채팅 화면', (tester) async {
    useRealPhone(tester);
    final key = GlobalKey();
    await tester.pumpWidget(frame(key, ChatPage(state: fakeChat(), onLogout: () {})));
    await tester.pump();
    await letImagesDecode(tester);
    await scrollToBottom(tester);
    await letImagesDecode(tester);
    await tester.pump(const Duration(milliseconds: 500));
    await saveShot(tester, key, '4_phone_chat.png');
    expect(tester.takeException(), isNull);
  });

  testWidgets('5 - 로그인 화면', (tester) async {
    useRealPhone(tester);
    // 이 폰에 "지난번 접속"이 남아 있는 것처럼 지어낸 값을 넣는다(알아서 들어가기는 끔 -
    // 켜 두면 화면이 접속을 시도한다)
    await saveLastLogin(
        host: 'irc.example.org',
        port: 6697,
        nick: 'monkey7',
        secure: true,
        remember: true,
        auto: false);
    final key = GlobalKey();
    await tester.pumpWidget(frame(key, LoginPage(state: AppState(), onDone: () {})));
    // 지난 접속을 읽어 칸을 채우고(_restore) 버전을 읽어 오는 틱
    for (var i = 0; i < 4; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
    await tester.runAsync(() => precacheImage(
        const AssetImage('assets/logo.png'), tester.element(find.byType(LoginPage))));
    await letImagesDecode(tester);
    // 단추 색이 바뀌는 움직임(0.2초)이 끝나도록 시계를 넉넉히 민다
    await tester.pump(const Duration(milliseconds: 600));
    await saveShot(tester, key, '5_phone_login.png');
    expect(tester.takeException(), isNull);
  });

  testWidgets('6 - 채널 목록 서랍', (tester) async {
    useRealPhone(tester);
    final key = GlobalKey();
    await tester.pumpWidget(frame(key, ChatPage(state: fakeChat(), onLogout: () {})));
    await tester.pump();
    await letImagesDecode(tester);
    await scrollToBottom(tester);
    tester.state<ScaffoldState>(find.byType(Scaffold).first).openDrawer();
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 600));
    await letImagesDecode(tester);
    await saveShot(tester, key, '6_phone_rooms.png');
    expect(tester.takeException(), isNull);
  });
}

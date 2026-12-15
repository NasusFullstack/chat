/// 바깥 주소 이모티콘은 **눌러야** 받는다(A-015 3번, PC 와 같은 규칙).
///
/// 저절로 받으면 그 주소 주인 서버에 내 IP 가 찍힌다. 우리 중계 서버 파일만 바로 받는다.
/// (시험 환경의 HTTP 는 flutter_test 가 막아 두므로 실제로 어디에도 붙지 않는다.)
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/core/relay.dart' as relay;
import 'package:chupchat/ui/chat_page.dart';

final own = '${relay.server}/files/${'a1' * 12}/사진.png';
const outside = 'https://example.com/e1.png';

void main() {
  // H-A03(12-16): 같은 자리의 위젯이 다른 주소로 다시 그려져도 앞 주소의 허락을 잇지 않는다
  testWidgets('주소 변경은 이전 표시 동의를 이어받지 않는다', (tester) async {
    Widget page(String url) => MaterialApp(home: Scaffold(body: EmojiInline(url: url)));
    await tester.pumpWidget(page(own));
    expect(find.byType(Image), findsOneWidget);
    await tester.pumpWidget(page(outside));
    expect(find.byType(Image), findsNothing);
  });
  test('저절로 받아도 되는 주소는 우리 중계 서버 파일뿐', () {
    expect(relay.autoLoadAllowed(own), isTrue);
    expect(relay.autoLoadAllowed(outside), isFalse);
    expect(relay.autoLoadAllowed('${relay.server}/files/emoji?group=x'), isFalse);
    expect(relay.autoLoadAllowed('${relay.server}/files/${'a1' * 12}/../../logs'), isFalse);
    expect(
        relay.autoLoadAllowed(
            'https://jsserv.pdlab.kr.evil.example/files/${'a1' * 12}/x.png'),
        isFalse);
  });

  testWidgets('우리 서버 이모티콘은 바로 그림으로', (tester) async {
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: EmojiInline(url: own))));
    expect(find.byType(Image), findsOneWidget);
    expect(find.textContaining('외부 이모티콘'), findsNothing);
  });

  testWidgets('바깥 이모티콘은 누르기 전에는 안 받고, 누르면 받는다', (tester) async {
    await tester.pumpWidget(
        const MaterialApp(home: Scaffold(body: EmojiInline(url: outside))));
    expect(find.byType(Image), findsNothing, reason: '누르기 전에 받으면 IP 가 남는다');
    expect(find.text('외부 이모티콘 · 눌러서 보기'), findsOneWidget);
    await tester.tap(find.text('외부 이모티콘 · 눌러서 보기'));
    await tester.pump();
    expect(find.byType(Image), findsOneWidget);
    expect(find.text('외부 이모티콘 · 눌러서 보기'), findsNothing);
  });
}

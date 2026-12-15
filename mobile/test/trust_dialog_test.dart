/// 인증서를 믿을지 묻는 창이 **새 지문·예전 지문·이유**를 같이 보이는가(A-015 2번).
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/net/irc_client.dart';
import 'package:chupchat/ui/login_page.dart';

const newFp = 'AB:AB:AB:AB';
const oldFp = 'CD:CD:CD:CD';

Future<bool?> openDialog(WidgetTester tester, TrustDialog dialog,
    {required String press}) async {
  bool? result;
  await tester.pumpWidget(MaterialApp(
    home: Builder(
      builder: (context) => TextButton(
        onPressed: () async {
          result = await showDialog<bool>(context: context, builder: (_) => dialog);
        },
        child: const Text('열기'),
      ),
    ),
  ));
  await tester.tap(find.text('열기'));
  await tester.pumpAndSettle();
  expect(find.text(press), findsOneWidget);
  await tester.tap(find.text(press));
  await tester.pumpAndSettle();
  return result;
}

void main() {
  testWidgets('처음 보는 서버 - 새 지문과 이유를 보이고 신뢰를 고를 수 있다', (tester) async {
    await tester.pumpWidget(const MaterialApp(
      home: Scaffold(
        body: TrustDialog(
            host: 'irc.example.invalid',
            port: 6697,
            fingerprint: newFp,
            previous: '',
            reason: '자체 서명 인증서(정식 인증기관이 확인해 주지 않음)'),
      ),
    ));
    expect(find.text('처음 접속하는 서버입니다'), findsOneWidget);
    expect(find.text(newFp), findsOneWidget);
    expect(find.textContaining('이유: 자체 서명'), findsOneWidget);
    expect(find.text('예전 지문'), findsNothing);
    expect(find.widgetWithText(FilledButton, '이 서버 신뢰'), findsOneWidget);
  });

  testWidgets('지문이 바뀐 서버 - 예전 지문을 같이 보이고 큰 단추는 취소다', (tester) async {
    const dialog = TrustDialog(
        host: 'irc.example.invalid',
        port: 6697,
        fingerprint: newFp,
        previous: oldFp,
        reason: '예전에 믿기로 한 인증서와 다릅니다');
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: dialog)));
    expect(find.text('인증서가 달라졌습니다'), findsOneWidget);
    expect(find.text(newFp), findsOneWidget);
    expect(find.text('예전 지문'), findsOneWidget);
    expect(find.text(oldFp), findsOneWidget);
    expect(find.textContaining('이유: 예전에 믿기로 한'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, '취소'), findsOneWidget,
        reason: '바뀐 지문이면 안전한 쪽이 큰 단추여야 한다');

    expect(await openDialog(tester, dialog, press: '취소'), isFalse);
    expect(await openDialog(tester, dialog, press: '그래도 신뢰'), isTrue);
  });

  test('못 믿는 이유를 사람 말로', () {
    final now = DateTime(2026, 12, 15);
    expect(
        badCertificateReason(
            subject: 'CN=a',
            issuer: 'CN=a',
            notBefore: DateTime(2026),
            notAfter: DateTime(2027),
            now: now),
        contains('자체 서명'));
    expect(
        badCertificateReason(
            subject: 'CN=a',
            issuer: 'CN=ca',
            notBefore: DateTime(2025),
            notAfter: DateTime(2026),
            now: now),
        '인증서 기한이 지남');
    expect(
        badCertificateReason(
            subject: 'CN=a',
            issuer: 'CN=ca',
            notBefore: DateTime(2025),
            notAfter: DateTime(2027),
            now: now),
        '믿을 수 있는 기관의 인증서가 아님');
  });
}

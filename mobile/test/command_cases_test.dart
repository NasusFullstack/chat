/// 입력줄 한 줄을 PC와 **같게** 명령으로 읽는가(폰 /me 보내기, 12-17).
///
/// 한쪽만 다르게 읽으면 같은 말을 쳐도 한쪽에서는 행동이, 다른 쪽에서는 `/me 춤춘다`
/// 라는 글자가 채널에 나간다. 답안지와 하나하나 맞춘다.
///
/// 답안지: `python tests/dump_command_cases.py`
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/core/message_kind.dart';

void main() {
  final file = File('test/command_cases.json');
  if (!file.existsSync()) {
    throw StateError('답안지가 없습니다. `python tests/dump_command_cases.py` 를 돌리세요.');
  }
  final cases = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;

  test('빗금·행동 틀·사용법이 PC와 같다', () {
    expect(commandPrefix, cases['prefix']);
    expect(formatAction(''), cases['action_empty']);
    expect(formatAction('손을 흔든다'), cases['action']);
    expect(meUsage, cases['me_usage']);
  });

  for (final raw in cases['parse'] as List) {
    final c = raw as Map<String, dynamic>;
    final text = c['text'] as String;
    test('명령 읽기: "$text"', () {
      final want = (c['command'] as List?)?.cast<String>();
      final got = parseCommand(text);
      expect(got == null ? null : [got.$1, got.$2], want);
      expect(escapeLiteral(text), c['literal']);
    });
  }

  test('보낼 것 정하기 - 명령이 아니면 그대로, //는 빗금 하나 떼고', () {
    expect(resolveOutgoing('안녕'), (wire: '안녕', error: null));
    expect(resolveOutgoing('//me 글자'), (wire: '/me 글자', error: null));
  });

  test('보낼 것 정하기 - /me 는 행동 틀로, 빈 /me 는 사용법', () {
    expect(resolveOutgoing('/me 춤춘다'), (wire: formatAction('춤춘다'), error: null));
    expect(resolveOutgoing('/ME 춤춘다').wire, formatAction('춤춘다'));
    final empty = resolveOutgoing('/me');
    expect(empty.wire, isNull, reason: '빈 행동을 보내면 안 된다');
    expect(empty.error, contains(meUsage));
  });

  test('보낼 것 정하기 - 폰이 모르는 명령은 보내지 않고 왜인지 말한다', () {
    for (final text in ['/join #잡담', '/nick 새이름', '/행동 한글']) {
      final out = resolveOutgoing(text);
      expect(out.wire, isNull, reason: '$text 가 채팅으로 새 나가면 안 된다');
      expect(out.error, contains('//'), reason: '그대로 보내는 길도 알려 준다');
    }
  });
}

/// 코덱스 E 점검(12-16)에서 고친 IRC 받기·보내기 다듬기.
///
/// - C-E09: "version" 이라고 친 사람 말은 그대로 보이고, CTCP 물음에는 같은 사람에게 3초에 한 번만 답한다
/// - C-E21: 강제 퇴장(KICK)을 처리한다
/// - C-E28: 들어가기 전 서버 비밀번호 거절·닉네임 다 막힘은 바로 실패로 알린다
/// - C-E07: "\x01" 한 글자가 와도 전투 알림 해석이 터지지 않는다
/// - C-E06: 줄 끝 없이 끝없이 오는 수신은 끊는다
/// - C-E08: 그림 문자를 반으로 자르지 않는다(답안지 irc_cases.json 의 split 에도 있다)
///
/// 모두 메모리 안에서만 돈다(서버에 붙지 않는다).
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/core/battle_protocol.dart' as bp;
import 'package:chupchat/core/events.dart';
import 'package:chupchat/core/irc_protocol.dart';
import 'package:chupchat/core/session.dart';
import 'package:chupchat/net/irc_client.dart';

void main() {
  (ChatSession, List<String>, List<ChatEvent>) make({bool loggedIn = true}) {
    final sent = <String>[];
    final got = <ChatEvent>[];
    final s = ChatSession(send: sent.add, emit: got.add, wantedNick: 'me');
    if (loggedIn) s.handleLine(':irc.example 001 me :Welcome');
    got.clear();
    sent.clear();
    return (s, sent, got);
  }

  test('VERSION 물음인지가 PC와 같다(답안지)', () {
    final cases = jsonDecode(File('test/irc_cases.json').readAsStringSync())
        as Map<String, dynamic>;
    for (final raw in cases['is_version_request'] as List) {
      final c = raw as Map<String, dynamic>;
      expect(isVersionRequest(c['text'] as String), c['out'],
          reason: '입력: ${jsonEncode(c['text'])}');
    }
  });

  test('채팅으로 친 version 은 말로 보이고 답하지 않는다', () {
    final (s, sent, got) = make();
    s.handleLine(':me!u@h JOIN #일반');
    got.clear();
    sent.clear();
    s.handleLine(':두리!u@h PRIVMSG #일반 :version');
    expect(got.whereType<MessageReceived>().map((e) => e.text), ['version']);
    expect(sent, isEmpty);
  });

  test('VERSION 물음에는 같은 사람에게 3초에 한 번만 답한다', () {
    final (s, sent, _) = make();
    for (final who in ['두리', '두리', '세리']) {
      s.handleLine(':$who!u@h PRIVMSG me :\x01VERSION\x01');
    }
    expect(sent.length, 2);
    expect(sent[0], startsWith('NOTICE 두리 '));
    expect(sent[1], startsWith('NOTICE 세리 '));
  });

  test('내가 쫓겨나면 그 방을 나온 것으로 본다', () {
    final (s, _, got) = make();
    s.handleLine(':me!u@h JOIN #일반');
    s.handleLine(':두리!u@h JOIN #일반');
    got.clear();
    s.handleLine(':방장!u@h KICK #일반 두리 :그만');
    expect(s.members['#일반'], isNot(contains('두리')));
    expect(got.whereType<ChannelLeft>(), isEmpty);
    s.handleLine(':방장!u@h KICK #일반 me :너도');
    expect(got.whereType<ChannelLeft>().map((e) => e.channel), ['#일반']);
    expect(s.members.containsKey('#일반'), isFalse);
    expect(s.activeChannel, isEmpty);
  });

  test('들어가기 전 서버 비밀번호 거절은 바로 실패로', () {
    final (s, _, got) = make(loggedIn: false);
    s.handleLine(':irc.example 464 * :Password incorrect');
    expect(got.whereType<AuthFailed>(), hasLength(1));
  });

  test('들어가기 전 닉네임이 다 막히면 바로 실패로', () {
    final (s, _, got) = make(loggedIn: false);
    for (var i = 0; i <= maxNickRetries; i++) {
      s.handleLine(':irc.example 433 * me :Nickname is already in use');
    }
    expect(got.whereType<AuthFailed>(), hasLength(1));
  });

  test('"\\x01" 한 글자에도 전투 알림 해석이 터지지 않는다', () {
    expect(bp.parseRoomNotice('\x01'), isEmpty);
    final (s, _, got) = make();
    s.handleLine(':me!u@h JOIN #일반');
    s.handleLine(':두리!u@h PRIVMSG #일반 :\x01');
    expect(got.whereType<MessageReceived>(), isEmpty);
  });

  test('줄 끝 없이 끝없이 오는 수신은 끊는다', () async {
    final client = IrcClient();
    final lines = <String>[];
    final states = <LinkState>[];
    final a = client.lines.listen(lines.add);
    final b = client.state.listen(states.add);
    client.feedForTest(utf8.encode('PING :1\r\nPING :2\n'));
    client.feedForTest(List.filled(IrcClient.maxLineBytes + 1, 0x61));
    await Future<void>.delayed(Duration.zero);
    expect(lines, ['PING :1', 'PING :2']);
    expect(states, contains(LinkState.failed));
    expect(client.lastError, contains('너무 깁니다'));
    await a.cancel();
    await b.cancel();
    client.dispose();
  });

  test('그림 문자를 반으로 자르지 않는다', () {
    final text = '${'가' * 121}ab${'\u{1F600}' * 20}';
    final pieces = splitMessage(text);
    expect(pieces.join(), text);
    for (final p in pieces) {
      expect(utf8.encode(p).length, lessThanOrEqualTo(maxMessageBytes));
      expect(utf8.decode(utf8.encode(p)), p, reason: '반쪽 글자가 없어야 한다');
    }
  });
}

/// 코덱스 E 점검(12-16): 지금 보는 방과 귓속말이 뜨는 방을 맞추고(C-E25),
/// 얼굴 찾기는 60명씩 나눠 다 묻고 못 받은 묶음은 다시 묻는다(C-E27).
/// 모두 메모리 안에서만 돈다(서버에 붙지 않는다 - 요청은 MockClient 가 받는다).
library;

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/session.dart';
import 'package:chupchat/net/relay_api.dart';

void main() {
  test('귓속말은 지금 보는 방에, 그 방을 나오면 남은 방에 뜬다', () {
    final state = AppState();
    final session = ChatSession(send: (_) {}, emit: state.handleEvent, wantedNick: '나');
    state.sessionForTest = session;
    session.handleLine(':irc.example 001 나 :Welcome');
    session.handleLine(':나!u@h JOIN #가');
    session.handleLine(':나!u@h JOIN #나');
    state.showChannel('#가');
    expect(session.activeChannel, '#가');
    session.handleLine(':두리!u@h PRIVMSG 나 :몰래');
    expect(state.lines['#가']!.map((l) => l.text), contains('몰래'));
    session.handleLine(':나!u@h PART #가');
    expect(state.current, '#나');
    expect(session.activeChannel, '#나');
  });

  test('얼굴 찾기는 60명씩 나눠 다 묻고, 못 받은 묶음은 다음에 다시 묻는다', () async {
    final api = ProfileApi('irc', 'chat.invalid', 6697);
    final nicks = [for (var i = 0; i < fallbackLookup + 5; i++) '사람$i'];
    var calls = 0;
    final first = await http.runWithClient(() => api.lookup(nicks), () => MockClient((request) async {
      calls += 1;
      final asked = (jsonDecode(request.body) as Map)['who'] as List;
      if (calls == 1) return http.Response('busy', 503);
      return http.Response(jsonEncode({
        'profiles': {for (final who in asked) who: {'avatar': 'QUJD'}},
      }), 200);
    }));
    expect(calls, 2, reason: '60명 넘으면 두 번에 나눠 묻는다');
    expect(first.length, 5);
    var again = 0;
    final second = await http.runWithClient(() => api.lookup(nicks), () => MockClient((request) async {
      again += 1;
      final asked = (jsonDecode(request.body) as Map)['who'] as List;
      return http.Response(jsonEncode({
        'profiles': {for (final who in asked) who: {'avatar': 'QUJD'}},
      }), 200);
    }));
    expect(again, 1, reason: '못 받은 첫 묶음만 다시 묻는다');
    expect(second.length, fallbackLookup);
  });
}

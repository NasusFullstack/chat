/// 프로필 표를 폰에 남긴다(A-016 6번, 12-16).
///
/// 예전엔 표를 메모리에만 들고 있어서 앱을 껐다 켜면 잃었고, 그 뒤로 서버가 403 으로
/// 거절했다. 여기서는 **앱을 새로 켠 것(새 AppState)** 이 앞에서 받은 표를 그대로 보내는지,
/// 다른 이름·서버에는 그 표를 안 보내는지를 서버 없이 본다(요청은 MockClient 가 받는다).
library;

import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/events.dart';
import 'package:chupchat/core/relay.dart' as relay;
import 'package:chupchat/login_store.dart';
import 'package:chupchat/net/relay_api.dart';
import 'package:chupchat/profile_tokens.dart';

const host = 'chat.invalid';
const port = 6697;

/// 앱을 켜고 [nick] 으로 들어간 상태(접속은 안 한다)
AppState started(String nick, {String server = host}) {
  final state = AppState()
    ..host = server
    ..port = port;
  state.handleEvent(LoggedIn(nick));
  state.profilesForTest = ProfileApi('irc', server, port);
  return state;
}

/// [state] 가 아이콘을 올릴 때 보낸 표. 서버는 [answer] 를 돌려준다
Future<String> sentToken(AppState state, String answer) async {
  var sent = '<보내지 않음>';
  await http.runWithClient(
      () => state.publishProfile('AAAA'),
      () => MockClient((request) async {
            sent = (jsonDecode(request.body) as Map)['token'] as String;
            return http.Response(jsonEncode({'ok': true, 'token': answer}), 200);
          }));
  await state.profileTokensWritten;
  return sent;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('앱을 껐다 켜도 표가 남는다', () {
    test('새로 켠 앱이 앞에서 받은 표를 그대로 보낸다', () async {
      final first = started('몽키');
      expect(await sentToken(first, 'tok1'), '', reason: '처음에는 표가 없다');

      final again = started('몽키'); // 앱을 새로 켬 - 메모리는 비어 있다
      expect(await sentToken(again, 'tok1'), 'tok1',
          reason: '껐다 켠 뒤에도 표를 보내야 서버가 403 으로 막지 않는다');
    });

    test('표는 자리(쪽+서버+포트+이름)마다 따로다 - 남의 자리에 보내지 않는다', () async {
      await sentToken(started('몽키'), 'tok1');

      expect(await sentToken(started('다람쥐'), 'tok2'), '', reason: '다른 이름');
      expect(await sentToken(started('몽키', server: 'other.invalid'), 'tok3'), '',
          reason: '같은 이름이라도 다른 서버');
      expect(await sentToken(started('몽키'), 'tok1'), 'tok1',
          reason: '다른 자리의 표를 적어도 먼저 적은 표가 남는다');

      final saved = await loadProfileTokens();
      expect(saved, {
        relay.whoId('irc', host, port, '몽키'): 'tok1',
        relay.whoId('irc', host, port, '다람쥐'): 'tok2',
        relay.whoId('irc', 'other.invalid', port, '몽키'): 'tok3',
      });
    });

    test('폰에는 이름·서버 주소가 그대로 남지 않는다(자리 id 는 해시)', () async {
      await sentToken(started('몽키'), 'tok1');
      final prefs = await SharedPreferences.getInstance();
      final raw = prefs.getString(profileTokensKey)!;
      expect(raw, isNot(contains('몽키')));
      expect(raw, isNot(contains(host)));
    });

    test('「이름 기억하기」를 꺼도 표는 지우지 않는다(지우면 다음 접속부터 403)', () async {
      await sentToken(started('몽키'), 'tok1');
      await forgetName('몽키');
      expect(await sentToken(started('몽키'), 'tok1'), 'tok1');
    });

    test('서버가 거절하면(403) 있던 표를 지우지 않는다', () async {
      await sentToken(started('몽키'), 'tok1');
      final state = started('몽키');
      await http.runWithClient(
          () => state.publishProfile('AAAA'),
          () => MockClient((request) async =>
              http.Response('{"error": "taken"}', 403)));
      await state.profileTokensWritten;
      expect((await loadProfileTokens()).values, ['tok1']);
    });
  });

  group('적고 읽기', () {
    test('읽지 못하는 값은 옆에 남기고 새로 쓴다(덮어서 잃지 않는다)', () async {
      SharedPreferences.setMockInitialValues({profileTokensKey: '{깨짐'});
      expect(await loadProfileTokens(), isEmpty);
      await saveProfileToken('a' * 24, 'tok');
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(profileTokensBrokenKey), '{깨짐');
      expect(await loadProfileTokens(), {'a' * 24: 'tok'});
    });

    test('빈 자리·빈 표는 적지 않는다', () async {
      await saveProfileToken('', 'tok');
      await saveProfileToken('a' * 24, '');
      expect(await loadProfileTokens(), isEmpty);
    });

    test('모양이 다른 값(글자가 아닌 표)은 버리고 읽는다', () async {
      SharedPreferences.setMockInitialValues(
          {profileTokensKey: jsonEncode({'a' * 24: 'tok', 'b' * 24: 3, 'c' * 24: ''})});
      expect(await loadProfileTokens(), {'a' * 24: 'tok'});
    });
  });
}

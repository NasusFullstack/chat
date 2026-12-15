/// 암호화를 끄고 비밀번호를 넣으면 **붙기 전에** 막는다(A-015 1번).
///
/// 암호화 없이 보내면 같은 와이파이의 누구든 비밀번호를 그대로 읽는다. 자동 접속도
/// AppState.connect 한 길로 오므로 거기서 막는지 본다. 막힌 경우에는 소켓을 열지 않으므로
/// 이 시험은 아무 데도 접속하지 않는다.
library;

import 'package:flutter_test/flutter_test.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/net/chat_link.dart';

void main() {
  test('암호화를 끄고 비밀번호를 넣으면 붙지 않고 이유를 말한다', () async {
    final state = AppState();
    final ok = await state.connect(
      host: 'irc.example.invalid',
      port: 6667,
      nick: '몽키',
      password: 'nickserv비번',
      secure: false,
    );
    expect(ok, isFalse);
    expect(state.statusText, plainPasswordBlockedText);
    expect(state.statusText, contains('암호화'));
    expect(state.statusText, contains('비워'));
    expect(state.link, isNot(LinkState.connecting),
        reason: '막았으면 접속을 시작하지도 않아야 한다');
  });
}

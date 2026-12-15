/// 지난 대화를 **실제로 받아오는가**.
///
/// "모바일이 이전 채팅을 못 불러온다"는 신고의 원인이 여기 있었다. 채널에 들어가면
/// "입장 완료"를 먼저 화면에 올리고 나서 못 본 대화를 받아오는데, 받아올 기준을
/// "화면에 있는 가장 최근 줄의 시각"으로 잡고 있었다. 방금 올린 **안내가 지금 시각**
/// 이라 서버에 "지금 이후 것만 달라"고 묻게 되고, 그러면 언제나 0줄이 온다.
///
/// 서버에는 멀쩡히 쌓여 있었다(실측: #pdlab 38줄). 조용히 틀리는 종류라 검사로 못 박는다.
library;

import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:chupchat/app_state.dart';
import 'package:chupchat/core/events.dart';
import 'package:chupchat/core/relay.dart' as relay;
import 'package:chupchat/net/relay_api.dart';

/// 가짜 기록 창구 - **무엇을 물었는지** 적어둔다.
///
/// 규칙을 검사에 베껴 쓰지 않는다. 베껴 쓰면 코드가 바뀔 때 검사는 안 바뀌어서
/// 같은 버그를 또 못 잡는다(CLAUDE.md 11-5)
class FakeLogs extends ChatLogApi {
  FakeLogs() : super('irc', 'home.pdlab.kr', 6697);

  final List<({String channel, double since})> asked = [];
  List<Map<String, Object?>> answer = const [];

  @override
  Future<List<Map<String, Object?>>> missed(String channel, double since) async {
    asked.add((channel: channel, since: since));
    return answer;
  }

  @override
  Future<void> flush() async {}
}

/// 답을 검사가 정한 때에 돌려주는 가짜(늦게 온 옛 답 흉내).
class GatedLogs extends FakeLogs {
  GatedLogs(this.replies);

  final List<Future<List<Map<String, Object?>>>> replies;

  @override
  Future<List<Map<String, Object?>>> missed(String channel, double since) {
    asked.add((channel: channel, since: since));
    return replies.removeAt(0);
  }
}

/// 무엇을 올리려 했는지만 적는 가짜(네트워크 없음).
class RecordingLogs extends FakeLogs {
  final List<String> recorded = [];

  @override
  void record(String channel, String sender, String text, double ts, {bool mine = false}) {
    recorded.add(text);
  }
}

/// 실제 코드가 "언제 이후 것"을 물었는지.
Future<double> askedSince(AppState state, String channel) async {
  final logs = FakeLogs();
  state.logsForTest = logs;
  await state.fetchMissed(channel);
  return logs.asked.isEmpty ? -1 : logs.asked.last.since;
}

ChatLine systemAt(DateTime at) => ChatLine.system(text: '입장 완료', at: at);

ChatLine saidAt(DateTime at) => ChatLine.message(
    sender: '두리', text: '안녕', mine: false, isMention: false, at: at);

AppState joined(String channel) {
  final state = AppState();
  state.handleEvent(const LoggedIn('나'));
  state.handleEvent(ChannelJoined(channel, '$channel 입장 완료'));
  return state;
}

void main() {
  test('들어간 직후에는 **하루치를 다 받아온다**', () async {
    // 여기가 이 버그의 자리였다. 화면에는 방금 올린 "입장 완료"뿐인데 그걸 기준으로
    // 삼아서 "지금 이후"를 묻고 있었고, 그래서 언제나 0줄이 왔다
    final state = joined('#pdlab');
    final since = await askedSince(state, '#pdlab');

    final day = DateTime.now().millisecondsSinceEpoch / 1000 - 24 * 3600;
    expect(since, closeTo(day, 5),
        reason: '안내를 기준으로 삼으면 지난 대화를 영영 못 받는다');
  });

  test('이미 본 대화가 있으면 그 뒤부터 받는다', () async {
    final state = joined('#pdlab');
    final older = DateTime.now().subtract(const Duration(hours: 2));
    state.lines['#pdlab']!.add(ChatLine.message(
        sender: '두리', text: '안녕', mine: false, isMention: false, at: older));

    final since = await askedSince(state, '#pdlab');
    expect(since, closeTo(older.millisecondsSinceEpoch / 1000, 0.01),
        reason: '겹치지 않게 본 데까지만 건너뛴다');
  });

  test('안내가 대화보다 뒤에 쌓여도 대화 쪽을 본다', () async {
    final state = joined('#pdlab');
    final said = DateTime.now().subtract(const Duration(hours: 3));
    state.lines['#pdlab']!.add(ChatLine.message(
        sender: '두리', text: '안녕', mine: false, isMention: false, at: said));
    // 끊겼다 돌아오면 안내가 더 쌓인다
    state.handleEvent(const SystemNotice('#pdlab', '연결이 끊겼습니다'));
    state.handleEvent(const ChannelJoined('#pdlab', '입장'));

    final since = await askedSince(state, '#pdlab');
    expect(since, closeTo(said.millisecondsSinceEpoch / 1000, 0.01));
  });

  test('받아온 줄이 화면에 올라간다', () async {
    final state = joined('#pdlab');
    final logs = FakeLogs()
      ..answer = [
        {'ts': 1.0, 'sender': '두리', 'text': '어제 한 말'},
        {'ts': 2.0, 'sender': '나', 'text': '내가 한 말'},
      ];
    state.logsForTest = logs;
    await state.fetchMissed('#pdlab');

    final texts = state.lines['#pdlab']!.map((l) => l.text).toList();
    expect(texts.contains('어제 한 말'), isTrue, reason: texts.toString());
    expect(texts.contains('내가 한 말'), isTrue);
    final mine = state.lines['#pdlab']!.firstWhere((l) => l.text == '내가 한 말');
    expect(mine.mine, isTrue, reason: '내가 한 말은 내 것으로 보여야 한다');
  });

  // R-02(12-15): 새 서버는 seen·own 을 준다. 한 곳만 올리고 본인 확인도 없는 줄은
  // 그 사람이 한 말처럼 그리지 않는다
  test('확인 안 된 밀린 줄은 남의 말처럼 안 그린다', () async {
    final state = joined('#pdlab');
    final who = relay.whoId('irc', 'home.pdlab.kr', 6697, '두리');
    final logs = FakeLogs()
      ..answer = [
        {'ts': 1.0, 'sender': '두리', 'text': '꾸민 말', 'seen': 1, 'own': false},
        {'ts': 2.0, 'sender': '두리', 'text': '여럿이 본 말', 'seen': 2, 'own': false},
        {'ts': 3.0, 'sender': '두리', 'text': '본인이 올린 말', 'seen': 1, 'own': true, 'who': who},
        {'ts': 4.0, 'sender': '몽키', 'text': '남의 자리 빌린 말', 'seen': 1, 'own': true, 'who': who},
      ];
    state.logsForTest = logs;
    await state.fetchMissed('#pdlab');

    final got = state.lines['#pdlab']!;
    ChatLine find(String part) => got.firstWhere((l) => l.text.contains(part));
    expect(find('꾸민 말').isSystem, isTrue);
    expect(find('꾸민 말').text, contains('확인 안 됨'));
    expect(find('여럿이 본 말').isSystem, isFalse);
    expect(find('본인이 올린 말').isSystem, isFalse);
    expect(find('남의 자리 빌린 말').isSystem, isTrue);
  });

  // G01(12-15): IRC 귓속말은 지금 보는 채널에 뜨지만 채널 기록으로 올리면 안 된다
  test('귓속말은 채널 기록에 안 올린다', () {
    final state = joined('#pdlab');
    final logs = RecordingLogs();
    state.logsForTest = logs;
    state.handleEvent(const MessageReceived(
        channel: '#pdlab', sender: '두리 (귓속말)', text: '둘만 아는 말',
        mine: false, kind: 'whisper'));
    state.handleEvent(const MessageReceived(
        channel: '#pdlab', sender: '두리', text: '다 같이 듣는 말', mine: false));
    expect(logs.recorded, ['다 같이 듣는 말']);
  });

  // C-E01(12-16): 안 들어간 방 이름으로 온 줄은 그 방 기록으로 올리지 않는다
  test('안 들어간 방 말은 채널 기록에 안 올린다', () {
    final state = joined('#pdlab');
    final logs = RecordingLogs();
    state.logsForTest = logs;
    state.handleEvent(const MessageReceived(
        channel: '#남의방', sender: '두리', text: '안 들어간 방', mine: false));
    state.handleEvent(const MessageReceived(
        channel: '#pdlab', sender: '두리', text: '내 방 말', mine: false));
    expect(logs.recorded, ['내 방 말']);
  });

  test('옛 서버 줄(seen 칸 없음)은 예전처럼 그린다', () {
    final logs = FakeLogs();
    expect(logs.isVouched({'sender': '두리', 'text': 'a'}), isTrue);
  });

  test('열쇠 채널 조회와 게시에 같은 자리를 쓴다', () async {
    const host = 'chat.invalid';
    const channel = '#sample';
    final room = relay.roomId('irc', host, 6697, channel, 'fixture');
    final logs = ChatLogApi('irc', host, 6697,
        keyFor: (_) => 'fixture', identity: () => ('me', 'fixture'));
    final calls = <http.Request>[];
    await http.runWithClient(() async {
      await logs.missed(channel, 0);
      logs.record(channel, 'me', 'sample', 1, mine: true);
      await logs.flush();
    }, () => MockClient((request) async {
      calls.add(request);
      return http.Response('{"lines":[]}', 200);
    }));
    expect(calls.map((e) => e.method), ['GET', 'POST']);
    expect(calls.map((e) => e.url.pathSegments.last), [room, room]);
    expect(calls.last.headers['X-Chup-Token'], 'fixture');
    expect(calls.last.headers['X-Chup-Who'], relay.whoId('irc', host, 6697, 'me'));
  });

  // H-A05(12-16): 올릴 자리는 넣을 때 정한다. 모아 두는 사이 열쇠가 바뀌어도 앞 줄은 그때 자리로
  test('모아 두는 사이 열쇠가 바뀌어도 앞 줄은 그때 자리로 올린다', () async {
    const host = 'chat.invalid';
    var key = 'k1';
    final logs = ChatLogApi('irc', host, 6697, keyFor: (_) => key);
    final posted = <String, String>{};
    await http.runWithClient(() async {
      logs.record('#sample', 'a', '앞 말', 1);
      key = 'k2';
      logs.record('#sample', 'a', '뒷 말', 2);
      await logs.flush();
    }, () => MockClient((request) async {
      posted[request.url.pathSegments.last] = request.body;
      return http.Response('{}', 200);
    }));
    final k1 = relay.roomId('irc', host, 6697, '#sample', 'k1');
    final k2 = relay.roomId('irc', host, 6697, '#sample', 'k2');
    expect(posted.keys.toSet(), {k1, k2});
    expect(posted[k1], contains('앞 말'));
    expect(posted[k2], contains('뒷 말'));
  });

  // H-A14(12-16): 같은 채널에 새 요청이 나갔거나 채널을 나갔으면 늦게 온 옛 답은 버린다
  test('늦게 온 옛 답은 버리고 새 답만 그린다', () async {
    final state = joined('#pdlab');
    final slow = Completer<List<Map<String, Object?>>>();
    state.logsForTest = GatedLogs([
      slow.future,
      Future.value([{'ts': 5.0, 'sender': '두리', 'text': '새 답'}]),
    ]);
    final first = state.fetchMissed('#pdlab');
    await state.fetchMissed('#pdlab');
    slow.complete([{'ts': 4.0, 'sender': '두리', 'text': '옛 답'}]);
    await first;
    final texts = state.lines['#pdlab']!.map((l) => l.text).toList();
    expect(texts, contains('새 답'));
    expect(texts, isNot(contains('옛 답')));
  });

  test('나간 채널에 늦게 온 답은 그리지 않는다', () async {
    final state = joined('#pdlab');
    final slow = Completer<List<Map<String, Object?>>>();
    state.logsForTest = GatedLogs([slow.future]);
    final pending = state.fetchMissed('#pdlab');
    state.handleEvent(const ChannelLeft('#pdlab'));
    slow.complete([{'ts': 4.0, 'sender': '두리', 'text': '나간 뒤 답'}]);
    await pending;
    expect(state.lines['#pdlab'], isNull);
  });

  test('받아온 것이 없으면 화면을 건드리지 않는다', () async {
    final state = joined('#pdlab');
    final before = state.lines['#pdlab']!.length;
    state.logsForTest = FakeLogs();
    await state.fetchMissed('#pdlab');
    expect(state.lines['#pdlab']!.length, before,
        reason: '"0줄 받아왔다" 같은 안내가 쌓이면 지저분하다');
  });
}

// 시험이 운영 서버(pdlab.kr)에 붙지 못하게 막는 울타리.
//
// `flutter test` 는 이 파일을 시험 파일마다 먼저 돌린다. 12-15 에 live 시험이
// 실수로 운영 서버에 붙은 일이 있어서, live 가 아닌 실행에서는 **pdlab.kr 와
// 그 아래 주소로 가는 HTTP·WebSocket 요청을 죽은 길(127.0.0.1:9)로 돌린다.**
//
// live 시험은 `--dart-define=CHUPCHAT_LIVE=true` 와 `--tags live` 를 함께 줄 때만
// 돈다. 그때는 이 울타리도 꺼진다.
import 'dart:async';
import 'dart:io';

const bool _live = bool.fromEnvironment('CHUPCHAT_LIVE');

bool _blocked(String host) {
  final h = host.toLowerCase().replaceAll(RegExp(r'\.$'), '');
  return h == 'pdlab.kr' || h.endsWith('.pdlab.kr');
}

class _OfflineGuard extends HttpOverrides {
  @override
  HttpClient createHttpClient(SecurityContext? context) {
    final client = super.createHttpClient(context);
    client.findProxy = (uri) {
      if (_blocked(uri.host)) {
        stderr.writeln('[offline-guard] 막음: ${uri.scheme}://${uri.host}');
        return 'PROXY 127.0.0.1:9';
      }
      return 'DIRECT';
    };
    return client;
  }
}

Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  if (!_live) HttpOverrides.global = _OfflineGuard();
  await testMain();
}

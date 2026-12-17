/// 로그인 화면 - 위에 로고, 아래에 버전.
///
/// **들어가기는 소켓이 붙는 것으로 끝나지 않는다.** IRC 는 서버가 001 을 보내줘야
/// '등록된 사용자'가 된다. 그 전에 채팅 화면으로 넘어가면, 채널 입장을 눌러도 서버가
/// 조용히 무시해서 "눌렀는데 아무 일도 안 일어남"이 된다. 그래서 로그인이 끝난 뒤에만
/// 넘어간다(app_state.dart 의 connect 가 거기까지 기다린다).
library;

import 'package:flutter/material.dart';
import 'package:package_info_plus/package_info_plus.dart';

import '../app_state.dart';
import '../core/availability.dart';
import '../core/chat_port.dart';
import '../core/irc_protocol.dart';
import '../core/server_session.dart' show accountProblem;
import '../login_store.dart';
import 'signup_page.dart';
import '../net/irc_client.dart';
import '../net/trusted_certs.dart' as certs;
import 'splash_page.dart' show developer;

/// 「암호화해서 연결」 아래 설명 - 끄면 비밀번호·채널 비밀번호를 안 보낸다(A-015 1번·A-016 8번)
const String secureSwitchHelp = '보통 6697 포트 · 끄면 비밀번호와 채널 비밀번호는 보내지 않아요';

/// 「이름 기억하기」 아래 설명 - 끄면 이 폰에 남긴 이름과 방 목록을 지운다(A-016 10번)
const String rememberHelp = '끄면 들어갈 때 이 폰에 남긴 이름과 들어갔던 방 목록을 지워요';

class LoginPage extends StatefulWidget {
  const LoginPage({super.key, required this.state, required this.onDone});

  final AppState state;
  final VoidCallback onDone;

  @override
  State<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends State<LoginPage>
    with SingleTickerProviderStateMixin {
  /// 상단 탭. **두 개뿐이고 순서가 고정이다** - 아래 _kindAt 과 짝이다
  late final TabController _tabs = TabController(length: 2, vsync: this)
    ..addListener(_onTabChanged);

  static ChatKind _kindAt(int index) =>
      index == 0 ? ChatKind.server : ChatKind.irc;

  static int _indexOf(ChatKind kind) => kind == ChatKind.server ? 0 : 1;

  void _onTabChanged() {
    // 손가락을 떼기 전(indexIsChanging)에도 불린다 - 끝난 뒤에만 본다
    if (_tabs.indexIsChanging) return;
    final picked = _kindAt(_tabs.index);
    if (!kindEnabled(picked)) {
      // 막아둔 쪽이다 - 보이기만 하고 못 고른다. 되돌리고 **왜인지 말한다**
      _tabs.index = _indexOf(_kind);
      setState(() => widget.state.statusText = kindBlockedText);
      return;
    }
    if (picked != _kind) _switchKind(picked);
  }

  /// 탭을 누른 바로 그때 막는다(넘어가는 움직임이 보이지 않게).
  /// 위의 듣는 쪽은 다른 길(밀어서 넘기기 등)로 왔을 때를 잡는다
  void _onTabTapped(int index) {
    if (kindEnabled(_kindAt(index))) return;
    _tabs.index = _indexOf(_kind);
    setState(() => widget.state.statusText = kindBlockedText);
  }

  // 주소·포트는 **비워서 시작한다.** 채워지는 것은 이 기기에 저장해둔 것뿐이다
  // (지난번 접속). PC 도 같다 - 미리 박아두면 다른 서버를 쓰는 사람이 매번 지운다
  final _host = TextEditingController();
  final _port = TextEditingController();
  final _nick = TextEditingController();
  final _password = TextEditingController();
  bool _secure = true;
  bool _busy = false;

  /// IRC 로 갈까 서버 채팅으로 갈까. **앞단계**다 - 이 고름에 따라 아래 칸이 바뀐다
  ChatKind _kind = ChatKind.irc;


  /// 기억해둔 이름이 있으면 **알아서 들어간다.** 폰에서 글자 치는 것은 번거로워서,
  /// 켤 때마다 이름을 다시 받으면 그것만으로 안 쓰게 된다
  bool _ready = false;

  /// 버전은 **앱이 스스로 읽는다.** 화면에 숫자를 적어두면 올릴 때마다 여기도 고쳐야
  /// 하고, 한 번만 빠뜨려도 엉뚱한 버전이 표시된다
  String _version = '';

  @override
  void initState() {
    super.initState();
    PackageInfo.fromPlatform().then((info) {
      if (mounted) setState(() => _version = info.version);
    });
    _restore();
  }

  /// 지난번 접속을 되살린다. 자동이 켜져 있으면 그대로 들어간다.
  ///
  /// **어느 쪽이었는지를 먼저 읽는다.** 설정이 쪽마다 따로라서, 쪽을 모르면 어느
  /// 칸을 채워야 할지도 모른다
  Future<void> _restore() async {
    final lastKind = await loadLastKind();
    // 지난번 쪽이 지금 막혀 있으면 IRC 로 연다. 그쪽 기억은 지우지 않는다(되살릴 때 쓴다)
    final kind = kindEnabled(lastKind) ? lastKind : ChatKind.irc;
    final last = await loadLastLogin(kind);
    if (!mounted) return;
    setState(() {
      _kind = kind;
      _tabs.index = _indexOf(kind);
      _fill(last);
      _ready = true;
    });
    // 방금 로그아웃하고 온 것이면 알아서 들어가지 않는다(A-017)
    if (last.canAuto && !widget.state.autoLoginHeld) await _connect();
  }

  /// 기억해둔 값을 칸에 넣는다.
  void _fill(LastLogin last) {
    _host.text = last.host;
    // 0 은 "안 적힘"이다 - 칸에 0 을 보여주면 그게 포트인 줄 안다
    _port.text = last.port > 0 ? '${last.port}' : '';
    _nick.text = last.nick;
    _secure = last.secure;
    widget.state.rememberLogin = last.remember;
    widget.state.autoLogin = last.auto;
  }

  /// 쪽을 바꿨다 - **그쪽이 기억해둔 것으로 갈아 끼운다.**
  ///
  /// 칸을 그대로 두면 IRC 닉네임이 서버 채팅 아이디 칸에 남아 있게 되고, 그걸
  /// 그대로 보내면 로그인이 실패한다. 설정을 나눠둔 뜻이 여기서 드러난다
  Future<void> _switchKind(ChatKind kind) async {
    if (kind == _kind) return;
    final last = await loadLastLogin(kind);
    if (!mounted) return;
    setState(() {
      _kind = kind;
      _password.clear();
      _fill(last);
      widget.state.statusText = '';
    });
  }

  @override
  void dispose() {
    _tabs.dispose();
    _host.dispose();
    _port.dispose();
    _nick.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _connect() async {
    // 붙는 중에 Enter·버튼이 또 들어오면 접속이 겹친다(G-15). 지난 설정을 다 읽기 전에도
    // 받지 않는다 - 읽기가 끝나면 칸을 덮어쓰고 자동 접속까지 할 수 있다
    if (_busy || !_ready) return;
    final nick = _nick.text.trim();
    // 서버가 거절할 것을 **보내기 전에** 막는다. IRC 는 그냥 보내면 서버가 432 로
    // 막고, 앱은 그걸 "사용 중"으로 보고 _ 를 붙여 다시 시도하다 조용히 포기한다.
    // 규칙이 쪽마다 다르므로 묻는 곳도 다르다(한쪽 규칙을 양쪽에 쓰면 안 된다)
    final problem = _kind == ChatKind.server
        ? accountProblem(nick, _password.text)
        : nickProblem(nick);
    if (problem.isNotEmpty) {
      setState(() => widget.state.statusText = problem);
      return;
    }
    setState(() => _busy = true);

    final host = _host.text.trim();
    final port = int.tryParse(_port.text.trim()) ?? 0;
    // **몰래 기본값을 쓰지 않는다.** 비어 있으면 채우라고 말한다(서버 채팅은 주소를
    // 안 받으므로 IRC 일 때만 본다)
    if (_kind == ChatKind.irc && (host.isEmpty || port <= 0)) {
      setState(() {
        _busy = false;
        widget.state.statusText = '서버 주소와 포트를 입력해 주세요.';
      });
      return;
    }
    // 참여자 목록에 춥채팅 배지와 폰 표시를 띄우려면 우리 버전을 알려줘야 한다
    final info = await PackageInfo.fromPlatform();

    var ok = await _tryConnect(host, port, nick, info.version);

    // 처음 보는 인증서라 못 붙은 경우 - 지문을 보여주고 한 번만 묻는다.
    // **서버 채팅에는 이 길이 없다**(정식 인증서라 물어볼 것이 없다 - 늘 빈 값)
    if (!ok && widget.state.pendingFingerprint.isNotEmpty && mounted) {
      final agreed = await _askTrust(host, port,
          fingerprint: widget.state.pendingFingerprint,
          previous: widget.state.previousFingerprint,
          reason: widget.state.certReason);
      if (agreed) {
        await certs.trust(host, port, widget.state.pendingFingerprint);
        ok = await _tryConnect(host, port, nick, info.version);
      } else if (mounted) {
        setState(() => widget.state.statusText = '보안 접속을 취소했습니다.');
      }
    }

    if (!mounted) return;
    setState(() => _busy = false);
    if (ok) widget.onDone();
  }

  /// 가입 화면을 띄운다. 만들고 들어왔으면 그대로 채팅으로 넘어간다.
  Future<void> _openSignup() async {
    final made = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => SignupPage(state: widget.state)),
    );
    if (made == true && mounted) widget.onDone();
  }

  Future<bool> _tryConnect(String host, int port, String nick, String version) {
    return widget.state.connect(
      kind: _kind,
      host: host,
      port: port,
      nick: nick,
      password: _password.text,
      secure: _secure,
      appVersion: version,
    );
  }

  /// 자체 서명 인증서를 만났을 때 - 지문을 보여주고 한 번만 묻는다.
  ///
  /// 개인이 돌리는 서버는 대개 이렇다. 무조건 막으면 못 붙고, 무조건 넘기면 가짜
  /// 서버를 구분할 수 없다. 그래서 사람이 한 번 보고 정하고, 그 뒤로는 기억한다.
  Future<bool> _askTrust(String host, int port,
      {required String fingerprint,
      required String previous,
      required String reason}) async {
    final answer = await showDialog<bool>(
      context: context,
      builder: (ctx) => TrustDialog(
        host: host,
        port: port,
        fingerprint: fingerprint,
        previous: previous,
        reason: reason,
      ),
    );
    return answer ?? false;
  }

  @override
  Widget build(BuildContext context) {
    final state = widget.state;
    final failed = state.link == LinkState.failed;
    final server = _kind == ChatKind.server;
    return Scaffold(
      body: SafeArea(
        child: Column(
          children: [
            // **어디로 갈까가 먼저다.** 고른 쪽에 따라 아래 칸이 바뀐다 - IRC 는
            // 주소를 적어야 하고, 서버 채팅은 적을 것이 없다.
            // 접속하는 동안에는 못 바꾼다(바꾸면 지금 붙는 중인 쪽과 어긋난다)
            IgnorePointer(
              ignoring: _busy,
              child: TabBar(
                controller: _tabs,
                onTap: _onTabTapped,
                // 막아둔 쪽도 **보이기는 한다**(흐리게). 빼버리면 "없어졌나" 한다
                tabs: [
                  for (final kind in [ChatKind.server, ChatKind.irc])
                    Tab(
                      child: Text(
                        kind.label,
                        style: kindEnabled(kind)
                            ? null
                            : TextStyle(color: Theme.of(context).disabledColor),
                      ),
                    ),
                ],
              ),
            ),
            Expanded(
              child: Center(
                // 폴드를 펴면 화면이 넓어지는데 입력칸이 끝까지 늘어나면 보기 나쁘다.
                // 폼은 읽기 좋은 폭에서 멈춘다
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 420),
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(20, 20, 20, 8),
                    shrinkWrap: true,
                    children: [
                      Center(
                        child: Image.asset('assets/logo.png',
                            width: 92,
                            height: 92,
                            filterQuality: FilterQuality.medium),
                      ),
                      const SizedBox(height: 10),
                      Center(
                        // 로고 바로 아래는 "이게 무슨 앱이고 몇 버전인가" 자리다.
                        // 버전을 아직 못 읽었으면 이름만 - 빈 줄이 깜빡이지 않게
                        child: Text(
                          _version.isEmpty ? '춥채팅' : '춥채팅 v$_version',
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                      const SizedBox(height: 18),
                      Text(
                        server
                            ? '한글 이름·긴 글·큰 아이콘이 되고, 지난 대화가 들어갈 때 같이 옵니다.'
                            : '아무 IRC 서버에나 붙을 수 있습니다. 한글 이름은 서버가 거절합니다.',
                        style: Theme.of(context).textTheme.bodySmall?.copyWith(
                              color:
                                  Theme.of(context).colorScheme.onSurfaceVariant,
                            ),
                      ),
                      const SizedBox(height: 16),
                      TextField(
                        controller: _nick,
                        // 기억해둔 이름이 있으면 자판을 올리지 않는다 - 알아서
                        // 들어가는 중에 자판이 올라왔다 내려가면 어지럽다
                        autofocus: _ready && _nick.text.isEmpty,
                        decoration: InputDecoration(
                          labelText: server ? '아이디' : '쓸 이름',
                          helperText: server
                              ? '로그인에 쓰는 아이디입니다 (영문·숫자 2~24자)'
                              : '채팅방에서 보이는 이름입니다 (영문·숫자만)',
                        ),
                        onSubmitted: (_) => _connect(),
                      ),
                      // 주소·포트·암호화는 **IRC 에만 있다.** 서버 채팅은 우리 서버
                      // 하나뿐이라 적을 것이 없다(잘못 적어 "왜 안 되지"가 될 여지도 없다)
                      if (!server) ...[
                        const SizedBox(height: 12),
                        TextField(
                          controller: _host,
                          decoration: const InputDecoration(labelText: '서버 주소'),
                        ),
                        const SizedBox(height: 12),
                        TextField(
                          controller: _port,
                          keyboardType: TextInputType.number,
                          decoration: const InputDecoration(labelText: '포트'),
                        ),
                      ],
                      const SizedBox(height: 12),
                      TextField(
                        controller: _password,
                        obscureText: true,
                        decoration: InputDecoration(
                          labelText: server ? '비밀번호' : '비밀번호 (없으면 비워두세요)',
                          // 기기에 안 남기므로 켤 때마다 받아야 한다
                          helperText: server
                              ? '기기에 저장하지 않습니다 - 켤 때마다 입력해 주세요'
                              : null,
                        ),
                        onSubmitted: (_) => _connect(),
                      ),

                      if (!server)
                        SwitchListTile(
                          contentPadding: EdgeInsets.zero,
                          value: _secure,
                          onChanged: (v) => setState(() => _secure = v),
                          title: const Text('암호화해서 연결'),
                          // 끄면 무엇이 안 되는지를 미리 알린다(A-015 1번·A-016 8번)
                          subtitle: const Text(secureSwitchHelp),
                        ),
                      // 폰에서 글자 치는 것은 번거롭다. 기본은 기억하는 쪽이고,
                      // 끄면 적어둔 이름을 지운다
                      CheckboxListTile(
                        contentPadding: EdgeInsets.zero,
                        controlAffinity: ListTileControlAffinity.leading,
                        dense: true,
                        value: widget.state.rememberLogin,
                        onChanged: (on) => setState(() {
                          widget.state.rememberLogin = on ?? true;
                          // 이름을 안 기억하면 알아서 들어갈 수도 없다
                          if (!widget.state.rememberLogin) {
                            widget.state.autoLogin = false;
                          }
                        }),
                        title: const Text('이름 기억하기'),
                        // 끄면 무엇이 지워지는지를 **끄기 전에** 보인다(A-016 10번)
                        subtitle: const Text(rememberHelp),
                      ),
                      // **서버 채팅은 알아서 들어갈 수 없다** - 비밀번호를 기기에
                      // 안 남기기 때문이다. 켜 둘 수 있게 보여주면 거짓말이 된다
                      if (!server)
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          dense: true,
                          value: widget.state.autoLogin,
                          onChanged: widget.state.rememberLogin
                              ? (on) => setState(
                                  () => widget.state.autoLogin = on ?? true)
                              : null,
                          title: const Text('켤 때 알아서 들어가기'),
                        ),
                      const SizedBox(height: 10),
                      FilledButton(
                        onPressed: _busy || !_ready ? null : _connect,
                        child: _busy
                            ? const SizedBox(
                                height: 18,
                                width: 18,
                                child: CircularProgressIndicator(strokeWidth: 2),
                              )
                            : const Text('들어가기'),
                      ),
                      // 가입은 한 번뿐이고 들어가기는 매번이다. 같은 칸에 체크 하나로
                      // 뜻을 바꾸면 지금 무엇을 하는 건지 알기 어렵다 - 따로 띄운다
                      if (server)
                        TextButton(
                          onPressed: _busy ? null : _openSignup,
                          child: const Text('계정이 없나요? 만들기'),
                        ),
                      if (state.statusText.isNotEmpty) ...[
                        const SizedBox(height: 14),
                        Text(
                          state.statusText,
                          style: TextStyle(
                            color: failed
                                ? Theme.of(context).colorScheme.error
                                : Theme.of(context).colorScheme.onSurfaceVariant,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ),
            // 버전은 로고 아래에 있으므로 여기서 또 적지 않는다 - 한 화면에 같은
            // 글자가 둘이면 어느 쪽을 봐야 할지 헷갈린다. 만든 사람만 남긴다
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Text(
                'made by $developer',
                style: Theme.of(context).textTheme.bodySmall?.copyWith(
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// 인증서를 믿을지 묻는 창(A-015 2번) - **새 지문, 예전 지문, 바뀐 이유**를 같이 보인다.
///
/// 예전에는 새 지문만 보여서, 달라진 경우에도 무엇과 달라졌는지 대조할 수 없었다.
/// 달라진 경우에는 「취소」가 큰 단추다(대충 누르면 안전한 쪽으로 가게).
class TrustDialog extends StatelessWidget {
  const TrustDialog({
    super.key,
    required this.host,
    required this.port,
    required this.fingerprint,
    required this.previous,
    required this.reason,
  });

  final String host;
  final int port;
  final String fingerprint;
  final String previous;
  final String reason;

  bool get changed => previous.isNotEmpty;

  @override
  Widget build(BuildContext context) {
    final label = Theme.of(context).textTheme.labelMedium;
    const mono = TextStyle(fontFamily: 'monospace', fontSize: 11);
    return AlertDialog(
      title: Text(changed ? '인증서가 달라졌습니다' : '처음 접속하는 서버입니다'),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(changed
                ? '$host:$port의 인증서가 예전과 다릅니다.\n'
                    '서버를 바꾼 것이 아니라면 누가 중간에 끼었을 수 있어 위험합니다.'
                : '$host:$port 서버의 인증서를 확인할 수 없습니다.\n'
                    '개인이 운영하는 서버는 대부분 자체 서명 인증서를 씁니다.'),
            if (reason.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text('이유: $reason'),
            ],
            const SizedBox(height: 12),
            Text('새 지문(SHA-256)', style: label),
            const SizedBox(height: 4),
            SelectableText(fingerprint, style: mono),
            if (changed) ...[
              const SizedBox(height: 8),
              Text('예전 지문', style: label),
              const SizedBox(height: 4),
              SelectableText(previous, style: mono),
            ],
            const SizedBox(height: 12),
            const Text('서버 관리자에게 받은 지문과 같을 때만 신뢰하세요.'),
          ],
        ),
      ),
      actions: changed
          ? [
              TextButton(
                  onPressed: () => Navigator.pop(context, true),
                  child: const Text('그래도 신뢰')),
              FilledButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text('취소')),
            ]
          : [
              TextButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text('취소')),
              FilledButton(
                  onPressed: () => Navigator.pop(context, true),
                  child: const Text('이 서버 신뢰')),
            ],
    );
  }
}

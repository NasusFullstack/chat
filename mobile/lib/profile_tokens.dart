/// 내 프로필을 고칠 수 있는 표 - **자리마다 하나, 폰에 남긴다**(A-016 6번, 12-16).
///
/// 처음 프로필을 올리면 중계 서버가 표를 하나 준다. 그 표가 있어야 다음에 내 자리
/// (`relay.whoId` - 쪽+서버+포트+이름)를 고칠 수 있다. 예전에는 메모리에만 들고 있어서
/// **앱을 껐다 켜면 표를 잃었고**, 그 뒤로는 서버가 403 으로 거절했다(「춥채팅 모바일」
/// 표시가 안 바뀌고, 남이 받는 지난 대화에서 내 말이 「(확인 안 됨)」). 풀 수 있는 길은
/// 관리자의 「프로필 표 되돌리기」뿐이었고, 풀어 줘도 앱을 껐다 켜면 다시 막혔다.
///
/// PC `gui/profile_sync.py` 의 `profile_tokens.json` 과 같은 일이다(자리 → 표).
///
/// - **자리 id 로 적는다.** 자리 id 는 해시라 이름·서버 주소가 그대로 남지 않는다
/// - 앱 전용 저장소(SharedPreferences)에 둔다. 비밀번호와 달리 이 표로 할 수 있는 일은
///   내 얼굴·「춥채팅 모바일」 표시를 고치는 것뿐이고, 잃으면 관리자가 풀어 줘야 한다
///   - 잃는 쪽의 손해가 훨씬 크다
/// - 「이름 기억하기」를 꺼도 **지우지 않는다**(그건 사람이 보는 이름·방 목록을 지우는
///   설정이다). 지우면 다음 접속부터 다시 403 이다
/// - 있는 값을 **못 읽으면 덮지 않는다**(PC C-C20 과 같다). 깨진 값은 옆 열쇠에 남긴다
library;

import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// 표를 적는 열쇠. 값은 `{"자리 id": "표"}` JSON 한 줄
const profileTokensKey = 'profile_tokens';

/// 읽지 못한 값을 남겨 두는 열쇠(덮어 버리면 다른 자리의 표까지 사라진다)
const profileTokensBrokenKey = 'profile_tokens_broken';

Map<String, String>? _decode(String raw) {
  try {
    final value = jsonDecode(raw);
    if (value is! Map) return null;
    return {
      for (final entry in value.entries)
        if (entry.key is String && entry.value is String && (entry.value as String).isNotEmpty)
          entry.key as String: entry.value as String,
    };
  } on FormatException {
    return null;
  }
}

/// 폰에 남긴 표 전부. 없거나 못 읽으면 빈 표.
Future<Map<String, String>> loadProfileTokens({SharedPreferences? store}) async {
  try {
    final prefs = store ?? await SharedPreferences.getInstance();
    final raw = prefs.getString(profileTokensKey);
    if (raw == null || raw.isEmpty) return {};
    return _decode(raw) ?? {};
  } on Object {
    return {};
  }
}

/// 자리 하나의 표를 적는다. 다른 자리의 표는 그대로 둔다.
///
/// 부르는 쪽은 **차례대로** 부를 것(CLAUDE.md 11-8) - 둘을 한꺼번에 던지면 늦게 끝난
/// 쪽이 먼저 적은 것을 덮을 수 있다. `AppState` 가 앞 쓰기에 이어 붙인다.
Future<void> saveProfileToken(String who, String token,
    {SharedPreferences? store}) async {
  if (who.isEmpty || token.isEmpty) return;
  try {
    final prefs = store ?? await SharedPreferences.getInstance();
    final raw = prefs.getString(profileTokensKey);
    var tokens = <String, String>{};
    if (raw != null && raw.isNotEmpty) {
      final read = _decode(raw);
      if (read == null) {
        // 깨진 값 - 옆에 남기고 새로 쓴다. 남기지 못하면 덮지 않는다
        if (!await prefs.setString(profileTokensBrokenKey, raw)) return;
      } else {
        tokens = read;
      }
    }
    if (tokens[who] == token) return;
    tokens[who] = token;
    await prefs.setString(profileTokensKey, jsonEncode(tokens));
  } on Object {
    // 지금 못 적으면 다음에 표를 다시 받을 때 적는다(서버는 같은 표를 다시 준다)
  }
}

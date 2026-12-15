"""보안 접속(TLS)이 기본이고, 자체 서명 인증서 서버에도 붙을 수 있는가.

무엇이 문제였나: 앱이 IRC 모드에서 **무조건 정식 CA 검증**을 요구해서, 개인이 돌리는
서버의 보안 포트에 아예 못 붙었다(실측: home.pdlab.kr:6697은 TLS 1.3이 열려 있는데
"The host name did not match any of the valid hosts for this certificate"로 끊겼다).
그래서 다들 평문(6667)으로 붙고 있었고, 비밀번호와 대화가 그대로 오갔다.

지금은 다른 IRC 클라이언트처럼 **한 번 묻고 기억한다**:
- 검증에 실패하면 지문을 보여주고 신뢰할지 묻는다
- 신뢰하면 그 지문을 적어두고 다음부터는 조용히 붙는다
- **지문이 바뀌면 다시 묻는다**(서버가 바뀌었거나 누가 중간에 낀 것이므로)
"""
import os as _os
import sys as _sys

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_REPO = _os.path.dirname(_HERE)

_os.environ["QT_QPA_PLATFORM"] = "offscreen"
_sys.path.insert(0, _REPO)

import io  # noqa: E402
import tempfile  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import login_prefs  # noqa: E402
import trusted_certs  # noqa: E402
import gui_client as g  # noqa: E402

checks = []


def check(name, ok, detail=""):
    checks.append((name, ok, detail))


# ---------- 1) 기본이 보안 접속인가 ----------
window = g.MainWindow()
page = window.login_page
check(f"기본으로 보안 접속을 켠다({page.ssl_checkbox.isChecked()})",
      page.ssl_checkbox.isChecked() is True, page.ssl_checkbox.isChecked())
# 포트는 **비어서 시작한다**(2026-10-08 사용자 요청 - 저장해둔 것만 채운다).
# 보안 접속을 켜둔 것만 기본으로 남긴다
check(f"포트는 비어서 시작한다({page.port_input.text()!r})",
      page.port_input.text() == "", page.port_input.text())

# ---------- 2) 예전에 평문으로 쓰던 사람도 옮겨준다 ----------
check("평문으로 저장된 접속은 보안 접속으로 올린다",
      login_prefs.upgrade_to_secure({"host": "home.pdlab.kr", "port": "6667", "ssl": False})
      == {"host": "home.pdlab.kr", "port": "6697", "ssl": True})
check("이미 보안 접속이면 그대로 둔다",
      login_prefs.upgrade_to_secure({"host": "h", "port": "6697", "ssl": True})
      == {"host": "h", "port": "6697", "ssl": True})
check("직접 넣은 포트는 건드리지 않는다",
      login_prefs.upgrade_to_secure({"host": "h", "port": "7777", "ssl": False})
      == {"host": "h", "port": "7777", "ssl": False})

# ---------- 3) 신뢰한 인증서를 기억하는가 ----------
trusted_certs.STORE_FILE = _os.path.join(tempfile.gettempdir(), "chup_trust_test.json")
if _os.path.exists(trusted_certs.STORE_FILE):
    _os.remove(trusted_certs.STORE_FILE)

check("처음에는 아는 인증서가 없다", trusted_certs.fingerprint_of("h", 6697) == "")
trusted_certs.trust("h", 6697, "abcdef123456")
check("신뢰하면 기억한다", trusted_certs.fingerprint_of("h", 6697) == "abcdef123456")
check("포트가 다르면 다른 서버로 본다", trusted_certs.fingerprint_of("h", 6667) == "")
check(f"사람이 눈으로 볼 수 있게 보여준다({trusted_certs.readable('abcdef123456')})",
      trusted_certs.readable("abcdef123456") == "AB:CD:EF:12:34:56")
trusted_certs.forget("h", 6697)
check("잊을 수도 있다", trusted_certs.fingerprint_of("h", 6697) == "")
if _os.path.exists(trusted_certs.STORE_FILE):
    _os.remove(trusted_certs.STORE_FILE)

# ---------- 4) 창이 물어볼 준비가 돼 있는가 ----------
check("소켓이 '확인할 수 없는 인증서'를 알릴 수 있다",
      hasattr(window.client, "certificate_untrusted"))
check("창이 그 신호를 받아 물어본다", hasattr(window, "_on_certificate_untrusted"))

asked = {}
import gui_client  # noqa: E402

real_question = gui_client.themed_question
gui_client.themed_question = lambda parent, title, text: (
    asked.update(title=title, text=text), False)[1]
NEW_FP = "ab" * 32
OLD_FP = "cd" * 32
window._on_certificate_untrusted("home.pdlab.kr", 6697, NEW_FP, "자체 서명 인증서")
gui_client.themed_question = real_question
# 무엇을 믿는지 대조할 수 있어야 한다(A-015 2번) - 새 지문과 이유를 보인다
message = asked.get("text", "")
check(f"어느 서버인지 알려준다({message.splitlines()[0] if message else ''})",
      "home.pdlab.kr:6697" in message, message)
check("이유를 보인다", "이유: 자체 서명 인증서" in message, message)
check("새 지문을 사람이 대조할 수 있게 보인다",
      "새 지문(SHA-256)" in message and "AB:AB:AB" in message, message)
check("처음 보는 서버면 예전 지문 칸은 없다", "예전 지문" not in message, message)
check("지문 한 줄이 창 밖으로 안 나간다(16바이트씩)",
      max(len(x) for x in message.splitlines()) <= 60, message)
check("무엇을 묻는지가 분명하다", "신뢰할까요?" in message, message)
check("거절하면 신뢰 목록에 남지 않는다",
      trusted_certs.fingerprint_of("home.pdlab.kr", 6697) == "")

# 바뀐 지문: 새 지문·예전 지문·이유를 같이 보인다
trusted_certs.trust("home.pdlab.kr", 6697, OLD_FP)
asked.clear()
gui_client.themed_question = lambda parent, title, text: (
    asked.update(title=title, text=text), False)[1]
window._on_certificate_untrusted("home.pdlab.kr", 6697, NEW_FP, "예전에 확인한 인증서와 다릅니다")
gui_client.themed_question = real_question
message = asked.get("text", "")
check("바뀌었다고 분명히 말한다", "예전과 달라졌습니다" in message, message)
check("새 지문과 예전 지문을 둘 다 보인다",
      "새 지문" in message and "AB:AB" in message and "예전 지문" in message
      and "CD:CD" in message, message)
check("바뀐 이유를 보인다", "이유: 예전에 확인한 인증서와 다릅니다" in message, message)
check("거절하면 예전 지문이 그대로다",
      trusted_certs.fingerprint_of("home.pdlab.kr", 6697) == OLD_FP)
trusted_certs.forget("home.pdlab.kr", 6697)

# 지문을 못 읽었으면 묻지도 기억하지도 않는다
asked.clear()
gui_client.themed_question = lambda parent, title, text: (
    asked.update(title=title, text=text), True)[1]
window._on_certificate_untrusted("home.pdlab.kr", 6697, "", "자체 서명 인증서")
gui_client.themed_question = real_question
check("빈 지문이면 묻지 않는다", not asked, asked)
check("빈 지문은 기억하지 않는다", trusted_certs.fingerprint_of("home.pdlab.kr", 6697) == "")

# Qt 오류 원문 대신 사람 말
from PySide6.QtNetwork import QSslError as _QSslError  # noqa: E402
from gui.network import plain_ssl_reasons  # noqa: E402
_reasons = plain_ssl_reasons([_QSslError(_QSslError.SslError.SelfSignedCertificate),
                              _QSslError(_QSslError.SslError.HostNameMismatch),
                              _QSslError(_QSslError.SslError.SelfSignedCertificate)])
check(f"인증서 오류를 사람 말로 겹치지 않게({_reasons})",
      _reasons.count("자체 서명") == 1 and "이름이 접속한 주소와 다름" in _reasons, _reasons)

# ---------- 5) 보안 포트가 막힌 곳 대비 ----------
check("보안 접속이 막히면 평문으로 한 번 물러난다", hasattr(window, "_try_plain_fallback"))
# 비밀번호가 있으면 물러나지 않는다(R-01) - 내려가면 비밀번호가 그대로 보인 채 나간다
window._plain_fallback_tried = False
page.ssl_checkbox.setChecked(True)
page.port_input.setText(g.DEFAULT_SSL_PORT)
page.pw_input.setText("nickserv비번")
check("비밀번호가 화면에 있으면 물러나지 않는다", window._try_plain_fallback() is False)
check("물러나지 않았으니 보안 포트 그대로", page.port_input.text() == g.DEFAULT_SSL_PORT
      and page.ssl_checkbox.isChecked(), page.port_input.text())
page.pw_input.setText("")
window._pending_password = "기억해둔비번"
check("기억해 둔 비밀번호가 있어도 물러나지 않는다", window._try_plain_fallback() is False)
window._pending_password = ""

window._plain_fallback_tried = False
page.ssl_checkbox.setChecked(True)
page.port_input.setText(g.DEFAULT_SSL_PORT)
check("한 번은 물러난다", window._try_plain_fallback() is True)
check("물러난 뒤에는 평문 포트로 바뀐다", page.port_input.text() == g.DEFAULT_PLAIN_PORT,
      page.port_input.text())
check("두 번은 물러나지 않는다(무한 반복 방지)", window._try_plain_fallback() is False)


# ---------- 5-1) 믿기로 한 서버인데 인증서를 못 읽으면 잇지 않는다 (R-09·A04) ----------
from PySide6.QtNetwork import QSslCertificate  # noqa: E402

from gui.network import ChatClient  # noqa: E402

_probe = ChatClient()
_probe._trusted_fingerprint = "ab" * 32
_probe.peerCertificate = lambda: QSslCertificate()      # 빈 인증서
_failed = []
_probe.connection_failed.connect(_failed.append)
_untrusted = []
_probe.certificate_untrusted.connect(lambda *a: _untrusted.append(a))
_probe._on_encrypted()
check(f"인증서를 못 읽으면 실패로 알린다({_failed})", bool(_failed) and not _untrusted, _failed)


# ---------- 5-2) 줄 끝 없이 끝없이 오면 끊는다 / dict 아닌 JSON 은 버린다(A40) ----------
import gui.network as _netmod  # noqa: E402

_big = ChatClient()
_fails = []
_got_msgs = []
_big.connection_failed.connect(_fails.append)
_big.message_received.connect(_got_msgs.append)
_big._mode = "custom"
_big._buffer = b"x" * (_netmod.MAX_PENDING_LINE_BYTES + 1)
_big.readAll = lambda: b""
_big._on_ready_read()
check("줄 끝 없이 상한을 넘으면 끊고 알린다", _fails and _big._buffer == b"", _fails)
# H-A10(12-16): 앞에 정상 줄이 하나 섞여 있어도 뒤에 붙은 너무 긴 줄은 잡는다
_fails.clear()
_big._buffer = b'{"type": "ok"}\n' + b"x" * (_netmod.MAX_PENDING_LINE_BYTES + 1)
_big._on_ready_read()
check("정상 줄 뒤에 붙은 너무 긴 줄도 끊고 알린다", _fails and _big._buffer == b"", _fails)
_fails.clear()
_got_msgs.clear()
_big._buffer = b'[1, 2]\n"text"\n{"type": "ok"}\n'
_big._process_custom_buffer()
check("dict 아닌 JSON 줄은 버린다", _got_msgs == [{"type": "ok"}], _got_msgs)

# ---------- 6) 저장하는 비밀번호를 그대로 두지 않는가 ----------
import json  # noqa: E402

import secret_store  # noqa: E402

sealed = secret_store.protect("0990")
check(f"저장 형태가 원문과 다르다({sealed[:14]}...)", "0990" not in sealed, sealed[:30])
check("다시 읽으면 원래 비밀번호", secret_store.unprotect(sealed) == "0990")
check("예전에 그대로 저장된 값도 읽힌다", secret_store.unprotect("옛날비번") == "옛날비번")
check("빈 값은 그대로 둔다", secret_store.protect("") == "" and secret_store.unprotect("") == "")
check("한글 비밀번호도 오간다", secret_store.unprotect(secret_store.protect("비밀번호가")) == "비밀번호가")

work = tempfile.mkdtemp(prefix="chup_prefs_")
real_file = login_prefs.LOGIN_PREFS_FILE
login_prefs.LOGIN_PREFS_FILE = _os.path.join(work, "login_prefs.json")
try:
    login_prefs.save({"user_id": "Mong", "password": "0990", "auto_login": True})
    on_disk = io.open(login_prefs.LOGIN_PREFS_FILE, encoding="utf-8").read()
    check("파일에 비밀번호가 그대로 적히지 않는다", "0990" not in on_disk, on_disk[:80])
    check("앱이 읽을 때는 원래 비밀번호가 나온다",
          login_prefs.load().get("password") == "0990")

    # 6-1) 잠그지 못하면 비밀번호를 안 적고 자동 로그인을 끈다(A07)
    real_dpapi = secret_store._dpapi
    secret_store._dpapi = lambda text, encrypt: None
    try:
        check("잠그지 못하면 저장 형태는 빈 값", secret_store.protect("0990") == "")
        login_prefs.save({"user_id": "Mong", "password": "0990", "auto_login": True})
        on_disk = json.load(io.open(login_prefs.LOGIN_PREFS_FILE, encoding="utf-8"))
        check("잠그지 못하면 비밀번호를 파일에 안 적고 자동 로그인을 끈다",
              "password" not in on_disk and on_disk.get("auto_login") is False, on_disk)
        # 예전 앱이 잠가 둔 값을 이제 못 푼다(다른 PC로 옮긴 파일 등)
        json.dump({"user_id": "Mong", "password": "dpapi:AAAA", "auto_login": True},
                  io.open(login_prefs.LOGIN_PREFS_FILE, "w", encoding="utf-8"))
        loaded = login_prefs.load()
        check("못 푸는 비밀번호면 자동 로그인을 끈다",
              loaded.get("password") == "" and loaded.get("auto_login") is False, loaded)
    finally:
        secret_store._dpapi = real_dpapi
    json.dump({"user_id": "Mong", "password": "plain64:MDk5MA==", "auto_login": True},
              io.open(login_prefs.LOGIN_PREFS_FILE, "w", encoding="utf-8"))
    check("예전 plain64 값은 계속 읽힌다", login_prefs.load().get("password") == "0990")
finally:
    login_prefs.LOGIN_PREFS_FILE = real_file

print("=== 검증 결과 (보안 접속) ===")
all_ok = True
for name, ok, *detail in checks:
    extra = f"  <- {detail[0]}" if detail and detail[0] and not ok else ""
    print(f"[{'OK' if ok else 'FAIL'}] {name}{extra}")
    all_ok = all_ok and ok
print("\n전체 통과:", all_ok)
_sys.exit(0 if all_ok else 1)

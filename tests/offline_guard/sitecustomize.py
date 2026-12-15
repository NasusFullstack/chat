"""시험이 운영 서버(*.pdlab.kr)에 붙지 못하게 막는 울타리.

## 왜 있나
2026-12-15 점검 때 `flutter test` 한 번이 운영 jsserv 에 시험 계정·파일·기록을 남겼다.
PC 시험도 같은 길이 있다. 창(MainWindow)을 띄우는 시험은 접속하자마자 중계 서버에
프로필을 올리고 대화 기록을 올린다 - 시험 서버가 127.0.0.1 이어도 중계 서버 주소는
운영(relay.SERVER)이다. 시험 파일 하나하나에서 막는 것으로는 다음 시험이 또 샌다.

## 어떻게 쓰나
`tests/run_all.py` 가 CHUPCHAT_LIVE=1 이 **아닐 때** 이 폴더를 PYTHONPATH 맨 앞에 넣는다.
파이썬은 시작할 때 `sitecustomize` 를 스스로 불러오므로 시험 파일이 무엇을 import 하든
울타리가 먼저 선다.

## 무엇을 막나
- 파이썬 소켓(urllib, asyncio, ssl): `socket.getaddrinfo` 가 이름 풀기를 거절한다
- Qt 네트워크: QNetworkAccessManager 요청, QAbstractSocket/QSslSocket 접속,
  QWebSocket.open - 목적지를 127.0.0.1:9(아무도 안 듣는 곳)로 바꾼다. 앱 입장에서는
  "서버에 닿지 않음"과 같아서 원래의 실패 처리 길을 그대로 탄다
- 브라우저 열기(QDesktopServices.openUrl): 시험 중에는 어떤 주소도 열지 않는다

막은 것은 CHUPCHAT_GUARD_LOG 에 적힌 파일에 한 줄씩 남긴다(어느 시험이 붙으려 했는지).
"""
import importlib.abc
import os
import socket
import sys

# 막는 도메인. 울타리 자체를 검사할 때는 CHUPCHAT_GUARD_DOMAINS 로 가짜 도메인
# (예: guard-test.invalid)을 더해서, 운영 주소를 한 번도 부르지 않고 확인한다
_BLOCKED_DOMAINS = ("pdlab.kr",) + tuple(
    d.strip().lower() for d in os.environ.get("CHUPCHAT_GUARD_DOMAINS", "").split(",")
    if d.strip())
_DEAD_HTTP = "http://127.0.0.1:9/offline-guard"
_DEAD_WS = "ws://127.0.0.1:9/offline-guard"


def _blocked(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    name = str(host or "").strip().lower().rstrip(".")
    return any(name == d or name.endswith("." + d) for d in _BLOCKED_DOMAINS)


def _note(kind: str, target: str):
    path = os.environ.get("CHUPCHAT_GUARD_LOG")
    if not path:
        return
    script = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else "?"
    try:
        with open(path, "a", encoding="utf-8") as fp:
            fp.write(f"{script}\t{kind}\t{target}\n")
    except OSError:
        pass


# ---------------------------------------------------------------- 파이썬 소켓
_real_getaddrinfo = socket.getaddrinfo


def _guarded_getaddrinfo(host, *args, **kwargs):
    if _blocked(host):
        _note("socket", str(host))
        raise socket.gaierror(socket.EAI_NONAME, "offline guard: 운영 서버 접속을 막았습니다")
    return _real_getaddrinfo(host, *args, **kwargs)


socket.getaddrinfo = _guarded_getaddrinfo


# ---------------------------------------------------------------- Qt
def _patch_network(module):
    from PySide6.QtCore import QUrl

    manager = module.QNetworkAccessManager
    request_type = module.QNetworkRequest

    def wrap_request(name):
        original = getattr(manager, name)

        def guarded(self, request, *args, **kwargs):
            try:
                url = request.url()
            except Exception:  # noqa: BLE001
                url = None
            if url is not None and _blocked(url.host()):
                _note("qt-http", url.toString())
                request = request_type(request)
                request.setUrl(QUrl(_DEAD_HTTP))
            return original(self, request, *args, **kwargs)

        setattr(manager, name, guarded)

    for name in ("get", "post", "put", "head", "deleteResource", "sendCustomRequest"):
        if hasattr(manager, name):
            wrap_request(name)

    def wrap_connect(cls, name):
        original = cls.__dict__.get(name)
        if original is None:
            return

        def guarded(self, host, *args, **kwargs):
            if isinstance(host, str) and _blocked(host):
                _note("qt-socket", f"{host}:{args[0] if args else ''}")
                host = "127.0.0.1"
                args = (9,) + tuple(args[1:]) if args else (9,)
            return original(self, host, *args, **kwargs)

        setattr(cls, name, guarded)

    for cls in (module.QAbstractSocket, module.QTcpSocket, module.QSslSocket):
        wrap_connect(cls, "connectToHost")
    wrap_connect(module.QSslSocket, "connectToHostEncrypted")


def _patch_websockets(module):
    from PySide6.QtCore import QUrl

    socket_type = module.QWebSocket
    original = socket_type.open

    def guarded(self, target, *args, **kwargs):
        url = target if isinstance(target, QUrl) else getattr(target, "url", lambda: None)()
        if url is not None and _blocked(url.host()):
            _note("qt-ws", url.toString())
            target = QUrl(_DEAD_WS)
        return original(self, target, *args, **kwargs)

    socket_type.open = guarded


def _patch_gui(module):
    def no_browser(url, *args, **kwargs):
        try:
            text = url.toString()
        except Exception:  # noqa: BLE001
            text = str(url)
        _note("browser", text)
        return True

    module.QDesktopServices.openUrl = staticmethod(no_browser)


_TARGETS = {
    "PySide6.QtNetwork": _patch_network,
    "PySide6.QtWebSockets": _patch_websockets,
    "PySide6.QtGui": _patch_gui,
}


class _PatchingLoader(importlib.abc.Loader):
    def __init__(self, inner, patch):
        self._inner = inner
        self._patch = patch

    def create_module(self, spec):
        return self._inner.create_module(spec)

    def exec_module(self, module):
        self._inner.exec_module(module)
        try:
            self._patch(module)
        except Exception as error:  # noqa: BLE001
            # 울타리를 못 세운 채 시험을 계속하면 운영으로 샌다 - 멈춘다(H-A02, 12-16)
            _note("guard-error", type(error).__name__)
            raise SystemExit("Qt 시험 울타리 초기화 실패") from error


class _GuardFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        patch = _TARGETS.get(fullname)
        if patch is None:
            return None
        for finder in sys.meta_path:
            if finder is self:
                continue
            find = getattr(finder, "find_spec", None)
            if find is None:
                continue
            spec = find(fullname, path, target)
            if spec is not None:
                spec.loader = _PatchingLoader(spec.loader, patch)
                return spec
        return None


sys.meta_path.insert(0, _GuardFinder())
os.environ.setdefault("CHUPCHAT_OFFLINE_GUARD", "1")

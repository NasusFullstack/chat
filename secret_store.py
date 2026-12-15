"""저장하는 비밀번호를 그대로 두지 않는다.

예전에는 `login_prefs.json`에 비밀번호가 **글자 그대로** 들어 있었다. 파일을 열면 바로
보이고, 백업이나 화면 공유로도 새어나간다.

윈도우에는 이런 용도의 장치가 있다(DPAPI). **지금 로그인한 윈도우 사용자만** 풀 수 있게
잠가주므로, 파일을 통째로 복사해가도 다른 계정에서는 못 읽는다. 브라우저들이 저장된
비밀번호를 다루는 방식과 같다.

잠그지 못하면(다른 운영체제, DPAPI 실패) **저장하지 않는다**(빈 값). 예전에는 base64로
눈에만 안 띄게 바꿔 적었는데(`plain64:`), 그건 암호화가 아니라 사실상 평문이었다(A07).
예전에 그렇게 적힌 값은 계속 읽는다.
"""
import base64
import sys

DPAPI_PREFIX = "dpapi:"
WEAK_PREFIX = "plain64:"
IS_WINDOWS = sys.platform.startswith("win")


def _dpapi(text: str, encrypt: bool) -> bytes | None:
    """윈도우가 제공하는 보호 장치를 부른다. 못 쓰면 None."""
    if not IS_WINDOWS:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD),
                        ("pbData", ctypes.POINTER(ctypes.c_char))]

        source = text.encode("utf-8") if encrypt else base64.b64decode(text)
        buffer = ctypes.create_string_buffer(source, len(source))
        incoming = Blob(len(source), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
        outgoing = Blob()
        function = (ctypes.windll.crypt32.CryptProtectData if encrypt
                    else ctypes.windll.crypt32.CryptUnprotectData)
        ok = function(ctypes.byref(incoming), None, None, None, None, 0,
                      ctypes.byref(outgoing))
        if not ok:
            return None
        result = ctypes.string_at(outgoing.pbData, outgoing.cbData)
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)
        return result
    except Exception:  # noqa: BLE001 - 보호 장치가 없거나 막혀도 앱은 돌아야 한다
        return None


def protect(text: str) -> str:
    """저장할 형태로 바꾼다. 빈 값은 그대로 둔다."""
    if not text:
        return ""
    sealed = _dpapi(text, encrypt=True)
    if sealed is not None:
        return DPAPI_PREFIX + base64.b64encode(sealed).decode("ascii")
    return ""


def unprotect(stored: str) -> str:
    """저장된 값을 원래 글자로. 예전에 그대로 저장된 값도 읽어준다."""
    if not stored:
        return ""
    if stored.startswith(DPAPI_PREFIX):
        opened = _dpapi(stored[len(DPAPI_PREFIX):], encrypt=False)
        return opened.decode("utf-8", "replace") if opened else ""
    if stored.startswith(WEAK_PREFIX):
        try:
            return base64.b64decode(stored[len(WEAK_PREFIX):]).decode("utf-8", "replace")
        except (ValueError, UnicodeDecodeError):
            return ""
    # 예전 버전이 글자 그대로 저장해둔 값 - 다음 저장 때 보호된 형태로 바뀐다
    return stored

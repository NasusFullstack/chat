"""직접 확인하고 신뢰하기로 한 서버 인증서를 기억한다.

왜 필요한가: 개인이 운영하는 IRC 서버는 대개 **자체 서명 인증서**를 쓴다(정식 CA에서
받은 것이 아니다). 그러면 시스템은 "이 인증서를 믿을 수 없다"고 하고 접속이 막힌다.
실제로 home.pdlab.kr:6697이 그랬다 - 암호화(TLS 1.3)는 되는데 검증에서 끊겼다.

두 가지 나쁜 선택 대신 중간을 택한다.
- 검증을 아예 끄면: 누가 중간에서 가짜 서버 노릇을 해도 알 수 없다
- 검증을 고집하면: 그 서버에는 영영 못 붙는다

그래서 다른 IRC 클라이언트들이 하는 방식을 쓴다. **처음 한 번만 사람에게 묻고**, 사용자가
신뢰하기로 한 인증서의 지문을 적어둔다. 다음부터는 지문이 같으면 조용히 붙고, **지문이
바뀌면 다시 묻는다**(서버를 갈아탄 것일 수도, 누가 중간에 낀 것일 수도 있으므로).
"""
import json
import os

import app_paths

STORE_FILE = os.path.join(app_paths.data_dir(), "trusted_certs.json")


def _load() -> dict:
    if not os.path.exists(STORE_FILE):
        return {}
    try:
        with open(STORE_FILE, "r", encoding="utf-8") as fp:
            data = json.load(fp)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict):
    try:
        with open(STORE_FILE, "w", encoding="utf-8") as fp:
            json.dump(data, fp, ensure_ascii=False, indent=2)
    except OSError:
        pass


def key_for(host: str, port: int) -> str:
    return f"{(host or '').lower()}:{int(port or 0)}"


def fingerprint_of(host: str, port: int) -> str:
    """그 서버에 대해 사용자가 신뢰하기로 한 지문(없으면 빈 문자열)."""
    return str(_load().get(key_for(host, port), ""))


def trust(host: str, port: int, fingerprint: str):
    data = _load()
    data[key_for(host, port)] = fingerprint
    _save(data)


def forget(host: str, port: int):
    data = _load()
    data.pop(key_for(host, port), None)
    _save(data)


def readable(fingerprint: str) -> str:
    """사람이 눈으로 비교할 수 있게 두 글자씩 끊어서 보여준다."""
    clean = (fingerprint or "").replace(":", "").replace(" ", "").upper()
    return ":".join(clean[i:i + 2] for i in range(0, len(clean), 2))


def _two_lines(fingerprint: str) -> str:
    """32바이트 지문을 16바이트씩 두 줄로. 한 줄(95자)이면 창 밖으로 삐져나간다."""
    parts = readable(fingerprint).split(":")
    half = (len(parts) + 1) // 2
    return "\n".join(":".join(chunk) for chunk in (parts[:half], parts[half:]) if chunk)


def question_text(host: str, port: int, fingerprint: str, known: str, reason: str) -> str:
    """인증서를 믿을지 물을 때의 글(A-015 2번) - 새 지문, 예전 지문, 바뀐 이유를 같이 보인다.

    예전에는 "자체 서명입니다. 신뢰할까요?" 석 줄뿐이라 무엇을 믿는지 대조할 수가 없었다.
    지문이 바뀐 경우는 특히 짧게 넘기면 안 된다 - 누가 중간에 끼었을 수도 있다.
    """
    where = f"{host}:{port}"
    lines = []
    if known:
        lines += [f"{where}의 인증서가 예전과 달라졌습니다.",
                  "서버를 바꾼 것이 아니라면 누가 중간에 끼었을 수 있어 위험합니다."]
    else:
        lines += [f"{where} 서버의 인증서를 확인할 수 없습니다.",
                  "개인이 운영하는 서버는 대부분 자체 서명 인증서를 씁니다."]
    if reason:
        lines.append(f"이유: {reason}")
    lines += ["", "새 지문(SHA-256)", _two_lines(fingerprint)]
    if known:
        lines += ["예전 지문", _two_lines(known)]
    lines += ["", "서버 관리자에게 받은 지문과 같을 때만 「예」를 누르세요.",
              "그래도 신뢰할까요?" if known else "이 서버를 신뢰할까요?"]
    return "\n".join(lines)

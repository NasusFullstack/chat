"""채팅 기록 로컬 저장 (클라이언트 전용)
- 서버는 기록을 보관하지 않음 - 재접속/재입장 시 "이어서 보기" 용도로 각 클라이언트가 직접 저장
- GUI/CLI 클라이언트가 공용으로 사용
- 앱 자료 폴더(app_paths.data_dir)의 history.json에 저장
"""
import json
import os

import app_paths

MAX_MESSAGES_PER_CHANNEL = 200




HISTORY_FILE = os.path.join(app_paths.data_dir(), "history.json")


def _server_key(protocol: str, host: str, port: int) -> str:
    return f"{protocol}:{host}:{port}"


def _load_all() -> dict | None:
    """전부 읽는다. 없으면 빈 것, **읽을 수 없으면 None**(빈 것과 구분한다 - B25).

    예전에는 깨진 파일을 빈 것으로 읽고, 다음 한 줄을 적을 때 그 빈 것으로 파일을
    덮어써서 남아 있던 기록이 통째로 사라졌다."""
    if not os.path.exists(HISTORY_FILE):
        return {}
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError, RecursionError):
        return None
    if not isinstance(data, dict) or not all(
            isinstance(server, dict) and all(isinstance(rows, list) for rows in server.values())
            for server in data.values()):
        return None
    return data


def _set_aside_broken() -> None:
    """깨진 기록 파일은 지우지 않고 옆으로 치운다(나중에 손으로라도 살릴 수 있게)."""
    try:
        os.replace(HISTORY_FILE, HISTORY_FILE + ".broken")
    except OSError:
        pass


def _save_all(data: dict):
    # 임시 파일에 다 쓴 뒤 바꿔 끼운다 - 쓰는 도중 꺼져도 예전 파일이 남는다(S-24)
    temp = HISTORY_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp, HISTORY_FILE)


def load_history(protocol: str, host: str, port: int, channel: str) -> list[dict]:
    """[{"from": str, "text": str, "ts": float}, ...] 오래된 순. 없으면 빈 리스트."""
    data = _load_all() or {}
    server = data.get(_server_key(protocol, host, port), {})
    # 줄 모양이 이상한 것은 빼고 준다(손으로 고쳤거나 반쯤 깨진 파일)
    return [row for row in server.get(channel, [])
            if isinstance(row, dict) and isinstance(row.get("from"), str)
            and isinstance(row.get("text"), str)
            and isinstance(row.get("ts"), (int, float))][-MAX_MESSAGES_PER_CHANNEL:]


def append_message(protocol: str, host: str, port: int, channel: str,
                    sender: str, text: str, ts: float) -> None:
    data = _load_all()
    if data is None:
        _set_aside_broken()
        data = {}
    key = _server_key(protocol, host, port)
    server = data.setdefault(key, {})
    entries = server.setdefault(channel, [])
    entries.append({"from": sender, "text": text, "ts": ts})
    if len(entries) > MAX_MESSAGES_PER_CHANNEL:
        del entries[: len(entries) - MAX_MESSAGES_PER_CHANNEL]
    try:
        _save_all(data)
    except OSError:
        pass        # 기록을 못 남겨도 대화는 계속된다

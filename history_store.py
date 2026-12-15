"""채팅 기록 로컬 저장 (클라이언트 전용)
- 서버는 기록을 보관하지 않음 - 재접속/재입장 시 "이어서 보기" 용도로 각 클라이언트가 직접 저장
- GUI/CLI 클라이언트가 공용으로 사용
- 앱 자료 폴더(app_paths.data_dir)의 history.json에 저장
"""
import json
import os
import shutil

import app_paths

MAX_MESSAGES_PER_CHANNEL = 200




HISTORY_FILE = os.path.join(app_paths.data_dir(), "history.json")


def _server_key(protocol: str, host: str, port: int) -> str:
    return f"{protocol}:{host}:{port}"


def _load_all() -> dict | None:
    """전부 읽는다. 없으면 빈 것, **읽을 수 없으면 None**(빈 것과 구분한다 - B25).

    예전에는 깨진 파일을 빈 것으로 읽고, 다음 한 줄을 적을 때 그 빈 것으로 파일을
    덮어써서 남아 있던 기록이 통째로 사라졌다.

    **못 읽은 것(OSError - 다른 프로그램이 잡고 있음·권한)은 깨진 것이 아니다.** 그때는
    예외를 그대로 올린다 - 깨진 것으로 보고 새로 쓰면 멀쩡한 기록이 날아간다(H-A04, 12-16)."""
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or not all(
            isinstance(server, dict) and all(isinstance(rows, list) for rows in server.values())
            for server in data.values()):
        return None
    return data


def _set_aside_broken() -> None:
    """깨진 기록 파일을 옆에 **복사해** 둔다(나중에 손으로라도 살릴 수 있게).

    - 앞서 치운 .broken 이 있으면 덮지 않고 .broken.1, .broken.2 … 로 (두 번 깨져도 둘 다 남게)
    - 복사하다 실패하면 OSError 가 올라간다 - 부르는 쪽이 원본을 덮어쓰지 않고 멈춘다
    (예전에는 실패를 삼키고 새 기록으로 원본을 덮었다 - H-A04, 12-16)
    """
    destination = HISTORY_FILE + ".broken"
    index = 0
    while True:
        try:
            with open(destination, "xb") as backup:
                with open(HISTORY_FILE, "rb") as source:
                    shutil.copyfileobj(source, backup)
            return
        except FileExistsError:
            index += 1
            destination = HISTORY_FILE + f".broken.{index}"


def _save_all(data: dict):
    # 임시 파일에 다 쓴 뒤 바꿔 끼운다 - 쓰는 도중 꺼져도 예전 파일이 남는다(S-24)
    temp = HISTORY_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(temp, HISTORY_FILE)


def load_history(protocol: str, host: str, port: int, channel: str) -> list[dict]:
    """[{"from": str, "text": str, "ts": float}, ...] 오래된 순. 없으면 빈 리스트."""
    try:
        data = _load_all() or {}
    except OSError:
        return []           # 지금 못 읽는다 - 화면에는 빈 목록, 파일은 그대로
    server = data.get(_server_key(protocol, host, port), {})
    # 줄 모양이 이상한 것은 빼고 준다(손으로 고쳤거나 반쯤 깨진 파일)
    return [row for row in server.get(channel, [])
            if isinstance(row, dict) and isinstance(row.get("from"), str)
            and isinstance(row.get("text"), str)
            and isinstance(row.get("ts"), (int, float))][-MAX_MESSAGES_PER_CHANNEL:]


def append_message(protocol: str, host: str, port: int, channel: str,
                    sender: str, text: str, ts: float) -> None:
    try:
        data = _load_all()
        if data is None:
            _set_aside_broken()
            data = {}
    except OSError:
        return              # 못 읽었거나 치우지 못했다 - 원본을 덮지 않고 이번 한 줄만 버린다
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

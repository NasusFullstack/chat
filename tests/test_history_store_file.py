"""로컬 기록 파일(history.json)이 깨져 있어도 남은 기록을 덮어쓰지 않는가(B25).

예전에는 깨진 파일을 빈 것으로 읽고, 다음 한 줄을 적을 때 그 빈 것으로 덮어써서 남아
있던 기록이 통째로 사라졌다. 이제는 깨진 파일을 옆(.broken)으로 치우고 새로 시작한다.
"""
import os as _os
import sys as _sys
import tempfile

_HERE = _os.path.dirname(_os.path.abspath(__file__))
_sys.path.insert(0, _os.path.dirname(_HERE))

import history_store  # noqa: E402

checks = []


def check(name, ok, detail=""):
    checks.append((name, bool(ok), detail))


work = tempfile.mkdtemp(prefix="chup_hist_")
real = history_store.HISTORY_FILE
history_store.HISTORY_FILE = _os.path.join(work, "history.json")
try:
    path = history_store.HISTORY_FILE
    history_store.append_message("custom", "h", 1, "#a", "몽키", "첫 줄", 1.0)
    check("정상 파일은 그대로 읽힌다",
          [r["text"] for r in history_store.load_history("custom", "h", 1, "#a")] == ["첫 줄"])
    check("쓰고 나면 임시 파일이 안 남는다", not _os.path.exists(path + ".tmp"))

    broken = b'{"custom:h:1": {"#a": [{"from": "x", "text": "\xec\x98\xa4\xeb'   # 잘린 파일
    with open(path, "wb") as fp:
        fp.write(broken)
    check("깨진 파일이면 화면에는 빈 목록", history_store.load_history("custom", "h", 1, "#a") == [])
    history_store.append_message("custom", "h", 1, "#a", "두리", "새 줄", 2.0)
    with open(path + ".broken", "rb") as fp:
        kept = fp.read()
    check("깨진 파일은 지우지 않고 옆으로 치운다", kept == broken, kept[:40])
    check("새 기록은 새 파일에 이어 적는다",
          [r["text"] for r in history_store.load_history("custom", "h", 1, "#a")] == ["새 줄"])

    with open(path, "w", encoding="utf-8") as fp:
        fp.write('{"custom:h:1": {"#a": [{"from": "x", "text": "ok", "ts": 3}, 7, {"from": 1}]}}')
    check("모양이 이상한 줄은 빼고 준다",
          [r["text"] for r in history_store.load_history("custom", "h", 1, "#a")] == ["ok"])

    # ---- H-A04(12-16): 못 읽거나 못 치우면 원본을 덮지 않는다, 두 번 깨져도 둘 다 남긴다 ----
    good = '{"custom:h:1": {"#a": [{"from": "x", "text": "지켜야 할 줄", "ts": 3}]}}'
    with open(path, "w", encoding="utf-8") as fp:
        fp.write(good)
    import builtins  # noqa: E402
    _real_open = builtins.open

    def _locked_open(file, mode="r", *args, **kwargs):
        # 다른 프로그램이 잡고 있어 못 읽는 때(윈도 공유 위반)를 흉내 낸다
        if file == path and "r" in mode:
            raise PermissionError(13, "잠김")
        return _real_open(file, mode, *args, **kwargs)

    builtins.open = _locked_open
    try:
        check("못 읽을 때는 화면에 빈 목록(죽지 않는다)",
              history_store.load_history("custom", "h", 1, "#a") == [])
        history_store.append_message("custom", "h", 1, "#a", "두리", "끼어든 줄", 4.0)
    finally:
        builtins.open = _real_open
    with open(path, encoding="utf-8") as fp:
        check("못 읽었다고 깨진 것으로 보고 덮어쓰지 않는다", fp.read() == good)

    for name in list(_os.listdir(work)):
        if ".broken" in name:
            _os.remove(_os.path.join(work, name))
    first, second = b'{"first": ', b'{"second": '
    with open(path, "wb") as fp:
        fp.write(first)
    history_store.append_message("custom", "h", 1, "#a", "두리", "한 번 깨진 뒤", 5.0)
    with open(path, "wb") as fp:
        fp.write(second)
    history_store.append_message("custom", "h", 1, "#a", "두리", "두 번 깨진 뒤", 6.0)
    with open(path + ".broken", "rb") as fp:
        one = fp.read()
    with open(path + ".broken.1", "rb") as fp:
        two = fp.read()
    check("두 번 깨져도 앞서 치운 것을 덮지 않는다(.broken, .broken.1)",
          one == first and two == second, (one, two))

    with open(path, "wb") as fp:
        fp.write(b'{"third": ')
    _real_aside = history_store._set_aside_broken

    def _cannot_copy():
        raise OSError(28, "자리 없음")

    history_store._set_aside_broken = _cannot_copy
    try:
        history_store.append_message("custom", "h", 1, "#a", "두리", "못 치운 뒤", 7.0)
    finally:
        history_store._set_aside_broken = _real_aside
    with open(path, "rb") as fp:
        check("깨진 파일을 옆에 못 남기면 원본도 덮지 않는다", fp.read() == b'{"third": ')
finally:
    history_store.HISTORY_FILE = real

print("=== 검증 결과 (로컬 기록 파일) ===")
all_ok = True
for name, ok, detail in checks:
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f"  <- {detail}" if detail and not ok else ""))
    all_ok = all_ok and ok
print("\n전체 통과:", all_ok)
_sys.exit(0 if all_ok else 1)

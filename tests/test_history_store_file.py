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
finally:
    history_store.HISTORY_FILE = real

print("=== 검증 결과 (로컬 기록 파일) ===")
all_ok = True
for name, ok, detail in checks:
    print(f"[{'OK' if ok else 'FAIL'}] {name}" + (f"  <- {detail}" if detail and not ok else ""))
    all_ok = all_ok and ok
print("\n전체 통과:", all_ok)
_sys.exit(0 if all_ok else 1)

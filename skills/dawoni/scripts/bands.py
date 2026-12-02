# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""시험 양식(layout.json)의 점수 칸(band) 목록을 보인다. AI 없음.

사용: uv run bands.py <layout.json | 작업 폴더>     (작업 폴더면 dawoni/layout.json)
출력: 줄마다 `band  문항  답안 칸 수`, 그리고 같은 내용의 JSON(-o)은 [{"band","item","answers"}].
루브릭 만들 때 시험지의 소문항과 답안지의 점수 칸을 잇는 데 쓴다 — 칸의 좌표는 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def bands_of(layout):
    return [{"band": b["id"], "item": b.get("item"), "answers": len(b.get("answers", []))}
            for b in layout["answer"]["bands"]]


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("src", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    a = ap.parse_args(argv)
    p = a.src / "dawoni" / "layout.json" if a.src.is_dir() else a.src
    if not p.exists():
        raise SystemExit(f"양식 파일이 없습니다: {p} (답안지에서 template.py로 먼저 양식을 만듭니다)")
    rows = bands_of(json.loads(p.read_text(encoding="utf-8")))
    for r in rows:
        print(f"{r['band']}\t문항 {r['item']}\t답안 칸 {r['answers']}")
    print(f"점수 칸 {len(rows)}개, 답안 칸 {sum(r['answers'] for r in rows)}개")
    if a.out:
        a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

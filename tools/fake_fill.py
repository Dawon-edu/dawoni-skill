# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""AI 없이 스크립트만 끝까지 — make_fake_exam.py로 만든 가짜 시험 폴더에서 AI가 할 일(루브릭·이름·판독·채점)을
가짜 답으로 채우며 dawoni.py prepare → read-prep → grade-prep → finish를 차례로 돌린다.
새 PC(Windows)에서 "스크립트·글꼴·엑셀이 되는가"를 AI·사용량과 떼어 확인할 때 쓴다. 실제 시험에는 쓰지 않는다.

    uv run tools/fake_fill.py "<시험 폴더>"

결과: <시험 폴더>/채점 답안지/*.pdf · <시험 이름>.xlsx (점수는 가짜, 몇 칸은 일부러 '검토 필요').
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAWONI = ROOT / "skills" / "dawoni" / "scripts" / "dawoni.py"
sys.path.insert(0, str(DAWONI.parent))
from dawoni import find_uv  # noqa: E402


def run(exam: Path, *args: str) -> None:
    print(f"\n$ dawoni.py {' '.join(args)}", flush=True)
    r = subprocess.run([find_uv(), "run", "--quiet", str(DAWONI), *args], cwd=exam)
    if r.returncode:
        sys.exit(f"[dawoni.py {args[0]} 실패 — 위의 글을 적어 주세요]")


def rj(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def wj(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    exam = Path(sys.argv[1]).resolve()
    d = exam / "dawoni"
    run(exam, "prepare", ".", "--organize")
    cls = rj(d / "classes.json")["classes"]
    names = rj(d / "roster" / "class_map.json").get("names", []) if (d / "roster" / "class_map.json").exists() else []
    unused = [n for n in names if n not in {c["id"] for c in cls}]
    maps = [f"{c['scans'][0]}={unused.pop(0)}" for c in cls if c.get("how", {}).get(c["scans"][0]) in ("모름", "파일 이름") and unused]
    if maps:   # AI가 할 일: 모르는 스캔을 남은 명단 반에 잇기
        run(exam, "prepare", ".", *sum((["--map", m] for m in maps), []))
        cls = rj(d / "classes.json")["classes"]

    # AI가 할 일 ①: exam.json · rubric.json (양식의 점수 칸 줄마다 한 칸, 2점)
    lay = rj(d / "layout.json")
    bands = lay["answer"]["bands"]
    items: dict[str, list] = {}
    for b in bands:
        items.setdefault(str(b["item"]), []).append({"id": b["id"], "label": b["id"], "points": 2, "band": b["id"]})
    wj(d / "exam.json", {"version": 1, "title": exam.name, "items": [{"id": k, "name": f"{k}번", "cells": v} for k, v in items.items()]})
    wj(d / "rubric.json", {"version": 1, "cells": {b["id"]: {
        "answer": "가짜 정답", "source": "해설지", "confirmed": True,
        "criteria": [{"id": "R1", "points": 1, "desc": "가짜 기준 하나", "accept": ["가짜"], "lost_reason": "기준 하나 빠짐"},
                     {"id": "R2", "points": 1, "desc": "가짜 기준 둘", "accept": ["가짜"], "lost_reason": "계산 실수"}]} for b in bands}, "asked": []})

    # AI가 할 일 ②: 이름 — 스캔 차례대로 명단 이름
    for c in cls:
        rows = []
        rp = d / "roster" / f"{c['id']}.csv"
        if rp.exists():
            with rp.open(encoding="utf-8-sig") as f:
                rows = [r for r in csv.reader(f)][1:]
        sj = rj(d / "pages" / c["id"] / "students.json")
        wj(d / "ask" / c["id"] / "names_result.json", {"items": [
            {"student": s["index"], "read": rows[i][1] if i < len(rows) else "?", "match": rows[i][1] if i < len(rows) else None,
             "candidates": [], "note": ""} for i, s in enumerate(sj["students"])]})
    run(exam, "read-prep", ".")

    # AI가 할 일 ③: 판독 (답안 칸마다 가짜 글)
    ans = [a["id"] for b in bands for a in b["answers"]]
    for bt in rj(d / "batches" / "read.json")["batches"]:
        for n in bt["students"]:
            wj(exam / bt["out"] / f"{n:03d}.json", {"cells": {a: {"text": "" if (n + i) % 7 == 0 else f"가짜 답 {i}", "uncertain": [], "by": "AI"}
                                                     for i, a in enumerate(ans)}})
    run(exam, "grade-prep", ".")

    # AI가 할 일 ④: 채점 (2점·1점 섞고, 몇 칸은 검토 필요)
    for bt in rj(d / "batches" / "grade.json")["batches"]:
        out = []
        for no in bt["students"]:
            for i, b in enumerate(bands):
                sc = 2 if (no + i) % 3 else 1
                # 기준 요소별 판단: R1은 늘 충족, R2는 점수 2면 (가끔) 애매-인정, 점수 1이면 (가끔) 애매-불인정, 아니면 충족·없음
                amb = (no + i) % 2
                r2 = ("애매-인정" if amb else "충족") if sc == 2 else ("애매-불인정" if amb else "없음")
                out.append({"student": no, "cell": b["id"], "score": sc, "reason": "" if sc == 2 else "계산 실수",
                            "review": (no + i) % 5 == 0, "review_reason": "엄격함을 가르는 답" if (no + i) % 5 == 0 else "",
                            "elements": [{"id": "R1", "judge": "충족", "phrase": ""},
                                         {"id": "R2", "judge": r2, "phrase": f"가짜 표현 {no}" if r2.startswith("애매") else ""}]})
        wj(exam / bt["out"], {"items": out})
    run(exam, "cases", ".")
    run(exam, "finish", ".")
    print(f"\n끝: '{exam / '채점 답안지'}' 폴더와 '{exam.name}.xlsx'를 열어 보세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

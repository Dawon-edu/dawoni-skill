# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""서브에이전트가 쓴 판독문(dawoni/transcripts/<반>/NNN.json)을 학생 파일의 transcript에 합치고 검사한다. AI 없음.

사용: uv run merge_transcripts.py <작업 폴더> --class 1반 [--pages-dir dawoni/pages/1반]
 NNN = students.json의 학생 번호(스캔에서 몇 번째). 학생 파일은 scan.pages[0]이 그 학생의 표지 쪽인 것.
 판독문 한 칸 = {"text": "…", "uncertain": [], "by": "AI"}. 칸 id는 dawoni/layout.json의 답안 칸 id여야 한다(없는 칸·빠진 칸은 알린다).
 이미 강사가 고친 칸(by: 강사)은 덮어쓰지 않는다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import dawoni_dir, load_students, read_json, write_json  # noqa: E402

UNREADABLE = "[판독불가]"


def layout_cell_ids(work):
    p = dawoni_dir(work) / "layout.json"
    if not p.exists():
        return None
    lay = read_json(p)
    ids = []
    for b in lay["answer"]["bands"]:
        ids += [a["id"] for a in b["answers"]]
    return ids


def merge(work, cls, pages_dir=None):
    work = Path(work)
    tdir = dawoni_dir(work) / "transcripts" / cls
    ids = layout_cell_ids(work)
    pd = Path(pages_dir) if pages_dir else None
    studs = load_students(work, cls)
    by_cover = {}
    for s in studs:
        sc = s.get("scan") or {}
        if sc.get("pages"):
            by_cover[sc["pages"][0]] = s
    if pd is None and studs:
        pd = work / studs[0]["scan"]["pages_dir"]
    idx_cover = {x["index"]: x["pages"][0] for x in read_json(pd / "students.json")["students"]} if pd else {}
    rep = {"class": cls, "merged": 0, "missing_file": [], "unknown_cells": [], "missing_cells": [], "unreadable_cells": 0, "problems": []}
    for idx, cover in sorted(idx_cover.items()):
        s = by_cover.get(cover)
        f = tdir / f"{idx:03d}.json"
        if s is None:
            continue
        if not f.exists():
            rep["missing_file"].append(idx)
            continue
        try:
            new = read_json(f)["cells"]
        except Exception as e:  # noqa: BLE001
            rep["problems"].append(f"{f.name}: {e}")
            continue
        old = s.get("transcript") or {}
        out = {}
        for cid, c in new.items():
            if ids is not None and cid not in ids:
                rep["unknown_cells"].append(f"{idx}:{cid}")
                continue
            if not isinstance(c, dict) or not isinstance(c.get("text"), str):
                rep["problems"].append(f"{f.name}: 칸 {cid}의 text가 글이 아님")
                continue
            if (old.get(cid) or {}).get("by") == "강사":
                out[cid] = old[cid]
                continue
            out[cid] = {"text": c["text"], "uncertain": [u for u in c.get("uncertain", []) if isinstance(u, str)], "by": "AI"}
            if UNREADABLE in c["text"]:
                rep["unreadable_cells"] += 1
        if ids is not None:
            miss = [c for c in ids if c not in out]
            if miss:
                rep["missing_cells"].append(f"{idx}:{','.join(miss)}")
        rec = {k: v for k, v in s.items() if k != "_file"}
        rec["transcript"] = out
        write_json(s["_file"], rec)
        rep["merged"] += 1
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--class", dest="cls", required=True)
    ap.add_argument("--pages-dir")
    a = ap.parse_args(argv)
    r = merge(a.work, a.cls, a.pages_dir)
    print(f"{a.cls}: 합침 {r['merged']}명 · 판독문 파일 없는 학생 {len(r['missing_file'])} · 모르는 칸 {len(r['unknown_cells'])}"
          f" · 빠진 칸 {len(r['missing_cells'])}학생 · [판독불가] 칸 {r['unreadable_cells']}" + (f" · 문제 {r['problems']}" if r["problems"] else ""))
    return 1 if (r["missing_file"] or r["unknown_cells"] or r["problems"]) else 0


if __name__ == "__main__":
    sys.exit(main())

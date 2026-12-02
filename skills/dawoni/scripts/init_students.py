# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""이름 판독 결과 + 반 명단 → 학생 상태 파일(dawoni/students/<반>/<번호>.json)을 만든다. AI 없음.

사용: uv run init_students.py <작업 폴더> --class 1반 --names dawoni/ask/1반/names_result.json
        [--roster 명단.csv] --pages-dir dawoni/pages/1반 [--scan-file 2_답안지/1반.pdf]
 names_result.json: {"items": [{"student": 1, "read": "읽은 이름", "match": "명단의 이름 또는 null", "candidates": [], "note": ""}]}
   student = students.json의 학생 번호(스캔에서 몇 번째 학생).
 명단: CSV(번호,이름; 머리줄 있음, UTF-8, 엑셀에서 저장한 BOM 가능) — 전화번호 등 다른 열은 읽지 않는다.
 - match가 명단에 하나뿐인 이름이고 다른 학생과 겹치지 않으면 확정(name_confirmed true, no = 명단 번호).
 - 아니면 확정하지 않는다: no = 900 + 학생 번호(번호 미정), name_confirmed false, 읽은 이름은 name_read에. 강사가 답하면 AI가 고친다.
 - 명단에는 있는데 확정된 학생이 없는 이름은 `unmatched_roster`로 보고만 한다(미응시인지 이름을 못 읽은 것인지 지금 모른다).
 - 이미 있는 학생 파일(같은 스캔 쪽)은 덮어쓰지 않는다. 반을 classes.json에 더한다.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import dawoni_dir, read_json, write_json  # noqa: E402


def read_roster(path):
    """CSV → [(번호, 이름)]. 머리줄이 번호·이름이 아니면 첫 두 열."""
    if not path:
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.reader(f) if r and any(c.strip() for c in r)]
    out = []
    for r in rows:
        try:
            out.append((int(r[0].strip()), r[1].strip()))
        except (ValueError, IndexError):
            continue   # 머리줄·빈 줄
    return out


def init(work, cls, names, roster, pages_dir, scan_file=None):
    work = Path(work)
    pd = Path(pages_dir) if Path(pages_dir).is_absolute() else work / pages_dir
    st = read_json(pd / "students.json")
    meta = read_json(pd / "pages.json")
    students = {s["index"]: s for s in st["students"]}
    by_name = {}
    for no, nm in roster:
        by_name.setdefault(nm, []).append(no)
    items = {int(it["student"]): it for it in names["items"]}
    # 같은 명단 이름을 두 학생이 가리키면 둘 다 확정하지 않는다
    claim = {}
    for idx, it in items.items():
        m = it.get("match")
        if m and m in by_name and len(by_name[m]) == 1:
            claim.setdefault(m, []).append(idx)
    outd = dawoni_dir(work) / "students" / cls
    made, kept, unconfirmed, dup = 0, 0, 0, []
    used = set()
    for idx, s in sorted(students.items()):
        it = items.get(idx, {})
        m = it.get("match")
        ok = bool(m) and m in by_name and len(by_name[m]) == 1 and len(claim.get(m, [])) == 1
        if m and m in claim and len(claim[m]) > 1:
            dup.append(m)
        if ok:
            no, name = by_name[m][0], m
            used.add(m)
        else:
            no, name = 900 + idx, it.get("read") or ""
            unconfirmed += 1
        scan = {"file": scan_file or f"2_답안지/{meta['source']}", "pages_dir": str(pages_dir), "pages": s["pages"]}
        rec = {"class": cls, "no": no, "name": name, "name_confirmed": ok, "status": "read", "scan": scan,
               "note": "" if ok else "(이름 확인)", "cells": {}, "transcript": {}}
        if not ok:
            rec["name_read"] = it.get("read") or ""
            if it.get("candidates"):
                rec["name_candidates"] = it["candidates"]
        if s.get("issues"):
            rec["scan_issues"] = s["issues"]
        f = outd / f"{no:02d}.json"
        old = None
        if f.exists():
            old = read_json(f)
        if old and (old.get("scan") or {}).get("pages") == s["pages"]:
            kept += 1
            continue
        write_json(f, rec)
        made += 1
    unmatched = [{"no": no, "name": nm} for no, nm in roster if nm not in used]
    cp = dawoni_dir(work) / "classes.json"
    classes = read_json(cp) if cp.exists() else {"classes": []}
    if cls not in [c["id"] if isinstance(c, dict) else c for c in classes["classes"]]:
        classes["classes"].append({"id": cls})
        write_json(cp, classes)
    return {"class": cls, "students": len(students), "made": made, "kept": kept, "confirmed": len(students) - unconfirmed,
            "unconfirmed": unconfirmed, "duplicate_matches": sorted(set(dup)), "unmatched_roster": unmatched}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--class", dest="cls", required=True)
    ap.add_argument("--names", required=True)
    ap.add_argument("--roster")
    ap.add_argument("--pages-dir", required=True)
    ap.add_argument("--scan-file")
    ap.add_argument("-o", "--out", help="보고 JSON (기본: dawoni/ask/<반>/init_report.json)")
    a = ap.parse_args(argv)
    work = Path(a.work)
    nm = Path(a.names) if Path(a.names).is_absolute() else work / a.names
    rep = init(work, a.cls, read_json(nm), read_roster(a.roster), a.pages_dir, a.scan_file)
    out = Path(a.out) if a.out else dawoni_dir(work) / "ask" / a.cls / "init_report.json"
    write_json(out, rep)
    print(f"{a.cls}: 학생 {rep['students']}명 — 이름 확정 {rep['confirmed']}, 확인 필요 {rep['unconfirmed']}"
          f", 명단에만 있는 이름 {len(rep['unmatched_roster'])}명 → {out}")


if __name__ == "__main__":
    main()

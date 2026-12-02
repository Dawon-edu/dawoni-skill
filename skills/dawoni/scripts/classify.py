# /// script
# requires-python = ">=3.10"
# dependencies = ["opencv-python-headless", "numpy", "pymupdf>=1.24.3", "openpyxl"]
# ///
"""시험 폴더에 넣어 둔 파일을 분류한다 — 파일마다 사실을 내고 "시험지 / 빈 답안지 / 답안지 스캔 / 반 명단 / 모름"을 제안한다. AI 없음.

사용: uv run classify.py <시험 폴더> [-o 결과.json] [--apply] [--set "파일이름=분류" …]
 - 보는 곳: 시험 폴더 맨 위와 `1_시험지/`·`2_답안지/` 안(`dawoni/`·`채점 답안지/`·`결과/`는 안 봄). 하위 폴더는 더 안 들어간다.
 - 사실: 확장자·크기·(PDF) 쪽 수·글자 층(쪽당 글자 수)·앞 두 쪽의 종류(표지/답안/기타)·답안 칸 안의 손글씨 잉크 양·표지 성명 칸 잉크,
   (엑셀·CSV) 이름 열이 있는 표인지, (그림) 크기.
 - 제안(`suggest`): 한글·워드 → 시험지 · 글자 층 있는 PDF → 시험지 · 표지+답안 쪽이 2~4쪽이고 칸 안 잉크가 없다 → 빈 답안지 ·
   표지+답안 쪽이 되풀이되는 그림 PDF → 답안지 스캔 · 이름 열이 있는 표 → 반 명단 · 그림(jpg·png) → 명단 사진 가능(`반 명단`, 확인 필요) · 나머지 모름.
 - `--apply`: 제안대로 `1_시험지/`·`2_답안지/`로 **옮기기만** 한다(지우거나 이름을 바꾸지 않는다, 모름·이미 제자리인 파일은 그대로,
   같은 이름이 이미 있으면 건너뜀). `--set`으로 강사가 알려 준 분류를 덮어쓴다. 스캔 파일 이름이 반 이름이 된다.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

KINDS = ("시험지", "빈 답안지", "답안지 스캔", "반 명단", "모름")
DEST = {"시험지": "1_시험지", "빈 답안지": "1_시험지", "답안지 스캔": "2_답안지", "반 명단": "2_답안지"}
DOC_EXT = {".hwp", ".hwpx", ".docx", ".doc"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".bmp", ".tif", ".tiff", ".webp"}
SKIP_DIRS = {"dawoni", "채점 답안지", "결과"}
HIDDEN = ("~$", ".")


def probe_pdf(path):
    import cv2
    import pymupdf
    from layout import analyze
    from pages import process_page
    from scan_lib import imwrite  # noqa: F401  (import 확인)
    doc = pymupdf.open(path)
    n = len(doc)
    chars = [len(doc[i].get_text().strip()) for i in range(min(n, 3))]
    f = {"pages": n, "text_chars_per_page": round(sum(chars) / max(len(chars), 1)), "kinds": [], "ink_in_answer_cells": None, "ink_in_cover_name": None}
    if f["text_chars_per_page"] >= 150:
        return f
    inks, names = [], []
    for i in range(min(n, 2)):
        img, info = process_page(doc[i], 200)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        res = analyze(gray)
        f["kinds"].append(res["kind"])

        def ink(box, shrink=5):
            x0, y0, x1, y1 = (int(v) for v in box)
            c = gray[y0 + shrink:y1 - shrink, x0 + shrink:x1 - shrink]
            return float((c < 140).mean()) if c.size else 0.0
        if res["kind"] == "answer":
            vals = [ink(a["box"]) for b in res.get("bands", []) for a in b.get("answers", [])]
            if vals:
                inks.append(sum(vals) / len(vals))
        elif res["kind"] == "cover":
            nb = (res.get("name_row") or {}).get("name_box")
            if nb:
                names.append(ink(nb))
    f["ink_in_answer_cells"] = round(max(inks), 4) if inks else None
    f["ink_in_cover_name"] = round(max(names), 4) if names else None
    return f


def suggest_pdf(f):
    if f["text_chars_per_page"] >= 150:
        return "시험지", f"글자가 들어 있는 PDF({f['pages']}쪽)"
    k = f["kinds"]
    if "cover" in k and "answer" in k:
        ink = f["ink_in_answer_cells"]
        if f["pages"] <= 4 and (ink is None or ink < 0.004):
            return "빈 답안지", f"표지·답안 쪽 {f['pages']}쪽, 답안 칸 안에 손글씨 없음"
        return "답안지 스캔", f"표지·답안 쪽이 {f['pages']}쪽(학생 약 {f['pages'] // 2}명), 손글씨 있음"
    if "answer" in k:
        return "모름", f"답안 쪽처럼 보이지만 표지가 없다({f['pages']}쪽)"
    return "모름", f"글자 층 없는 PDF({f['pages']}쪽), 답안지 모양이 아님 — 열어 보고 정하기"


def probe_table(path):
    from roster import parse_rows, read_table
    try:
        sheets = read_table(path)
    except Exception as e:
        return {"sheets": 0, "error": type(e).__name__}
    best = 0
    for rows in sheets.values():
        best = max(best, len(parse_rows(rows)))
    return {"sheets": len(sheets), "name_rows": best}


def probe(path):
    ext = path.suffix.lower()
    base = {"name": path.name, "ext": ext, "kb": round(path.stat().st_size / 1024)}
    if ext in DOC_EXT:
        return {**base, "facts": {}, "suggest": "시험지", "why": "한글·워드 문서"}
    if ext == ".pdf":
        try:
            f = probe_pdf(path)
        except Exception as e:
            return {**base, "facts": {"error": type(e).__name__}, "suggest": "모름", "why": "PDF를 못 읽음"}
        s, why = suggest_pdf(f)
        return {**base, "facts": f, "suggest": s, "why": why}
    if ext in {".csv", ".xlsx", ".xlsm"}:
        f = probe_table(path)
        if f.get("name_rows", 0) >= 3:
            return {**base, "facts": f, "suggest": "반 명단", "why": f"이름 열이 있는 표({f['name_rows']}줄)"}
        return {**base, "facts": f, "suggest": "모름", "why": "이름 열이 있는 표가 아님"}
    if ext in IMG_EXT:
        return {**base, "facts": {}, "suggest": "반 명단", "why": "그림 — 명단 사진일 수 있음(열어 보고 확인)", "needs_check": True}
    return {**base, "facts": {}, "suggest": "모름", "why": "다루지 않는 형식"}


def collect(folder):
    folder = Path(folder)
    out = []
    spots = [(folder, "")] + [(folder / d, d) for d in ("1_시험지", "2_답안지") if (folder / d).is_dir()]
    for d, where in spots:
        for p in sorted(d.iterdir()):
            if not p.is_file() or p.name.startswith(HIDDEN) or p.name in SKIP_DIRS:
                continue
            if p.name.endswith(".xlsx") and where == "" and (folder / p.name).stem == folder.name:
                continue   # 우리가 만든 점수표
            if p.name == "확인할_것.pdf":
                continue
            r = probe(p)
            r["where"] = where or "(맨 위)"
            r["path"] = str(p)
            out.append(r)
    return out


def apply_moves(folder, items, overrides):
    folder = Path(folder)
    moved, notes = [], []
    for r in items:
        kind = overrides.get(r["name"], r["suggest"])
        if kind not in DEST:
            continue
        dest = DEST[kind]
        if r["where"] == dest:
            continue
        src = Path(r["path"])
        (folder / dest).mkdir(exist_ok=True)
        tgt = folder / dest / src.name
        if tgt.exists():
            notes.append(f"{src.name}: {dest}에 같은 이름이 있어 옮기지 않음")
            continue
        shutil.move(str(src), str(tgt))
        moved.append({"name": src.name, "kind": kind, "to": dest})
    return moved, notes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("-o", "--out")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--set", action="append", default=[], help="파일이름=분류 (시험지|빈 답안지|답안지 스캔|반 명단|모름)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    folder = Path(a.folder)
    overrides = {}
    for s in a.set:
        k, _, v = s.rpartition("=")
        if v not in KINDS:
            sys.exit(f"분류는 {', '.join(KINDS)} 중 하나: {s}")
        overrides[k] = v
    items = collect(folder)
    for r in items:
        if r["name"] in overrides:
            r["suggest"], r["why"] = overrides[r["name"]], "강사가 알려 줌"
    moved, notes = ([], [])
    if a.apply:
        moved, notes = apply_moves(folder, items, overrides)
    rep = {"folder": str(folder), "files": items, "moved": moved, "notes": notes,
           "unknown": [r["name"] for r in items if r["suggest"] == "모름"],
           "check": [r["name"] for r in items if r.get("needs_check")]}
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in items:
        print(f"{r['name']}: {r['suggest']} — {r['why']}" + ("" if r["where"] != (DEST.get(r["suggest"]) or "") else " (제자리)"))
    if moved:
        print(f"옮김 {len(moved)}개: " + ", ".join(f"{m['name']}→{m['to']}" for m in moved))
    return rep


if __name__ == "__main__":
    main()

# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""학생 한 명의 판독용 그림을 만든다 (AI 없음).

사용: uv run answer_views.py <쪽그림 폴더> --student 3 -o <출력 폴더> [--mode cells|page] [--width 900]
 --mode cells  (기본) 칸마다 자른 그림을 칸 id를 찍어 한 장으로 모은다. 비어 있는 칸은 그림에서 빼고 목록에 적는다.
 --mode page   답안 쪽 전체를 --width로 줄인 그림 한 장.
 결과: <학생번호>_cells.jpg 또는 <학생번호>_page.jpg + <학생번호>_views.json {blank: [비어 있는 칸 id], cells: [{id, box}], file}.
 --labels labels.json(form_labels.py)을 주면 빈 칸 판정에서 인쇄된 칸 머리 글을 뺀다(안 주면 머리 글도 잉크로 셈 → 빈 칸을 빈 칸으로 못 알아볼 뿐, 글씨 있는 칸을 빈 칸으로 잘못 보지는 않는다).
 칸 id·좌표는 layout_pages.json의 resolved(template.py 뒤)에서 온다. 안 읽히는 칸만 crop.py로 키워 다시 본다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crop import crop_box  # noqa: E402
from scan_lib import enhance, imread, ink_mask  # noqa: E402

BLANK_INK = 0.00005   # 글씨 같은 잉크 덩어리가 이 비율 아래면 빈 칸(= 사실상 한 덩어리도 없음)
MIN_BLOB = 0.0004     # 잔점이 아닌 덩어리의 최소 넓이(dpi² 비율: 200dpi에서 16화소 — 짧은 부호 하나(−)는 이보다 크다)


def answer_cells(res):
    return [a for b in res["bands"] for a in b["answers"]]


def cell_ink_ratio(gray, box, dpi, label_rel=None):
    """칸 안쪽에 '글씨 같은 잉크'가 얼마나 있나(화소 비율). 칸 줄·인쇄된 칸 머리 글 자리(label_rel = form_labels.py의 rel)는 뺀다.
    스캔의 잔점(작은 덩어리)은 세지 않는다 — 부호 하나(−)만 쓴 칸도 빈 칸으로 보지 않게 문턱을 낮게 둔다."""
    x0, y0, x1, y1 = box
    m = max(3, round(0.03 * dpi))
    sub = gray[y0 + m:y1 - m, x0 + m:x1 - m]
    if sub.size == 0:
        return 0.0
    ink = (ink_mask(gray)[y0 + m:y1 - m, x0 + m:x1 - m] > 0).astype(np.uint8)
    h, w = ink.shape
    if label_rel:
        p = round(0.02 * dpi)
        ink[max(0, label_rel[1] - m - p):max(0, label_rel[3] - m + p), max(0, label_rel[0] - m - p):max(0, label_rel[2] - m + p)] = 0
    n, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    min_area = max(6, round(MIN_BLOB * dpi * dpi))
    real = sum(int(stats[i][4]) for i in range(1, n) if stats[i][4] >= min_area)
    return real / ink.size


def build(pages_dir, student, mode="cells", width=900, labels=None, enh=True):
    d = Path(pages_dir)
    lp = json.loads((d / "layout_pages.json").read_text(encoding="utf-8"))
    meta = json.loads((d / "pages.json").read_text(encoding="utf-8"))
    st = json.loads((d / "students.json").read_text(encoding="utf-8"))["students"]
    s = next(x for x in st if x["index"] == student)
    by_page = {p["page"]: p for p in lp["pages"]}
    pm = {p["page"]: p for p in meta["pages"]}
    ans = [n for n in s["pages"] if by_page[n]["kind"] == "answer"]
    if not ans:
        raise SystemExit(f"학생 {student}: 답안 쪽이 없음")
    pg = ans[0]
    extra = ans[1:]   # 답안 쪽이 둘 이상(양식은 답안 쪽 하나) — 첫 쪽만 그린다. 강사에게 알릴 것
    res = by_page[pg].get("resolved") or by_page[pg]
    if res["kind"] != "answer":
        raise SystemExit(f"학생 {student}: {pg}쪽을 답안 쪽으로 읽지 못함")
    img = imread(d / f"p{pg:03d}.png")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    dpi = pm[pg]["dpi"]
    if mode == "page":
        x0, y0, x1, y1 = res["table"]["x"][0], res["table"]["y"][0], res["table"]["x"][-1], res["table"]["y"][-1]
        pad = round(0.03 * dpi)
        c = img[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
        c = enhance(c) if enh else c
        c = cv2.resize(c, None, fx=width / c.shape[1], fy=width / c.shape[1], interpolation=cv2.INTER_AREA)
        return c, {"blank": [], "cells": [], "page": pg, "extra_answer_pages": extra}
    parts, cells, blank = [], [], []
    for a in answer_cells(res):
        if cell_ink_ratio(gray, a["box"], dpi, (labels or {}).get(a["id"])) < BLANK_INK:
            blank.append(a["id"])
            continue
        c = crop_box(img, a["box"], pad=0.004)   # 빈 칸 판정은 위에서 원본 gray로 — 보정은 보여 줄 그림에만
        c = enhance(c) if enh else c
        k = width / c.shape[1]
        c = cv2.resize(c, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        bar = np.full((26, c.shape[1], 3), 235, np.uint8)
        cv2.putText(bar, a["id"], (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 180), 2)
        parts += [bar, c]
        cells.append({"id": a["id"], "box": a["box"]})
    out = np.vstack(parts) if parts else None
    return out, {"blank": blank, "cells": cells, "page": pg, "extra_answer_pages": extra}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pages_dir")
    ap.add_argument("--student", type=int, required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--mode", choices=["cells", "page"], default="cells")
    ap.add_argument("--width", type=int, default=900)
    ap.add_argument("--no-enhance", action="store_true", help="대비 보정을 끈다(기본은 옅은 글씨를 진하게)")
    ap.add_argument("--labels", help="form_labels.py의 labels.json — 있으면 빈 칸 판정에서 인쇄된 머리를 뺀다")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    labels = json.loads(Path(a.labels).read_text(encoding="utf-8"))["rel"] if a.labels else None
    img, info = build(a.pages_dir, a.student, a.mode, a.width, labels, not a.no_enhance)
    f = out / f"{a.student:03d}_{a.mode}.jpg"
    if img is not None:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        buf.tofile(str(f))
    info["file"] = f.name if img is not None else None
    (out / f"{a.student:03d}_views.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"학생 {a.student}: {a.mode} {f.name if img is not None else '(그림 없음)'} · 빈 칸 {len(info['blank'])}개")
    if info.get("extra_answer_pages"):
        print(f"주의: 학생 {a.student}의 답안 쪽이 더 있다({info['extra_answer_pages']}쪽) — 첫 답안 쪽만 그렸다. 그 쪽을 직접 보고 강사에게 알린다.")


if __name__ == "__main__":
    main()

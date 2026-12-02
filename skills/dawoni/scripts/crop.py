# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""칸 ID로 확대 그림을 자른다. AI 없음.

사용: uv run crop.py <쪽그림 폴더> --page 2 --cell 3-1#2 [--scale 1.5] [--pad 0.012] -o 칸.png
 칸 ID — 답안 칸: 3-1#2 · 소문항 전체 답안(위에서 아래로 이어 붙임): 3-1 · 점수 칸: score:3-1 · 배점: points:3-1
         표지: name · class · school · total · score:1 (표지 점수 칸 1번)
칸 좌표는 layout.py/template.py가 만든 layout_pages.json (template.py를 돌렸다면 resolved 우선).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_lib import enhance, imread, imwrite  # noqa: E402


def cell_box(page, cell):
    """layout_pages.json의 쪽 항목과 칸 ID → [x0,y0,x1,y1] 또는 여러 개의 상자 리스트."""
    res = page.get("resolved") or page
    if res["kind"] == "answer":
        for b in res["bands"]:
            if cell == b["id"]:
                return [a["box"] for a in b["answers"]]
            if cell == f"score:{b['id']}":
                return b["score_box"]
            if cell == f"points:{b['id']}":
                return b["points_box"]
            for a in b["answers"]:
                if cell == a["id"]:
                    return a["box"]
    elif res["kind"] == "cover":
        nr = res.get("name_row") or {}
        if cell in ("name", "class", "school") and f"{cell}_box" in nr:
            return nr[f"{cell}_box"]
        if cell == "total" and "total_slot" in res:
            return res["total_slot"]
        if cell.startswith("score:"):
            for r in res["score_rows"]:
                if str(r["item"]) == cell.split(":")[1]:
                    return r["box"]
    raise KeyError(f"칸 {cell!r}을(를) 이 쪽({res['kind']})에서 찾지 못함")


def crop_box(img, box, pad=0.012, scale=1.0):
    h, w = img.shape[:2]
    p = int(pad * w)
    x0, y0, x1, y1 = box
    c = img[max(0, y0 - p):min(h, y1 + p), max(0, x0 - p):min(w, x1 + p)]
    if scale != 1.0:
        c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    return c


def crop_cell(img, page, cell, pad=0.012, scale=1.0):
    box = cell_box(page, cell)
    if box and isinstance(box[0], list):
        parts = [crop_box(img, b, pad, scale) for b in box]
        wmax = max(p.shape[1] for p in parts)
        parts = [cv2.copyMakeBorder(p, 0, 0, 0, wmax - p.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for p in parts]
        return np.vstack(parts)
    return crop_box(img, box, pad, scale)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pages_dir")
    ap.add_argument("--page", type=int, required=True)
    ap.add_argument("--cell", required=True)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--pad", type=float, default=0.012)
    ap.add_argument("--no-enhance", action="store_true", help="대비 보정을 끈다(기본은 옅은 글씨를 진하게)")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    d = Path(a.pages_dir)
    lp = json.loads((d / "layout_pages.json").read_text(encoding="utf-8"))
    page = next((p for p in lp["pages"] if p["page"] == a.page), None)
    if page is None:
        raise SystemExit(f"{a.page}쪽이 layout_pages.json에 없음")
    img = imread(d / f"p{a.page:03d}.png")
    out = crop_cell(img, page, a.cell, a.pad, a.scale)
    imwrite(a.out, out if a.no_enhance else enhance(out))
    print(f"{a.cell} → {a.out} ({out.shape[1]}x{out.shape[0]})")


if __name__ == "__main__":
    main()

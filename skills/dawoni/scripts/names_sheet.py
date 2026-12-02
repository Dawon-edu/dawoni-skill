# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""한 반의 표지 성명 칸을 번호 붙여 한두 장에 모은다 (AI 없음).

사용: uv run names_sheet.py <쪽그림 폴더> -o <출력 폴더> [--width 360] [--per-sheet 24] [--cols 2] [--with-class]
 쪽그림 폴더 = pages.py·layout.py·students.py·template.py를 거친 폴더(layout_pages.json의 resolved와 students.json).
 학생 번호(1부터, students.json의 index)를 왼쪽에 크게 붙이고 오른쪽에 성명 칸 그림을 놓는다. AI는 이 그림과 그 반 명단만
 보고 이름을 잇는다(transcribe.md). 결과: names_1.jpg … + names.json(그림 → 학생 번호·쪽).
 --with-class  반명 칸도 옆에 붙인다(다른 반 학생이 섞였는지 볼 때).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crop import cell_box, crop_box  # noqa: E402
from scan_lib import enhance, imread, imwrite  # noqa: E402


def name_crops(pages_dir, with_class=False, width=360):
    """→ [(학생 번호, 쪽, 그림)] — 표지가 없거나 성명 칸을 못 찾은 학생은 빠진다(skipped로 따로)."""
    d = Path(pages_dir)
    lp = json.loads((d / "layout_pages.json").read_text(encoding="utf-8"))
    st = json.loads((d / "students.json").read_text(encoding="utf-8"))["students"]
    by_page = {p["page"]: p for p in lp["pages"]}
    out, skipped = [], []
    for s in st:
        cover = next((by_page[n] for n in s["pages"] if by_page[n]["kind"] == "cover"), None)
        if cover is None:
            skipped.append(s["index"])
            continue
        img = imread(d / f"p{cover['page']:03d}.png")
        try:
            box = cell_box(cover, "name")
            cb = cell_box(cover, "class") if with_class else None
        except KeyError:
            skipped.append(s["index"])
            continue
        parts = [enhance(crop_box(img, box, pad=0.004))]
        if cb is not None:
            parts.append(enhance(crop_box(img, cb, pad=0.004)))
        parts = [cv2.resize(p, None, fx=width / p.shape[1] * (1 if i == 0 else 0.5), fy=width / p.shape[1] * (1 if i == 0 else 0.5),
                            interpolation=cv2.INTER_AREA) for i, p in enumerate(parts)]
        h = max(p.shape[0] for p in parts)
        parts = [cv2.copyMakeBorder(p, 0, h - p.shape[0], 0, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255)) for p in parts]
        out.append((s["index"], cover["page"], np.hstack(parts)))
    return out, skipped


def make_sheets(crops, cols=2, per_sheet=24):
    sheets, meta = [], []
    for k in range(0, len(crops), per_sheet):
        chunk = crops[k:k + per_sheet]
        cw = max(c[2].shape[1] for c in chunk) + 70
        ch = max(c[2].shape[0] for c in chunk) + 10
        rows = (len(chunk) + cols - 1) // cols
        img = np.full((rows * ch + 4, cols * cw + 4, 3), 255, np.uint8)
        for j, (idx, page, c) in enumerate(chunk):
            r, q = divmod(j, cols)
            x, y = 4 + q * cw, 4 + r * ch
            cv2.putText(img, str(idx), (x + 2, y + ch // 2 + 12), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 180), 2)
            img[y:y + c.shape[0], x + 66:x + 66 + c.shape[1]] = c
            cv2.rectangle(img, (x, y - 2), (x + cw - 4, y + ch - 4), (200, 200, 200), 1)
            meta.append({"sheet": len(sheets) + 1, "student": idx, "page": page})
        sheets.append(img)
    return sheets, meta


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pages_dir")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--width", type=int, default=360, help="성명 칸 그림의 너비(px)")
    ap.add_argument("--per-sheet", type=int, default=24)
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--with-class", action="store_true")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    crops, skipped = name_crops(a.pages_dir, a.with_class, a.width)
    sheets, meta = make_sheets(crops, a.cols, a.per_sheet)
    for i, s in enumerate(sheets, 1):
        ok, buf = cv2.imencode(".jpg", s, [cv2.IMWRITE_JPEG_QUALITY, 85])
        buf.tofile(str(out / f"names_{i}.jpg"))
    (out / "names.json").write_text(json.dumps({"sheets": len(sheets), "items": meta, "skipped": skipped}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"성명 칸 {len(crops)}명 → {len(sheets)}장 {out}" + (f" · 성명 칸을 못 찾은 학생 {skipped}" if skipped else ""))


if __name__ == "__main__":
    main()

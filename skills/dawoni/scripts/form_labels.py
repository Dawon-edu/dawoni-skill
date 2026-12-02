# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""양식의 칸 머리 글(인쇄된 `(1)`·`A`·`[실험결과 1]`·`㉠`)의 자리를 찾고, 그 조각을 한 장에 모은다 (AI 없음).

사용: uv run form_labels.py <양식 폴더> [-o 폴더]
 양식 폴더 = 빈 답안지(또는 blank_form.py가 만든 빈 양식 그림)를 pages.py/blank_form.py → layout.py → template.py로
 읽은 폴더(pages.json + layout_pages.json의 resolved가 있어야 한다). 결과:
  labels.json  {box: {칸 id 또는 소문항 id: [x0,y0,x1,y1]} (빈 양식 그림 위의 자리), rel: {칸 id: 칸 왼쪽 위 기준 자리}}
               rel은 answer_views.py가 '빈 칸' 판정에서 인쇄된 머리를 빼는 데 쓴다
  labels.png   머리 글 조각을 칸 id 옆에 붙여 한 장으로 — AI가 한 번 읽고 칸이 문제의 무엇인지 잇는다
 AI가 읽은 글은 exam.json의 칸·소문항과 잇는 데 쓴다(rubric.md 칸 잇기) — 인쇄된 머리가 없는 칸은 빠진다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_lib import imread, imwrite  # noqa: E402


def _ink_bbox(gray, box, dpi):
    """box 안의 잉크 덩어리 전체의 바깥 사각형 (box 가장자리의 줄은 안쪽으로 들여 피한다)."""
    inset = max(2, round(0.015 * dpi))
    x0, y0, x1, y1 = box
    x0, y0, x1, y1 = x0 + inset, y0 + inset, x1 - inset, y1 - inset
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    sub = gray[y0:y1, x0:x1]
    ink = (sub < 215).astype(np.uint8)   # 겹쳐 만든 그림의 옅은 인쇄 글씨까지
    ink = cv2.dilate(ink, np.ones((3, 3), np.uint8))   # 동그라미 숫자(㉠)처럼 끊어진 글자를 한 덩어리로
    n, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    keep = [stats[i] for i in range(1, n) if stats[i][4] >= max(12, (dpi / 100) ** 2 * 10)]
    # 칸 전체를 가로지르는 긴 줄은 머리 글이 아니다
    thin = max(6, round(0.03 * dpi))
    keep = [s for s in keep if not (s[2] > 0.8 * (x1 - x0) and s[3] < thin) and not (s[3] > 0.8 * (y1 - y0) and s[2] < thin)]
    if not keep:
        return None
    xa = min(s[0] for s in keep)
    ya = min(s[1] for s in keep)
    xb = max(s[0] + s[2] for s in keep)
    yb = max(s[1] + s[3] for s in keep)
    pad = max(3, round(0.02 * dpi))
    return [int(v) for v in (x0 + xa - pad, y0 + ya - pad, x0 + xb + pad, y0 + yb + pad)]


def find_labels(img, page_meta, res):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    dpi = page_meta["dpi"]
    xs = res["table"]["x"]
    labels, rel = {}, {}
    for b in res["bands"]:
        first = b["answers"][0]["box"]
        # 소문항 표시 칸: 번호 칸 오른쪽 줄과 답안 칸 왼쪽 사이 (있을 때만)
        if first[0] - xs[1] > 0.02 * dpi * 10:
            bb = _ink_bbox(gray, [xs[1], b["answers"][0]["box"][1], first[0], b["answers"][-1]["box"][3]], dpi)
            if bb:
                labels[b["id"]] = bb
        for a in b["answers"]:
            x0, y0, x1, y1 = a["box"]
            w = round(0.45 * (x1 - x0))                    # 머리는 칸 왼쪽 위 — 가로로 칸 너비의 45%까지만 본다
            h = min(y1 - y0, round(0.5 * dpi))
            bb = _ink_bbox(gray, [x0, y0, x0 + w, y0 + h], dpi)
            if bb:
                labels[a["id"]] = bb
                rel[a["id"]] = [bb[0] - x0, bb[1] - y0, bb[2] - x0, bb[3] - y0]
    return labels, rel


def sheet(img, labels, scale=2.0):
    """칸 id를 왼쪽에 적고 오른쪽에 그 머리 조각을 확대해 붙인 한 장."""
    rows = []
    for cid, (x0, y0, x1, y1) in labels.items():
        c = img[max(0, y0):y1, max(0, x0):x1]
        c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        h = max(c.shape[0], 44) + 12
        row = np.full((h, c.shape[1] + 300, 3), 255, np.uint8)
        cv2.putText(row, cid, (8, h // 2 + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 160), 2)
        row[6:6 + c.shape[0], 300:300 + c.shape[1]] = c
        rows.append(row)
    if not rows:
        return None
    W = max(r.shape[1] for r in rows)
    rows = [cv2.copyMakeBorder(r, 0, 0, 0, W - r.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255)) for r in rows]
    lines = [np.full((1, W, 3), 190, np.uint8)] * len(rows)
    out = []
    for r, l in zip(rows, lines):
        out += [r, l]
    return np.vstack(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("form_dir")
    ap.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    d = Path(a.form_dir)
    out = Path(a.out) if a.out else d
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((d / "pages.json").read_text(encoding="utf-8"))
    lp = json.loads((d / "layout_pages.json").read_text(encoding="utf-8"))
    pm = {p["page"]: p for p in meta["pages"]}
    page = next((p for p in lp["pages"] if p["kind"] == "answer"), None)
    if page is None:
        raise SystemExit("양식 폴더에 답안 쪽이 없음")
    res = page.get("resolved") or page
    img = imread(d / pm[page["page"]]["file"])
    labels, rel = find_labels(img, pm[page["page"]], res)
    (out / "labels.json").write_text(json.dumps({"box": labels, "rel": rel}, ensure_ascii=False, indent=1), encoding="utf-8")
    sh = sheet(img, labels)
    if sh is not None:
        imwrite(out / "labels.png", sh)
    ncell = sum(len(b["answers"]) for b in res["bands"]) + len(res["bands"])
    print(f"칸 머리 글 {len(labels)}개 찾음 (칸 {sum(len(b['answers']) for b in res['bands'])}개 · 소문항 {len(res['bands'])}개 중) → {out / 'labels.png'}")


if __name__ == "__main__":
    main()

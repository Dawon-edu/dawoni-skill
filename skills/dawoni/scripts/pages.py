# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy", "pymupdf>=1.24.3"]
# ///
"""스캔 PDF → 바로 선 쪽 그림(PNG). AI 없음.

사용: uv run pages.py <스캔.pdf> -o <출력 폴더> [--dpi 200] [--small 80] [--pages 1-4]
 - 방향: 90°/270°는 쪽 모양(옆으로 누운 캔버스)으로, 위아래(180°)는 표 모양(머리 줄이 위)·표지(점수 칸이 오른쪽)로 판단.
   PDF의 회전 값은 믿지 않는다.
 - 기울기: ±3° 안에서 줄이 가장 또렷한 각도로 바로잡는다.
 - 결과: pNNN.png(바로 선 그림) · pNNN_s.png(작은 그림, 판독용) · pages.json(회전·기울기·크기 — PDF 좌표로 되돌릴 때 쓴다)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import cv2
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from layout import analyze, orientation_vote  # noqa: E402
from scan_lib import deskew, estimate_skew, imwrite, render_page, rotate90  # noqa: E402


def parse_pages(spec, n):
    if not spec:
        return list(range(1, n + 1))
    out = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        else:
            out.append(int(part))
    return [p for p in out if 1 <= p <= n]


def _try(raw, rot):
    """raw를 rot(시계 방향)만큼 돌려 기울기를 바로잡고 분석한다. → (그림, skew, 분석, 투표)"""
    img = rotate90(raw, rot)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    skew = estimate_skew(gray)
    img = deskew(img, skew)
    res = analyze(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    H, W = img.shape[:2]
    return img, skew, res, orientation_vote(res, W, H)


def process_page(page, dpi):
    raw = render_page(page, dpi)
    h0, w0 = raw.shape[:2]
    # 종이는 세로다. 캔버스가 가로로 누웠으면 90/270 중에서, 아니면 0/180 중에서 고른다.
    # 위아래(180° 차이)는 표 모양(머리 줄이 위)·표지(점수 칸이 오른쪽)로 판단 — PDF의 회전 값은 믿지 않는다.
    first, second = (90, 270) if w0 > h0 else (0, 180)
    img, skew, res, vote = _try(raw, first)
    rot, flipped = first, False
    if vote is False:
        img = rotate90(img, 180)      # 같은 축에서 거꾸로 — 다시 분석하지 않는다
        rot, flipped = second, True
    elif vote is None:
        img2, skew2, res2, vote2 = _try(raw, second)   # 첫 후보에서 아무 표지도 못 찾았으면 다른 쪽도 본다
        if vote2 is True:   # flipped = 처음 가정(첫 후보)과 다르다는 뜻
            img, skew, res, vote, rot, flipped = img2, skew2, res2, vote2, second, True
    note = None
    if vote is None:
        note = "방향 판단 근거 없음 (표지·답안 쪽이 아님)" if res["kind"] == "other" else "방향 표지가 엇갈림"
    return img, {"rot_cw": rot, "skew": round(skew, 2), "flipped": flipped, "orient": "ok" if vote is not None else "unsure",
                 "kind_hint": res["kind"], **({"note": note} if note else {})}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--small", type=int, default=80, help="작은 그림 dpi (0이면 안 만듦)")
    ap.add_argument("--pages", help="예: 1-4,9 (기본 전부)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(a.pdf)
    t0 = time.time()
    pages = []
    for n in parse_pages(a.pages, len(doc)):
        page = doc[n - 1]
        img, info = process_page(page, a.dpi)
        name = f"p{n:03d}"
        imwrite(out / f"{name}.png", img)
        if a.small:
            k = a.small / a.dpi
            imwrite(out / f"{name}_s.png", cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))
        pages.append({"page": n, "file": f"{name}.png", "dpi": a.dpi, "size": [img.shape[1], img.shape[0]],
                      "pdf_size": [round(page.rect.width, 2), round(page.rect.height, 2)],
                      "pdf_rotation": page.rotation, **info})
    meta = {"source": Path(a.pdf).name, "n_pdf_pages": len(doc), "dpi": a.dpi, "pages": pages}
    (out / "pages.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    flips = sum(p["flipped"] for p in pages)
    unsure = sum(p["orient"] == "unsure" for p in pages)
    print(f"{len(pages)}쪽 → {out} ({time.time() - t0:.0f}초) · 위아래 뒤집은 쪽 {flips} · 방향 불확실 {unsure}")


if __name__ == "__main__":
    main()

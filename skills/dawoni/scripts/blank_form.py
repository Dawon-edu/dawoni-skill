# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""학생 답안지 여러 장을 겹쳐 손글씨가 지워진 '빈 양식 그림'을 만든다 (AI 없음).

사용: uv run blank_form.py <layout_pages.json>... -o <양식 폴더> [--max 40]
 빈 답안지 PDF가 없을 때만 쓴다(있으면 그것을 pages.py → layout.py로 읽어 template.py --blank로 넣는다).
 답안 쪽은 표의 바깥 틀로, 표지는 점수 칸 첫 줄로 맞춘 뒤 같은 자리 화소의 중앙값을 취한다 — 학생마다 다른
 손글씨는 사라지고 인쇄된 줄·머리글만 남는다. 결과 폴더는 pages.py의 폴더와 같은 모양(pages.json + p001.png 표지,
 p002.png 답안) → layout.py <양식 폴더>로 칸을 읽고 template.py --blank로 양식을 정한다.
 각 layout_pages.json 옆에 pages.json과 쪽 그림(p001.png …)이 있어야 한다.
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


FEW = 15   # 겹친 답안 쪽이 이보다 적으면 손글씨가 옅게 남는다고 알린다


def _median_stack(imgs):
    """회색조 그림들의 같은 자리 중앙값. 메모리를 아끼려고 띠로 나눠 계산."""
    st = np.stack(imgs)
    out = np.empty(st.shape[1:], np.uint8)
    step = 256
    for y in range(0, st.shape[1], step):
        out[y:y + step] = np.median(st[:, y:y + step], axis=0).astype(np.uint8)
    return out


def build(files, max_pages=40):
    """files: layout_pages.json 경로들. → (표지 그림, 답안 그림, dpi, 정보). 둘 중 못 만들면 None."""
    ans, cov = [], []
    for f in files:
        d = Path(f).parent
        lp = json.loads(Path(f).read_text(encoding="utf-8"))
        meta = json.loads((d / "pages.json").read_text(encoding="utf-8"))
        files_by_page = {p["page"]: p for p in meta["pages"]}
        for p in lp["pages"]:
            if p["kind"] == "answer":
                ans.append((d, files_by_page[p["page"]], p))
            elif p["kind"] == "cover" and p["score_rows"]:
                cov.append((d, files_by_page[p["page"]], p))
    if not ans:
        raise SystemExit("답안 쪽을 하나도 못 찾았다 — 양식 그림을 만들 수 없음")
    dpi = ans[0][1]["dpi"]
    # 학생 쪽을 여러 반에서 고르게: 걸러서 max개
    def pick(lst):
        if len(lst) <= max_pages:
            return lst
        step = len(lst) / max_pages
        return [lst[int(i * step)] for i in range(max_pages)]
    ans, cov = pick(ans), pick(cov)
    # --- 답안: 표 바깥 틀 → 기준 틀 (중앙값 크기). 캔버스는 첫 쪽 크기.
    frames = [(p["table"]["x"][0], p["table"]["y"][0], p["table"]["x"][-1], p["table"]["y"][-1]) for _, _, p in ans]
    fw = float(np.median([f[2] - f[0] for f in frames]))
    fh = float(np.median([f[3] - f[1] for f in frames]))
    W, H = ans[0][1]["size"]
    rx0 = float(np.median([f[0] for f in frames]))
    ry0 = float(np.median([f[1] for f in frames]))
    warped = []
    for (d, m, p), f in zip(ans, frames):
        img = cv2.cvtColor(imread(d / m["file"]), cv2.COLOR_BGR2GRAY)
        sx, sy = fw / (f[2] - f[0]), fh / (f[3] - f[1])
        M = np.float32([[sx, 0, rx0 - f[0] * sx], [0, sy, ry0 - f[1] * sy]])
        warped.append(cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_LINEAR, borderValue=255))
    answer = _median_stack(warped)
    cover = None
    if cov:
        rows = [(p["score_rows"][0]["box"][0], p["score_rows"][0]["box"][1]) for _, _, p in cov]
        ax = float(np.median([r[0] for r in rows]))
        ay = float(np.median([r[1] for r in rows]))
        warped = []
        cw, ch = cov[0][1]["size"]
        for (d, m, p), r in zip(cov, rows):
            img = cv2.cvtColor(imread(d / m["file"]), cv2.COLOR_BGR2GRAY)
            M = np.float32([[1, 0, ax - r[0]], [0, 1, ay - r[1]]])
            warped.append(cv2.warpAffine(img, M, (cw, ch), flags=cv2.INTER_LINEAR, borderValue=255))
        cover = _median_stack(warped)
    return cover, answer, dpi, {"answer_pages": len(ans), "cover_pages": len(cov)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layout_pages", nargs="+")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--max", type=int, default=40, help="겹칠 쪽 수의 상한(걸러서 고른다)")
    a = ap.parse_args(argv)
    cover, answer, dpi, info = build(a.layout_pages, a.max)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pages = []
    n = 0
    for name, img in (("cover", cover), ("answer", answer)):
        if img is None:
            continue
        n += 1
        imwrite(out / f"p{n:03d}.png", cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))
        pages.append({"page": n, "file": f"p{n:03d}.png", "dpi": dpi, "size": [img.shape[1], img.shape[0]],
                      "pdf_size": [round(img.shape[1] * 72 / dpi, 2), round(img.shape[0] * 72 / dpi, 2)],
                      "pdf_rotation": 0, "rot_cw": 0, "skew": 0.0, "flipped": False, "orient": "ok", "kind_hint": name})
    (out / "pages.json").write_text(json.dumps({"source": "빈 양식(학생 답안지를 겹쳐 만듦)", "n_pdf_pages": n, "dpi": dpi,
                                                "pages": pages, "built_from": info,
                                                "few_pages": info["answer_pages"] < FEW}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"빈 양식 그림 {n}쪽 (답안 {info['answer_pages']}장·표지 {info['cover_pages']}장을 겹침) → {out}")
    if info["answer_pages"] < FEW:
        print(f"주의: 겹친 답안 쪽이 {info['answer_pages']}장뿐 — 손글씨가 옅게 남을 수 있다(실측: 5장 옅게 남음, 10장 아주 옅게, 18장 없음). "
              "칸 찾기에는 지장이 없었지만, 칸 머리 글이 가려 보이면 반을 더 넣어 다시 만들거나 빈 답안지를 받는다.")


if __name__ == "__main__":
    main()

# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy", "pymupdf"]
# ///
"""바로 선 쪽 그림에서 표의 줄로 칸 좌표를 찾는다 (AI 없음).

사용: uv run layout.py <쪽그림 폴더> [-o 결과.json] [--overlay 폴더]
쪽 그림 폴더는 pages.py의 결과(pages.json 포함). 결과는 쪽마다 종류(cover/answer/other)와 칸 좌표.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_lib import closed_cells, find_lines, imread, imwrite  # noqa: E402


def _r(box):
    return [int(round(v)) for v in box]


# ---------------- 답안 쪽 ----------------


def analyze_answer(W, H, hs, vs):
    """번호 | (소문항) | 답안 | 배점 | 점수 표. 못 찾으면 None."""
    tall = [v for v in vs if v[2] - v[1] >= 0.4 * H]
    if len(tall) < 4:
        return None
    table_h = max(v[2] - v[1] for v in tall)
    cols = sorted(v for v in tall if v[2] - v[1] >= 0.85 * table_h)
    xs = [c[0] for c in cols]
    if len(xs) < 5:
        return None
    y0 = min(c[1] for c in cols)
    y1 = max(c[2] for c in cols)
    tol = 0.012 * W
    ytol = 0.012 * H
    x_num_r, x_ans_r, x_pts_r, x_sc_r = xs[1], xs[-3], xs[-2], xs[-1]
    x_left = xs[0]
    # 점수 칸을 가로지르는 줄 = 행 줄
    rows = sorted(h for h in hs if y0 - ytol <= h[0] <= y1 + ytol
                  and h[1] <= x_pts_r + tol and h[2] >= x_sc_r - tol)
    if len(rows) < 3:
        return None
    ys = [r[0] for r in rows]
    # 표 윗변 = 첫 줄, 머리 줄(번호|답안|배점|점수) 밑 = 둘째 줄
    bands = []
    item_lines = [r[1] <= x_left + tol for r in rows]
    # 머리 밑 줄(rows[1])이 첫 문항의 윗변. 문항 번호는 왼쪽에서 시작하는 줄마다 +1.
    item = 0
    sub_in_item = {}
    for i in range(1, len(rows) - 1):
        if item_lines[i]:
            item += 1
        if item == 0:
            item = 1
        top, bot = ys[i], ys[i + 1]
        sub_in_item[item] = sub_in_item.get(item, 0) + 1
        bid = f"{item}-{sub_in_item[item]}"
        # 소문항 표시 칸(번호 칸 오른쪽의 짧은 세로줄)이 있으면 답안 칸의 왼쪽을 그만큼 줄인다
        left = x_num_r
        for v in vs:
            if x_num_r + tol < v[0] < x_num_r + 0.3 * (x_ans_r - x_num_r):
                ov = min(bot, v[2]) - max(top, v[1])
                if ov >= 0.9 * (bot - top):
                    left = max(left, v[0])
        inner = sorted(h[0] for h in hs
                       if top + ytol < h[0] < bot - ytol and h[1] >= x_num_r - tol
                       and abs(h[2] - x_ans_r) <= tol and (h[2] - h[1]) >= 0.2 * (x_ans_r - x_num_r))
        edges = [top] + inner + [bot]
        answers = [{"id": f"{bid}#{k + 1}", "box": _r([left, edges[k], x_ans_r, edges[k + 1]])}
                   for k in range(len(edges) - 1)]
        bands.append({
            "id": bid, "item": item,
            "points_box": _r([x_ans_r, top, x_pts_r, bot]),
            "score_box": _r([x_pts_r, top, x_sc_r, bot]),
            "answers": answers,
        })
    return {
        "table": {"x": _r(xs), "y": _r([y0, ys[1], y1]), "rows": len(bands)},
        "header_h": _r([ys[1] - ys[0]])[0],
        "last_h": _r([ys[-1] - ys[-2]])[0],
        "bands": bands,
    }


# ---------------- 표지 ----------------


def analyze_cover(W, H, cells):
    # 문항 점수 칸: 오른쪽 절반에서 같은 x·크기로 쌓인 칸
    right = [c for c in cells if c[0] > 0.5 * W and (c[2] - c[0]) < 0.3 * W and (c[3] - c[1]) < 0.08 * H]
    groups = []
    for c in sorted(right, key=lambda c: (c[0], c[1])):
        for g in groups:
            if abs(g[0][0] - c[0]) < 0.012 * W and abs((g[0][2] - g[0][0]) - (c[2] - c[0])) < 0.02 * W \
                    and abs((g[0][3] - g[0][1]) - (c[3] - c[1])) < 0.01 * H:
                g.append(c)
                break
        else:
            groups.append([c])
    groups = [g for g in groups if len(g) >= 2]
    stack = None
    if groups:
        stack = max(groups, key=lambda g: (g[0][0], len(g)))
        stack = sorted(stack, key=lambda c: c[1])
        # 줄 간격이 고른 연속 칸만
    # 성명·반명·학교 칸: 위쪽 띠에서 한 줄로 늘어선 칸
    band = [c for c in cells if 0.1 * H < c[1] < 0.45 * H and (c[3] - c[1]) < 0.06 * H and (c[2] - c[0]) < 0.45 * W]
    row = []
    for c in band:
        same = [d for d in band if abs(d[1] - c[1]) < 0.01 * H and abs(d[3] - c[3]) < 0.01 * H]
        if len(same) > len(row):
            row = same
    row = sorted(row, key=lambda c: c[0])
    out = {"score_rows": [], "name_row": None}
    if stack:
        # 줄 간격이 일정한데 가운데 칸이 빠졌으면(옅은 줄) 간격으로 채운다
        step = min([stack[i + 1][1] - stack[i][1] for i in range(len(stack) - 1)] + [stack[0][3] - stack[0][1] + 2])
        full = [stack[0]]
        for c in stack[1:]:
            while c[1] - full[-1][1] > 1.5 * step:
                p = full[-1]
                full.append((p[0], p[1] + step, p[2], p[3] + step))
            full.append(c)
        known = {tuple(c) for c in stack}
        out["score_rows"] = [{"item": i + 1, "box": _r(c), **({} if tuple(c) in known else {"inferred": True})}
                             for i, c in enumerate(full)]
    if len(row) >= 6:
        v = [row[1], row[3], row[5]]
        out["name_row"] = {"name_box": _r(v[0]), "class_box": _r(v[1]), "school_box": _r(v[2])}
    if stack:
        # 총점 자리: 표지 오른쪽 위 구석 (제목 오른쪽 · 성명 줄 위)
        sx0 = max(stack[0][0], 0.8 * W)
        ytop = 0.05 * H
        ybot = min(ytop + 0.07 * H, (min(c[1] for c in row) if row else stack[0][1]) - 0.015 * H)
        if ybot - ytop > 0.03 * H:
            out["total_slot"] = _r([sx0, ytop, stack[0][2], ybot])
    return out if (stack or out["name_row"]) else None


def analyze(gray):
    """한 쪽(바로 선 그림의 회색조) → 구조 dict. kind: cover / answer / other."""
    H, W = gray.shape
    hs, vs, mask = find_lines(gray)
    a = analyze_answer(W, H, hs, vs)
    if a:
        return {"kind": "answer", **a}
    cells = closed_cells(mask)
    c = analyze_cover(W, H, cells)
    if c is not None and not c["score_rows"]:    # 연한 줄(스캔이 옅음): 더 민감하게 다시
        _, _, mask2 = find_lines(gray, c=4)
        c2 = analyze_cover(W, H, closed_cells(mask2))
        if c2 is not None and c2["score_rows"]:
            c = c2
    if c:
        return {"kind": "cover", **c}
    return {"kind": "other", "lines": [len(hs), len(vs)]}


def orientation_vote(res, W, H):
    """바로 섰나? True 바로 · False 거꾸로(180°) · None 모름."""
    if res["kind"] == "answer":
        return res["header_h"] < res["last_h"]
    if res["kind"] == "cover":
        votes = []
        if res["score_rows"]:
            votes.append(res["score_rows"][0]["box"][0] > 0.5 * W)   # 점수 칸은 오른쪽
        if res.get("name_row"):
            votes.append(res["name_row"]["name_box"][1] < 0.5 * H)   # 성명 줄은 위쪽
            if res["score_rows"]:
                votes.append(res["name_row"]["name_box"][1] < res["score_rows"][0]["box"][1])
        if votes and all(votes):
            return True
        if votes and not any(votes):
            return False
    return None


def draw(img, res):
    out = img.copy()
    col = {"cover": (255, 0, 0), "answer": (0, 160, 0), "other": (0, 0, 255)}[res["kind"]]
    if res["kind"] == "answer":
        for b in res["bands"]:
            x0, y0, x1, y1 = b["score_box"]
            cv2.rectangle(out, (x0, y0), (x1, y1), (0, 0, 255), 3)
            x0, y0, x1, y1 = b["points_box"]
            cv2.rectangle(out, (x0, y0), (x1, y1), (255, 128, 0), 3)
            for a in b["answers"]:
                x0, y0, x1, y1 = a["box"]
                cv2.rectangle(out, (x0 + 4, y0 + 4), (x1 - 4, y1 - 4), (0, 170, 0), 4)
                cv2.putText(out, a["id"], (x0 + 12, y0 + 40), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 3)
    elif res["kind"] == "cover":
        for r in res["score_rows"]:
            x0, y0, x1, y1 = r["box"]
            cv2.rectangle(out, (x0, y0), (x1, y1), (0, 0, 255), 4)
        for k, b in (res.get("name_row") or {}).items():
            x0, y0, x1, y1 = b
            cv2.rectangle(out, (x0, y0), (x1, y1), (255, 0, 0), 4)
        if "total_slot" in res:
            x0, y0, x1, y1 = res["total_slot"]
            cv2.rectangle(out, (x0, y0), (x1, y1), (0, 140, 255), 4)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pages_dir")
    ap.add_argument("-o", "--out")
    ap.add_argument("--overlay", help="찾은 칸을 그린 확인용 그림을 이 폴더에 (작게)")
    ap.add_argument("--overlay-pages", help="쉼표로 쪽 번호 (기본: 전부)")
    a = ap.parse_args(argv)
    d = Path(a.pages_dir)
    meta = json.loads((d / "pages.json").read_text(encoding="utf-8"))
    want = {int(x) for x in a.overlay_pages.split(",")} if a.overlay_pages else None
    out = {"source": meta["source"], "pages": []}
    for p in meta["pages"]:
        img = imread(d / p["file"])
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        res = analyze(gray)
        res["page"] = p["page"]
        out["pages"].append(res)
        if a.overlay and (want is None or p["page"] in want):
            Path(a.overlay).mkdir(parents=True, exist_ok=True)
            o = draw(img, res)
            s = 700 / o.shape[1]
            imwrite(Path(a.overlay) / f"{Path(p['file']).stem}.jpg", cv2.resize(o, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))
    kinds = {}
    for r in out["pages"]:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    outp = Path(a.out) if a.out else d / "layout_pages.json"
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out['pages'])}쪽: " + ", ".join(f"{k} {v}" for k, v in kinds.items()) + f" → {outp}")


if __name__ == "__main__":
    main()

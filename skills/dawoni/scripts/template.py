# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""여러 학생의 칸 배치를 모아 이 시험의 답안지 양식(layout.json)을 정하고, 못 찾은 칸은 양식으로 채운다. AI 없음.

사용: uv run template.py <layout_pages.json>... -o layout.json [--blank | --form <양식 layout.json>] [--no-apply]
 --blank  주어진 layout_pages.json이 빈 답안지 PDF(또는 blank_form.py가 겹쳐 만든 빈 양식 그림)에서 만든 것 —
          이것만으로 양식을 정해 layout.json을 쓴다.
 --form   양식 우선: 위 --blank로 만든 layout.json을 주면 칸 구조는 그것으로 정하고, 학생 쪽에서는 표의 바깥 틀만
          찾아 양식을 맞춘다(칸을 쪽마다 다시 세지 않는다). 안쪽 줄이 양식과 같은 자리에 있는지는 확인으로만 남는다.
          (양식을 안 주면 옛 방식: 학생 쪽들의 다수 구조가 양식.)
 기본으로 각 layout_pages.json의 쪽마다 'resolved'(양식에 맞춘 최종 칸)를 써 넣는다 (--no-apply로 끔).
 칸 구조가 양식과 같으면 source=found(그 쪽에서 찾은 값), 다르거나 일부만 찾았으면 source=template(그 쪽의
 표 틀에 양식을 맞춰 채움 — check에 까닭을 적는다). 틀도 못 찾으면 unresolved.
"""
from __future__ import annotations

import argparse
import copy
import json
import statistics
from collections import Counter
from pathlib import Path


ASPECT_TOL = 0.04   # 양식 우선: 찾은 표 틀의 가로세로 비가 양식과 이만큼(비율) 넘게 다르면 다른 양식으로 본다
DEV_FRAC = 0.014   # 같은 구조인데 양식과 표 너비의 이만큼(200dpi A4에서 약 25px) 넘게 어긋난 쪽은 양식으로 바꾼다


def signature(page):
    return [[b["id"], len(b["answers"])] for b in page["bands"]]


def frame(page):
    t = page["table"]
    return t["x"][0], t["y"][0], t["x"][-1], t["y"][-1]


def rel(box, fr):
    fx0, fy0, fx1, fy1 = fr
    return [(box[0] - fx0) / (fx1 - fx0), (box[1] - fy0) / (fy1 - fy0), (box[2] - fx0) / (fx1 - fx0), (box[3] - fy0) / (fy1 - fy0)]


def absb(r, fr):
    fx0, fy0, fx1, fy1 = fr
    return [round(fx0 + r[0] * (fx1 - fx0)), round(fy0 + r[1] * (fy1 - fy0)), round(fx0 + r[2] * (fx1 - fx0)), round(fy0 + r[3] * (fy1 - fy0))]


def med_box(boxes):
    return [statistics.median(b[i] for b in boxes) for i in range(4)]


def build_answer_template(pages):
    sigs = Counter(json.dumps(signature(p)) for p in pages)
    sig, n = sigs.most_common(1)[0]
    ref = [p for p in pages if json.dumps(signature(p)) == sig]
    bands = []
    for bi, b in enumerate(ref[0]["bands"]):
        rb = [p["bands"][bi] for p in ref]
        bands.append({
            "id": b["id"], "item": b["item"],
            "points_box_rel": med_box([rel(x["points_box"], frame(p)) for x, p in zip(rb, ref)]),
            "score_box_rel": med_box([rel(x["score_box"], frame(p)) for x, p in zip(rb, ref)]),
            "answers": [{"id": a["id"], "box_rel": med_box([rel(x["answers"][ai]["box"], frame(p)) for x, p in zip(rb, ref)])}
                        for ai, a in enumerate(b["answers"])],
        })
    cols = [statistics.median(p["table"]["x"][i] - p["table"]["x"][0] for p in ref) for i in range(len(ref[0]["table"]["x"]))]
    fws = [frame(p)[2] - frame(p)[0] for p in ref]
    fhs = [frame(p)[3] - frame(p)[1] for p in ref]
    return {"signature": json.loads(sig), "n_pages": len(ref), "of": len(pages), "bands": bands,
            "col_offsets": [round(c) for c in cols], "frame_aspect": round(statistics.median(fw / fh for fw, fh in zip(fws, fhs)), 4)}


def apply_answer(tpl, page):
    fr = frame(page)
    bands = []
    for b in tpl["bands"]:
        bands.append({"id": b["id"], "item": b["item"], "points_box": absb(b["points_box_rel"], fr),
                      "score_box": absb(b["score_box_rel"], fr),
                      "answers": [{"id": a["id"], "box": absb(a["box_rel"], fr)} for a in b["answers"]]})
    return {"kind": "answer", "table": page["table"], "bands": bands}


def max_dev(tpl, page):
    fr = frame(page)
    d = 0
    for b, tb in zip(page["bands"], tpl["bands"]):
        pairs = [(b["points_box"], absb(tb["points_box_rel"], fr)), (b["score_box"], absb(tb["score_box_rel"], fr))]
        pairs += [(a["box"], absb(ta["box_rel"], fr)) for a, ta in zip(b["answers"], tb["answers"])]
        for x, y in pairs:
            d = max(d, max(abs(x[i] - y[i]) for i in range(4)))
    return d


def build_cover_template(pages):
    ok = [p for p in pages if p.get("name_row") and p["score_rows"] and "total_slot" in p
          and not any(r.get("inferred") for r in p["score_rows"])]
    if not ok:
        return None
    n = Counter(len(p["score_rows"]) for p in ok).most_common(1)[0][0]   # 문항 수 = 가장 많은 표지의 점수 칸 수
    full = [p for p in ok if len(p["score_rows"]) == n]
    t = {"score_rows": [{"item": i + 1, "box": [round(v) for v in med_box([p["score_rows"][i]["box"] for p in full])]} for i in range(n)],
         "name_row": {k: [round(v) for v in med_box([p["name_row"][k] for p in full])] for k in ("name_box", "class_box", "school_box")},
         "total_slot": [round(v) for v in med_box([p["total_slot"] for p in full])], "n_pages": len(full), "of": len(pages)}
    return t


def apply_cover(tpl, page):
    """찾은 것은 그대로, 빠진 것은 양식을 찾은 것 기준으로 옮겨 채운다."""
    res = copy.deepcopy(page)
    filled = []
    # 옮김: 찾은 성명 칸이 있으면 그것, 없으면 찾은 점수 칸 첫 줄. 빈 답안지 PDF와 학생 스캔은 축척이 다를 수
    # 있다(스캐너 배율) → 기준 칸의 너비 비로 늘이고, 점수 칸을 둘 이상 찾았으면 그 사이 거리로 세로 비를 잡는다.
    a = b = None
    if page.get("name_row"):
        a, b = page["name_row"]["name_box"], tpl["name_row"]["name_box"]
    elif page["score_rows"] and page["score_rows"][0]["item"] <= len(tpl["score_rows"]):
        r = page["score_rows"][0]
        a, b = r["box"], tpl["score_rows"][r["item"] - 1]["box"]
    sx = sy = 1.0
    if a is not None and b[2] > b[0]:
        sx = sy = (a[2] - a[0]) / (b[2] - b[0])
    found = [r for r in page["score_rows"] if r["item"] <= len(tpl["score_rows"])]
    if len(found) >= 2:
        t0, t1 = tpl["score_rows"][found[0]["item"] - 1]["box"], tpl["score_rows"][found[-1]["item"] - 1]["box"]
        if t1[1] != t0[1]:
            sy = (found[-1]["box"][1] - found[0]["box"][1]) / (t1[1] - t0[1])
    if abs(sx - 1) < 0.02 and abs(sy - 1) < 0.02:
        sx = sy = 1.0   # 같은 축척(학생 답안지로 만든 양식) — 옮기기만
    if a is None:
        a = b = [0, 0, 0, 0]

    def sh(box):
        return [round(a[0] + (box[0] - b[0]) * sx), round(a[1] + (box[1] - b[1]) * sy),
                round(a[0] + (box[2] - b[0]) * sx), round(a[1] + (box[3] - b[1]) * sy)]
    have = {r["item"]: r for r in page["score_rows"]}
    rows = []
    for t in tpl["score_rows"]:
        if t["item"] in have:
            rows.append(have[t["item"]])
        else:
            rows.append({"item": t["item"], "box": sh(t["box"]), "from_template": True})
            filled.append(f"score:{t['item']}")
    extra = [r for r in page["score_rows"] if r["item"] > len(tpl["score_rows"])]
    if extra:
        rows += extra
        res["check"] = f"점수 칸이 양식({len(tpl['score_rows'])}칸)보다 많음({len(page['score_rows'])}칸)"
    res["score_rows"] = rows
    if not page.get("name_row"):
        res["name_row"] = {k: sh(v) for k, v in tpl["name_row"].items()}
        filled.append("name_row")
    if "total_slot" not in page:
        res["total_slot"] = sh(tpl["total_slot"])
        filled.append("total_slot")
    return res, filled


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layout_pages", nargs="+")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--blank", action="store_true")
    ap.add_argument("--form", help="양식 우선: --blank로 만든 layout.json (칸 구조는 이것, 학생 쪽은 표의 바깥 틀만 찾음)")
    ap.add_argument("--no-apply", action="store_true")
    a = ap.parse_args(argv)
    files = [(Path(f), json.loads(Path(f).read_text(encoding="utf-8"))) for f in a.layout_pages]
    answers = [p for _, d in files for p in d["pages"] if p["kind"] == "answer"]
    covers = [p for _, d in files for p in d["pages"] if p["kind"] == "cover"]
    form = json.loads(Path(a.form).read_text(encoding="utf-8")) if a.form else None
    if form:
        at, ct = form["answer"], form.get("cover")
    else:
        if not answers:
            raise SystemExit("답안 쪽을 하나도 못 찾았다 — 양식을 정할 수 없음")
        at = build_answer_template(answers)
        ct = build_cover_template(covers)
    check = {}
    W = None
    stats = Counter()
    devs = []
    for path, d in files:
        rep = {"found": 0, "template": 0, "unresolved": 0, "pages": {}}
        for p in d["pages"]:
            k = p["kind"]
            if k == "answer" and form:
                fx0, fy0, fx1, fy1 = frame(p)
                asp = (fx1 - fx0) / (fy1 - fy0)
                if at.get("frame_aspect") and abs(asp / at["frame_aspect"] - 1) > ASPECT_TOL:
                    p["resolved"] = {"kind": "other", "reason": "표 모양이 양식과 다름(다른 양식·쪽 누락)"}
                    rep["unresolved"] += 1
                    rep["pages"][str(p["page"])] = "표 모양이 양식과 다름"
                    continue
                r = apply_answer(at, p)
                r["source"] = "form"
                note = None
                if signature(p) == at["signature"]:
                    dev = max_dev(at, p)
                    r["max_dev_px"] = round(dev)
                    devs.append(dev)
                    if dev > DEV_FRAC * (fx1 - fx0):
                        note = f"찾은 안쪽 줄이 양식과 {round(dev)}px 어긋남"
                else:
                    note = f"찾은 칸 구조가 양식과 다름({len(p['bands'])}행/{sum(len(b['answers']) for b in p['bands'])}칸) — 학생 글씨·옅은 줄일 수 있음"
                p["resolved"] = r
                if note:
                    r["reason"] = note
                    rep["template"] += 1
                    rep["pages"][str(p["page"])] = "form: " + note
                else:
                    rep["found"] += 1
            elif k == "answer":
                if signature(p) == at["signature"]:
                    dev = max_dev(at, p)
                    fx0, _, fx1, _ = frame(p)
                    if dev > DEV_FRAC * (fx1 - fx0):   # 학생이 그린 줄 등에 속은 것 — 인쇄된 양식은 모두 같으니 양식으로 바꾼다
                        r = apply_answer(at, p)
                        r["source"] = "template"
                        r["reason"] = f"찾은 칸이 양식과 {round(dev)}px 어긋나 양식으로 바꿈"
                        p["resolved"] = r
                        rep["template"] += 1
                        rep["pages"][str(p["page"])] = "template: " + r["reason"]
                    else:
                        p["resolved"] = {**{x: p[x] for x in ("kind", "table", "bands")}, "source": "found", "max_dev_px": round(dev)}
                        rep["found"] += 1
                        devs.append(dev)
                else:
                    r = apply_answer(at, p)
                    r["source"] = "template"
                    r["reason"] = f"칸 구조가 양식과 다름({len(p['bands'])}행/{sum(len(b['answers']) for b in p['bands'])}칸)"
                    p["resolved"] = r
                    rep["template"] += 1
                    rep["pages"][str(p["page"])] = "template: " + r["reason"]
            elif k == "cover":
                if ct is None:
                    p["resolved"] = {**p, "source": "found"}
                    rep["found"] += 1
                    continue
                r, filled = apply_cover(ct, p)
                r["source"] = "template" if filled else "found"
                if filled:
                    r["filled"] = filled
                    rep["template"] += 1
                    rep["pages"][str(p["page"])] = "template: " + ",".join(filled)
                else:
                    rep["found"] += 1
                if r.get("check"):
                    rep["pages"][str(p["page"])] = r["check"]
                p["resolved"] = r
            else:
                rep["unresolved"] += 1
                rep["pages"][str(p["page"])] = "표지·답안 쪽이 아님"
        check[d["source"]] = rep
        stats.update(found=rep["found"], template=rep["template"], unresolved=rep["unresolved"])
        if not a.no_apply:
            path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    out = {"version": 1, "from_blank": bool(a.blank or (form and form.get("from_blank"))), "answer": at, "cover": ct, "check": check}
    if form and form.get("labels"):
        out["labels"] = form["labels"]
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    if devs:
        print(f"found 쪽의 양식과의 어긋남: 중앙값 {statistics.median(devs):.0f}px · 최대 {max(devs):.0f}px")
    print(f"양식: 칸 {at['signature']} (답안 쪽 {at['n_pages']}/{at['of']}장이 같은 구조) · 표지 양식 {'있음' if ct else '없음'}"
          f" · 쪽 결과 found {stats['found']} / template {stats['template']} / unresolved {stats['unresolved']} → {a.out}")


if __name__ == "__main__":
    main()

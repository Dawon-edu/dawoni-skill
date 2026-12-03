# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""채점 서브에이전트가 쓴 점수(dawoni/grades/<반>/*.json)를 학생 파일에 합치고 검사한다. AI 없음.

사용: uv run merge_grades.py <작업 폴더> --class 1반
 입력: grades/<반>/ 아래 json 파일들(어떤 묶음으로 나눠 썼든 같다):
   {"items": [{"student": 5, "cell": "2-A", "score": 2, "reason": "단위 없음", "review": false, "review_reason": "",
               "ask": "", "ask_cell": "", "elements": [{"id": "R1", "judge": "충족", "phrase": ""}]}]}
   student = 학생 번호(`no`), cell = exam.json의 채점 칸 id. `ask`(까닭 한마디)가 있으면 그 학생 칸의 판독문(ask_cell, 안 쓰면 [판독불가]·
   uncertain이 든 첫 답안 칸)에 `ask`를 달고 그 칸을 검토 필요로 한다 → make_asks.py가 그 칸만 묻는다.
 `elements`(서술 칸, 9단계)는 기준 요소별 판단 — 모르는 기준·판단은 버리고, 모든 기준을 판단한 칸은 점수 합이 칸 점수와 맞는지 보아 어긋나면 `elements_bad`와 검토 필요로 띄운다.
 하는 일: 빈 칸(grade_pack과 같은 판정)은 0점·'무응답'을 넣는다 / 점수가 0~배점 밖·0.5 단위가 아님 → 거부 / 루브릭 기준·단계로 만들 수 없는 점수 →
   받되 검토 필요('루브릭에 없는 점수') / 만점이면 이유를 지움 / 감점인데 이유가 없거나 30자 넘음 → 알림 / 칸이 다 채워진 학생은 status를 graded로.
 같은 학생·칸이 여러 파일에 있으면 나중에 쓴 파일(수정 시각)이 이긴다. 한 파일 안에서 두 번 나오면 거부.
 강사가 고친 칸(by: 강사)은 덮어쓰지 않는다. 학생 칸에 `rescore: true`가 있으면 **그 표시 뒤에 쓴** 점수로만 덮고 표시를 지운다
 (다시 채점 전에 합쳐도 옛 묶음의 점수가 들어가지 않는다).
 강사가 점수를 고칠 때: --teacher 번호,칸,점수,이유[,왜]  (AI 점수는 ai_score에 남고 by: 강사) · 판독을 고쳐 다시 채점할 칸: --rescore 번호,칸
"""
from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from grade_pack import answer_ids, classify, layout_answer_ids, student_views  # noqa: E402
from state_lib import AMBIGUOUS, JUDGES, dawoni_dir, element_points, is_narrative, load_exam, load_students, num, read_json, write_json  # noqa: E402

UNREADABLE = "[판독불가]"
MAX_REASON = 30


def allowed_scores(rc):
    """루브릭 기준으로 만들 수 있는 점수들(기준마다 얻거나 못 얻거나, 단계가 있으면 단계 하나)."""
    options = []
    for k in rc.get("criteria", []):
        opts = {0, k["points"]}
        for lv in k.get("levels") or []:
            opts.add(lv["points"])
        options.append(sorted(opts))
    sums = {0}
    for o in options:
        sums = {a + b for a in sums for b in o}
    return sums


def is_full(score, points):
    return abs(score - points) < 1e-9


def load_items(gdir, rep, cells, band_alias):
    """gdir 아래 json들의 항목을 (학생, 칸) → 항목으로. 나중에 쓴 파일이 이긴다."""
    items = {}
    bad = set()
    # 오래된 파일부터 — 같은 학생·칸이 여러 파일에 있으면 **나중에 쓴 파일**이 이긴다(다시 채점한 묶음이 앞 묶음을 덮는다). 이름 순이 아니다.
    files = sorted(gdir.glob("*.json"), key=lambda f: (f.stat().st_mtime, f.name)) if gdir.exists() else []
    for f in files:
        try:
            lst = read_json(f)["items"]
        except Exception as e:  # noqa: BLE001
            rep["rejected"].append(f"{f.name}: 읽지 못함({e})")
            continue
        seen = {}
        for it in lst:
            if not isinstance(it, dict):
                rep["rejected"].append(f"{f.name}: 항목이 객체가 아님")
                continue
            if isinstance(it.get("student"), str) and it["student"].strip().isdigit():   # "5"처럼 글로 쓴 번호
                it = dict(it, student=int(it["student"]))
            if it.get("cell") not in cells and it.get("cell") in band_alias:   # 점수 칸 줄 이름(band)으로 쓴 것도 받는다
                it = dict(it, cell=band_alias[it["cell"]])
            key = (it.get("student"), it.get("cell"))
            if key in seen:                                   # 한 파일 안에 같은 학생·칸이 두 번 → 어느 쪽도 믿지 않는다
                rep["rejected"].append(f"{f.name}: 학생 {key[0]} 칸 {key[1]}이 두 번 나옴(점수 {seen[key]!r}·{it.get('score')!r})")
                bad.add(key)
                continue
            seen[key] = it.get("score")
            if key in items:
                rep["dup"] += 1
            items[key] = dict(it, _mtime=f.stat().st_mtime)
    for key in bad:
        items.pop(key, None)
    return items


def clean_elements(it, rc, rep, where):
    """채점 항목의 elements → 정리한 목록. 모르는 기준 id·판단은 버린다. 같은 기준이 두 번이면 앞의 것만."""
    ids = {k["id"]: k for k in rc.get("criteria", [])}
    out, seen = [], set()
    raw = it.get("elements")
    if not isinstance(raw, list):
        return out
    for e in raw:
        if not isinstance(e, dict) or e.get("id") not in ids or e.get("judge") not in JUDGES or e["id"] in seen:
            rep["elements_dropped"] += 1
            continue
        seen.add(e["id"])
        rec = {"id": e["id"], "judge": e["judge"], "phrase": " ".join(str(e.get("phrase") or "").split())[:60]}
        pts, other = element_points(ids[e["id"]], e)
        if pts is not None:
            rec["points"] = pts
        if other is not None:
            rec["other"] = other
        out.append(rec)
    return out


def elements_problem(rc, els, score):
    """요소 판단이 점수와 맞는가 — 맞으면 "", 아니면 까닭. 모든 기준을 한 번씩 판단했고 각 점수를 알 때만 따진다(아니면 "" — 표에서는 쓰지 않는다)."""
    ids = {k["id"]: k for k in rc.get("criteria", [])}
    if {e["id"] for e in els} != set(ids):
        return "기준을 다 판단하지 않음" if any(e["judge"] in AMBIGUOUS for e in els) else ""
    pts = [e.get("points") for e in els]
    if any(p is None for p in pts):
        return "점수를 알 수 없는 요소" if any(e["judge"] in AMBIGUOUS for e in els) else ""
    if abs(sum(pts) - score) > 1e-9:
        return f"요소 점수 합 {sum(pts):g}점 ≠ 칸 점수 {score:g}점"
    return ""


def merge(work, cls):
    work = Path(work)
    exam = load_exam(work)
    cells = {c["id"]: c for c in exam["cells"]}
    rub = read_json(dawoni_dir(work) / "rubric.json")
    ids_all = layout_answer_ids(work)
    studs = load_students(work, cls)
    by_no = {s["no"]: s for s in studs}
    rep = {"class": cls, "items": 0, "dup": 0, "blank_auto": 0, "rejected": [], "off_rubric": [], "no_reason": [], "long_reason": [], "asked": 0,
           "graded": 0, "incomplete": [], "kept_teacher": 0, "stale": 0, "elements_bad": [], "no_elements": 0, "elements_dropped": 0}
    band_alias = {c["band"]: c["id"] for c in exam["cells"] if c.get("band") and c["band"] != c["id"]}
    items = load_items(dawoni_dir(work) / "grades" / cls, rep, cells, band_alias)
    # 빈 칸 자동 0점
    for s in studs:
        if s.get("status") == "absent":
            continue
        views = student_views(work, cls, s)
        for c in exam["cells"]:
            if classify(work, cls, s, c, answer_ids(c, ids_all), views) == "blank":
                key = (s["no"], c["id"])
                if key not in items:
                    items[key] = {"student": s["no"], "cell": c["id"], "score": 0, "reason": "무응답", "_auto": True}
                    rep["blank_auto"] += 1
    changed = {}
    for (no, cid), it in items.items():
        rep["items"] += 1
        s = by_no.get(no)
        c = cells.get(cid)
        if s is None or c is None:
            rep["rejected"].append(f"학생 {no} 칸 {cid}: 없는 학생 또는 칸")
            continue
        sc = num(it.get("score"))
        if sc is None or sc < 0 or sc > c["points"] or (sc * 2) != int(sc * 2):
            rep["rejected"].append(f"학생 {no} 칸 {cid}: 점수 {it.get('score')!r}가 0~{c['points']}(0.5 단위)가 아님")
            continue
        old = (s.get("cells") or {}).get(cid) or {}
        if old.get("by") == "강사" and not old.get("rescore"):
            rep["kept_teacher"] += 1
            continue
        if old.get("rescore") and not it.get("_auto") and it.get("_mtime", 0) <= Path(s["_file"]).stat().st_mtime:
            rep["stale"] += 1                                  # 다시 채점하라고 표시한 뒤에 쓴 점수가 아니다 → 옛 점수로 덮지 않는다
            continue
        rec = {"score": sc, "reason": "" if is_full(sc, c["points"]) else str(it.get("reason") or "").strip(), "memo": str(it.get("memo") or ""),
               "review": bool(it.get("review")), "review_reason": str(it.get("review_reason") or ""), "by": "AI"}
        if rec["reason"] and len(rec["reason"]) > MAX_REASON:
            rep["long_reason"].append(f"{no}:{cid}")
        if not rec["reason"] and not is_full(sc, c["points"]):
            rep["no_reason"].append(f"{no}:{cid}")
        if sc not in allowed_scores(rub["cells"][cid]):
            rec["review"] = True
            rec["review_reason"] = (rec["review_reason"] + ", " if rec["review_reason"] else "") + "루브릭에 없는 점수"
            rep["off_rubric"].append(f"{no}:{cid}={sc}")
        els = clean_elements(it, rub["cells"][cid], rep, f"{no}:{cid}")
        if els:
            rec["elements"] = els
            problem = elements_problem(rub["cells"][cid], els, sc)
            if problem:                                   # 요소 판단과 점수가 어긋남 → 어느 쪽도 믿지 않고 검토 필요(표에서도 뺀다)
                rec["elements_bad"] = problem
                rec["review"] = True
                rec["review_reason"] = (rec["review_reason"] + ", " if rec["review_reason"] else "") + "요소 판단과 점수가 안 맞음"
                rep["elements_bad"].append(f"{no}:{cid}")
        elif is_narrative(rub["cells"][cid]) and not it.get("_auto") and not rec.get("review_reason", "").startswith("루브릭에 없는"):
            rep["no_elements"] += 1
        for a in answer_ids(c, ids_all):                       # 다시 채점하면 앞 채점이 단 물음은 지운다
            if a in (s.get("transcript") or {}):
                s["transcript"][a].pop("ask", None)
        ask = str(it.get("ask") or "").strip()
        if ask:
            tr = s.setdefault("transcript", {})
            aid = it.get("ask_cell")
            if aid not in tr:
                cands = [a for a in answer_ids(c, ids_all) if a in tr]
                aid = next((a for a in cands if UNREADABLE in tr[a].get("text", "") or tr[a].get("uncertain")), cands[0] if cands else None)
            if aid:
                tr[aid]["ask"] = ask
                rec["review"] = True
                rec["review_reason"] = (rec["review_reason"] + ", " if rec["review_reason"] else "") + "읽기에 따라 점수가 달라짐"
                rep["asked"] += 1
        s.setdefault("cells", {})[cid] = rec
        changed[no] = s
    for s in studs:
        if s.get("status") == "absent":
            continue
        have = [c["id"] for c in exam["cells"] if num(((s.get("cells") or {}).get(c["id"]) or {}).get("score")) is not None]
        if len(have) == len(exam["cells"]):
            if s.get("status") != "graded":
                rep["graded"] += 1
            s["status"] = "graded"
        else:
            rep["incomplete"].append(f"{s['no']}:{len(exam['cells']) - len(have)}칸 빠짐")
        changed[s["no"]] = s
    for s in changed.values():
        rec = {k: v for k, v in s.items() if k != "_file"}
        write_json(s["_file"], rec)
    return rep


def teacher_set(work, cls, no, cid, score, reason, why=""):
    """강사가 점수를 고쳤다: AI 점수는 ai_score에 남기고 by: 강사. 같은 칸은 merge가 덮어쓰지 않는다."""
    exam = load_exam(work)
    cell = {c["id"]: c for c in exam["cells"]}[cid]
    s = next(x for x in load_students(work, cls) if x["no"] == no)
    old = (s.get("cells") or {}).get(cid) or {}
    sc = float(score)
    sc = int(sc) if sc == int(sc) else sc
    if sc < 0 or sc > cell["points"] or sc * 2 != int(sc * 2):
        raise SystemExit(f"점수 {score}가 0~{cell['points']}(0.5 단위)가 아님")
    reason = reason or old.get("reason", "")   # 이유를 안 주면(점수만 정함·그대로 둠) 지금 이유를 그대로
    rec = {"score": sc, "reason": "" if is_full(sc, cell["points"]) else reason, "memo": why, "review": False, "review_reason": "", "by": "강사",
           "ai_score": old.get("ai_score", old.get("score"))}
    s.setdefault("cells", {})[cid] = rec
    for a in answer_ids(cell, layout_answer_ids(work)):     # 강사가 점수를 정했으니 그 칸의 물음은 더 묻지 않는다
        if a in (s.get("transcript") or {}):
            s["transcript"][a].pop("ask", None)
    write_json(s["_file"], {k: v for k, v in s.items() if k != "_file"})


def accept_rest(work, cls):
    """검토 필요로 남은 칸을 모두 지금 점수 그대로 강사가 정한 것으로 한다(강사가 "남은 것은 다 그대로"라고 할 때). 바꾼 칸 수를 돌려준다."""
    n = 0
    for s in load_students(work, cls):
        for cid, c in list((s.get("cells") or {}).items()):
            if c.get("review") and c.get("by") != "강사" and c.get("score") is not None:
                teacher_set(work, cls, s["no"], cid, c["score"], c.get("reason", ""), "그대로")
                n += 1
    return n


def mark_rescore(work, cls, no, cid):
    """판독을 고친 칸: 다음 채점 때 다시 채점하도록 rescore를 단다(grade_pack --only-needed가 고른다). 강사 점수 칸도 다시 채점하려면 by를 AI로 되돌린다."""
    s = next(x for x in load_students(work, cls) if x["no"] == no)
    c = (s.get("cells") or {}).get(cid)
    if c is None:
        return
    c["rescore"] = True
    if c.get("by") == "강사":
        c["by"] = "AI"
    write_json(s["_file"], {k: v for k, v in s.items() if k != "_file"})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--class", dest="cls", required=True)
    ap.add_argument("--teacher", help="번호,칸,점수,이유[,왜]")
    ap.add_argument("--rescore", help="번호,칸")
    ap.add_argument("--accept-rest", action="store_true", help="검토 필요로 남은 칸을 모두 지금 점수 그대로 확정")
    a = ap.parse_args(argv)
    if a.accept_rest:
        print(f"{a.cls}: 검토 필요 {accept_rest(a.work, a.cls)}칸을 지금 점수 그대로 확정했습니다.")
        return 0
    if a.teacher:
        p = [x.strip() for x in a.teacher.split(",", 4)]
        teacher_set(a.work, a.cls, int(p[0]), p[1], p[2], p[3] if len(p) > 3 else "", p[4] if len(p) > 4 else "")
        print("강사 점수를 적었습니다.")
        return 0
    if a.rescore:
        p = [x.strip() for x in a.rescore.split(",")]
        mark_rescore(a.work, a.cls, int(p[0]), p[1])
        print("다시 채점할 칸으로 표시했습니다.")
        return 0
    r = merge(a.work, a.cls)
    print(f"{a.cls}: 점수 {r['items']}개(빈 칸 자동 {r['blank_auto']}) · 채점 끝난 학생 {r['graded']}명 · 거부 {len(r['rejected'])} · 루브릭에 없는 점수 {len(r['off_rubric'])}"
          f" · 이유 없는 감점 {len(r['no_reason'])} · 긴 이유 {len(r['long_reason'])} · 물을 칸 {r['asked']} · 빠진 학생 {len(r['incomplete'])} · 강사 점수 유지 {r['kept_teacher']}"
          + (f" · 여러 파일에 같은 칸 {r['dup']}(나중 파일을 씀)" if r["dup"] else "")
          + (f" · 다시 채점 기다림 {r['stale']}(옛 점수는 안 씀)" if r["stale"] else ""))
    for k in ("rejected", "off_rubric", "no_reason", "long_reason", "incomplete"):
        if r[k]:
            print(f"  {k}: {r[k][:12]}")
    return 1 if r["rejected"] else 0


if __name__ == "__main__":
    sys.exit(main())

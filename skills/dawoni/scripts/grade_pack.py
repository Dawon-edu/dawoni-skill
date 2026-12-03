# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""채점 서브에이전트에게 줄 '채점 묶음' 글 한 장을 만든다. AI 없음.

사용: uv run grade_pack.py <작업 폴더> --class 1반 --cells 2-A,2-B [--students 3,5,7] [--only-needed] -o pack.md
 칸 묶음(--cells)과 학생 묶음(--students)을 아무렇게나 고를 수 있다 — 안 주면 모든 칸·모든 학생.
 내용: 칸마다 정답·기준·인정 표현·흔한 오답·규칙(rubric.json) + 학생마다 판독문(transcript, 칸 id는 답안 칸 `3-1#2`)·uncertain.
 빈 칸(views의 blank 목록에 든 칸 = 글씨 없음)은 채점 대상에서 빼고 "자동 0점"으로 적는다 — merge_grades.py가 0점·'무응답'을 직접 넣는다.
 판독문이 빈 글인데 blank 목록에 없는 칸은 "그림 확인"으로 적는다(채점 AI가 crop.py로 보고 정한다).
 dawoni/cases.json(애매한 판단의 줄 목록)이 있으면 묶음 끝에 '앞선 판단(참고)'으로 붙인다(9단계).
 --only-needed: 이미 채점된 칸(cells[칸 id].score가 있고 rescore가 아닌 것)은 뺀다(이어 하기·고친 칸만 다시).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import dawoni_dir, is_narrative, load_exam, load_students, read_json  # noqa: E402

UNREADABLE = "[판독불가]"


def answer_ids(cell, layout_ids):
    """채점 칸(band 한 줄) → 답안 칸 id 목록. band가 없으면 칸 id를 그대로."""
    band = cell.get("band") or cell["id"]
    return [a for a in layout_ids if a == band or a.startswith(band + "#")]


def layout_answer_ids(work):
    lay = read_json(dawoni_dir(work) / "layout.json")
    out = []
    for b in lay["answer"]["bands"]:
        out += [a["id"] for a in b["answers"]]
    return out


def student_views(work, cls, s):
    """학생의 views/<반>/NNN_views.json (없으면 None) — blank 목록과 답안 쪽 번호."""
    sc = s.get("scan") or {}
    if not sc.get("pages") or not sc.get("pages_dir"):
        return None
    sj = Path(work) / sc["pages_dir"] / "students.json"
    if not sj.exists():
        return None
    for x in read_json(sj)["students"]:
        if x["pages"][0] == sc["pages"][0]:
            p = dawoni_dir(work) / "views" / cls / f"{x['index']:03d}_views.json"
            return read_json(p) if p.exists() else None
    return None


def classify(work, cls, s, cell, ids, views):
    """학생·칸 → 'blank'(자동 0점) | 'check'(빈 판독문인데 빈 칸 판정에 없음) | 'grade'."""
    tr = s.get("transcript") or {}
    blank = set((views or {}).get("blank") or [])
    texts = [(tr.get(a) or {}).get("text") for a in ids]
    if all(t is not None and t.strip() == "" for t in texts):
        if views is not None and all(a in blank for a in ids):
            return "blank"
        return "check"
    return "grade"


def fmt_cell(cid, c, pts, band=None):
    out = [f"## 칸 {cid} (배점 {pts})" + (f" — 항목의 cell에는 `{cid}`를 쓴다(그림 칸 id는 `{band}`, crop.py용)" if band else "")]
    out.append(f"정답: {c.get('answer', '')}")
    if c.get("no_partial"):
        out.append("부분점수 없음 — 점수를 나누지 않는다(만점 아니면 0점).")
    out.append("기준:")
    for k in c.get("criteria", []):
        line = f"- {k['id']} ({k['points']}점) {k.get('desc', '')}"
        if k.get("accept"):
            line += " · 인정: " + " / ".join(k["accept"])
        if k.get("lost_reason"):
            line += f" · 못 얻으면 이유: 「{k['lost_reason']}」"
        out.append(line)
        for lv in k.get("levels") or []:
            out.append(f"    - 단계 {lv['points']}점: {lv.get('desc', '')}")
    for w in c.get("common_wrong") or []:
        out.append(f"흔한 오답: {w.get('case')} → 이유 「{w.get('reason')}」" + (f", {w['points']}점" if "points" in w else ""))
    for r in c.get("rules") or []:
        out.append(f"규칙: {r}")
    return out


def cases_text(work, cell_ids):
    """앞선 판단(9단계, 참고용) — 첫 반에서 (칸, 기준)마다 애매한 답을 어느 쪽으로 판단했나와 학생 표현 예. 같은 기준을 같은 눈으로 보라는 뜻이고, 따르도록 강제하지 않는다."""
    p = dawoni_dir(work) / "cases.json"
    if not p.exists():
        return []
    out = []
    for l in read_json(p).get("lines", []):
        if l.get("cell") in cell_ids and l.get("shown"):
            parts = []
            for r in l["rows"]:
                ex = " / ".join(f"“{x}”" for x in r["examples"][:2])
                parts.append(f"{'인정' if r['side'] == '인정' else '인정 안 함'} {r['count']}명" + (f"({ex})" if ex else ""))
            out.append(f"- 칸 {l['cell']} · 기준 {l['crit']}: 첫 반에서 " + " · ".join(parts))
    if not out:
        return []
    return ["## 앞선 판단 (참고) — 같은 기준은 같은 눈으로", "", *out, "",
            "위는 앞서 채점에서 애매하게 본 답과 판단이다. 비슷하게 부족한 답은 비슷하게 판단하되, 이 답의 실제 내용과 기준으로 네가 정한다.", ""]


def build(work, cls, cells=None, students=None, only_needed=False):
    work = Path(work)
    exam = load_exam(work)
    rub = read_json(dawoni_dir(work) / "rubric.json")
    ids_all = layout_answer_ids(work)
    all_studs = load_students(work, cls)
    studs = [s for s in all_studs if students is None or s["no"] in students]
    cell_list = [c for c in exam["cells"] if cells is None or c["id"] in cells]
    lines = [f"# 채점 묶음 — {cls}", ""]
    pdirs = sorted({(x.get("scan") or {}).get("pages_dir") for x in studs if (x.get("scan") or {}).get("pages_dir")})
    if pdirs:
        lines += [f"쪽 그림 폴더(crop.py용): {', '.join(pdirs)} — 학생 옆 '쪽 N'이 그 학생의 답안 쪽. 칸 id는 아래 '칸' 제목의 band(점수 칸 한 줄) 이름.", ""]
    autos = {}
    n_items = 0
    asked = [q for q in rub.get("asked", []) if q.get("answer") and q.get("cell") in ([c["id"] for c in cell_list] + ["all"])]
    for c in cell_list:
        cid = c["id"]
        rc = rub["cells"].get(cid)
        if rc is None:
            raise SystemExit(f"rubric.json에 칸 {cid}가 없습니다")
        lines += fmt_cell(cid, rc, c["points"], c.get("band"))
        if is_narrative(rc):
            lines.append("요소 판단: 이 칸은 항목에 `elements`를 쓴다 — 기준마다 `{\"id\": 기준 id, \"judge\": 충족|애매-인정|애매-불인정|없음, \"phrase\": 애매할 때 판단을 가른 학생 표현(판독문에서 그대로 20자 안팎)}`. 점수는 이 판단과 맞아야 한다(grade.md 2절).")
        if rc.get("count_by_sign"):
            lines.append("기호 개수: 이 칸은 스크립트가 기호를 하나씩 세어 점수를 정한다 — 너는 개수를 세지 말고 읽은 기호가 흐린 곳만 `review`로 표시한다(점수는 대략 써라, 스크립트가 덮어쓴다).")
        for q in asked:
            if q["cell"] in (cid, "all"):
                lines.append(f"강사의 답: {q['question']} → {q['answer']}")
        aids = answer_ids(c, ids_all)
        lines.append("")
        lines.append("### 답안")
        for s in studs:
            if only_needed:
                cc = (s.get("cells") or {}).get(cid) or {}
                if cc.get("score") is not None and not cc.get("rescore"):
                    continue
            views = student_views(work, cls, s)
            kind = classify(work, cls, s, c, aids, views)
            if kind == "blank":
                autos.setdefault(cid, []).append(s["no"])
                continue
            tr = s.get("transcript") or {}
            page = (views or {}).get("page")
            head = f"- 학생 {s['no']}" + (f" (그림: 쪽 {page})" if page else "")
            if kind == "check":
                lines.append(head + " | (판독문이 빈 칸인데 빈 칸 판정에는 없음 — 그림을 보고 정한다)")
                n_items += 1
                continue
            parts = []
            for a in aids:
                t = (tr.get(a) or {}).get("text", "")
                u = (tr.get(a) or {}).get("uncertain") or []
                tag = f"[{a}] " if len(aids) > 1 else ""
                body = t.replace("\n", "\n    ")
                parts.append(f"{tag}{body}" + (f"\n    (짐작으로 읽음: {' · '.join(u)})" if u else ""))
            lines.append(head + " | " + "\n    ".join(parts))
            n_items += 1
        if autos.get(cid):
            lines.append(f"(빈 칸 — 자동 0점, 채점하지 않는다: 학생 {', '.join(str(x) for x in autos[cid])})")
        lines.append("")
    if cell_list:
        lines += cases_text(work, [c["id"] for c in cell_list])
    return "\n".join(lines), n_items, autos


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--class", dest="cls", required=True)
    ap.add_argument("--cells")
    ap.add_argument("--students")
    ap.add_argument("--only-needed", action="store_true")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    cells = a.cells.split(",") if a.cells else None
    studs = [int(x) for x in a.students.split(",")] if a.students else None
    text, n, autos = build(a.work, a.cls, cells, studs, a.only_needed)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(text, encoding="utf-8")
    print(f"{a.cls}: 채점할 답 {n}개(자동 0점 {sum(len(v) for v in autos.values())}개 따로) → {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

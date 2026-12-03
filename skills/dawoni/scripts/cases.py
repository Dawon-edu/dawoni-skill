# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""유형 목록 — 서술 칸에서 기준에 딱 맞지 않아 판단한 답의 유형(채점이 항목의 `type`에 붙인 짧은 말)을 모아 같은 유형은 같은 점수로 맞춘다. AI 없음.

사용: uv run cases.py <작업 폴더>                       유형 목록을 새로 모으고(dawoni/cases.json) 같은 유형의 점수를 맞춘다. 표를 출력한다.
      uv run cases.py <작업 폴더> --apply               cases.json의 점수를 학생 파일에 적용만(finish가 합치기 뒤에 부른다)
      uv run cases.py <작업 폴더> --merge "칸;옛 유형 말;새 유형 말"   비슷한 유형 말을 한 말로 합친다(대화의 AI가 목록을 보고 한다 — 채점자들이 붙인 말은 제각각이라). 합친 말은 cases.json의 aliases에 남아 다시 합쳐도 유지된다.
      uv run cases.py <작업 폴더> --set "칸;유형;점수"   강사가 그 유형의 점수를 정한다 — 그 유형의 모든 칸이 바뀐다(by: 강사). --dry는 세기만.
 맞추는 법: 같은 (칸, 유형)인데 점수가 다르면 **많은 쪽**(같으면 높은 쪽)으로. 고친 칸에는 `type_from`(원래 점수)을 남긴다. 다시 채점하지 않는다.
 강사가 정한 칸은 맞추지 않는다. --set은 강사가 한 학생 칸을 따로 정한 것(fix --teacher)을 덮지 않는다.
 cases.json: {"cases": [{"cell", "type", "score", "points", "count", "teacher", "new", "scores": {"점수": 수}}]}
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import dawoni_dir, load_classes, load_exam, load_students, num, read_json, write_json  # noqa: E402


def fmt(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def load_aliases(work):
    p = dawoni_dir(work) / "cases.json"
    return {tuple(a["from"]): a["to"] for a in (read_json(p).get("aliases", []) if p.exists() else [])}


def typed_cells(work):
    """[(반, 학생 dict, 칸 id, 칸 dict)] — type이 붙은 칸. 합친 말(aliases)은 새 말로 바꿔 담는다(저장은 save가)."""
    aliases = load_aliases(work)
    out = []
    for cls in load_classes(work):
        for s in load_students(work, cls):
            for cid, c in (s.get("cells") or {}).items():
                if c.get("type") and num(c.get("score")) is not None:
                    if (cid, c["type"]) in aliases:
                        c["type"] = aliases[(cid, c["type"])]
                        s["_dirty"] = True
                    out.append((cls, s, cid, c))
    return out


def pick_target(counter):
    best = max(counter.values())
    return max(k for k, v in counter.items() if v == best)


def save(s):
    s.pop("_dirty", None)
    write_json(s["_file"], {k: v for k, v in s.items() if k != "_file"})


def apply_cases(work):
    """cases.json의 점수로 학생 칸을 맞춘다(강사가 정한 칸은 건드리지 않는다). 바꾼 칸 수."""
    p = dawoni_dir(work) / "cases.json"
    if not p.exists():
        return 0
    want = {(c["cell"], c["type"]): c["score"] for c in read_json(p).get("cases", [])}
    exam = load_exam(work)
    full = {c["id"]: c["points"] for c in exam["cells"]}
    n = 0
    seen = {}
    all_typed = typed_cells(work)
    for cls, s, cid, c in all_typed:
        t = want.get((cid, c["type"]))
        if t is None or c.get("by") == "강사" or abs(c["score"] - t) < 1e-9:
            continue
        c["type_from"] = c["score"]
        c["score"] = t
        if abs(t - full[cid]) < 1e-9:
            c["reason"] = ""
        elif not c.get("reason"):
            c["reason"] = next((o.get("reason") for _, _, k, o in typed_cells(work) if k == cid and o.get("type") == c["type"] and o.get("reason")), "") or "유형에 맞춤"
        seen[s["_file"]] = (s, True)
        n += 1
    for s, _ in seen.values():
        save(s)
    for _, s, _, _ in all_typed:
        if s.get("_dirty"):
            save(s)
    return n


def build(work):
    p = dawoni_dir(work) / "cases.json"
    old = {(c["cell"], c["type"]): c for c in (read_json(p).get("cases", []) if p.exists() else [])}
    full = {c["id"]: c["points"] for c in load_exam(work)["cells"]}
    groups = {}
    for cls, s, cid, c in typed_cells(work):
        key = (cid, c["type"])
        g = groups.setdefault(key, Counter())
        g[c.get("type_from", c["score"]) if c.get("type_from") is not None and key in old and abs(old[key]["score"] - c["score"]) < 1e-9 else c["score"]] += 1
    cases = []
    for key, g in sorted(groups.items()):
        cid, t = key
        o = old.get(key)
        score = o["score"] if o else pick_target(g)
        cases.append({"cell": cid, "type": t, "score": score, "points": full.get(cid), "count": sum(g.values()), "teacher": bool(o and o.get("teacher")),
                      "new": o is None, "scores": {fmt(k): v for k, v in sorted(g.items())}})
    prev = read_json(p) if p.exists() else {}
    write_json(p, {"cases": cases, "aliases": prev.get("aliases", [])})
    changed = apply_cases(work)
    return cases, changed


def teacher_set_case(work, spec, dry=False):
    from merge_grades import teacher_set
    cid, t, sc = [x.strip() for x in spec.split(";", 2)]
    p = dawoni_dir(work) / "cases.json"
    cases = read_json(p).get("cases", []) if p.exists() else []
    hit = [c for c in cases if c["cell"] == cid and c["type"] == t] or [c for c in cases if c["cell"] == cid and t in c["type"]]
    if len(hit) != 1:
        raise SystemExit(f"그런 유형을 하나로 정하지 못했습니다: 칸 {cid} '{t}' (cases.json의 유형 말을 그대로)")
    case = hit[0]
    score = float(sc)
    score = int(score) if score == int(score) else score
    if score < 0 or score > (case.get("points") or score) or score * 2 != int(score * 2):
        raise SystemExit(f"점수 {sc}가 0~{case.get('points')}(0.5 단위)가 아님")
    allc = [(cls, s, c) for cls, s, k, c in typed_cells(work) if k == cid and c["type"] == case["type"]]
    # 강사가 그 학생 칸 하나를 따로 정한 것(fix --teacher)은 유형 결정으로 덮지 않는다 — "남은 것은 다 그대로"(memo 그대로)·앞선 유형 결정은 덮는다
    mine = [(cls, s, c) for cls, s, c in allc if c.get("by") == "강사" and c.get("memo") != "그대로" and not str(c.get("memo") or "").startswith("유형 「")]
    targets = [x for x in allc if x not in mine]
    if mine:
        print(f"  강사가 따로 정한 {len(mine)}칸은 그대로 둡니다: " + ", ".join(f"{cls} {s['no']}번" for cls, s, _ in mine[:6]) + (" …" if len(mine) > 6 else ""))
    moves = Counter((fmt(c["score"]), fmt(score)) for _, _, c in targets if abs(c["score"] - score) > 1e-9)
    for (a, b), n in sorted(moves.items()):
        print(f"  {cid} 「{case['type']}」: {a}점 → {b}점 {n}칸")
    if dry:
        print("(세기만 했습니다)")
        return 0
    for cls, s, c in targets:
        teacher_set(work, cls, s["no"], cid, score, c.get("reason", ""), f"유형 「{case['type']}」을 강사가 {fmt(score)}점으로")
    # teacher_set이 type을 지우므로 다시 붙인다
    for cls, s, c in targets:
        s2 = next(x for x in load_students(work, cls) if x["no"] == s["no"])
        s2["cells"][cid]["type"] = case["type"]
        save(s2)
    case["score"], case["teacher"] = score, True
    write_json(p, {"cases": cases, "aliases": read_json(p).get("aliases", [])})
    print(f"유형 「{case['type']}」 {len(targets)}칸을 {fmt(score)}점으로 정했습니다(강사 결정).")
    return 0


def merge_types(work, spec):
    cid, old, new = [x.strip() for x in spec.split(";", 2)]
    p = dawoni_dir(work) / "cases.json"
    data = read_json(p) if p.exists() else {}
    al = data.get("aliases", [])
    al = [a for a in al if tuple(a["from"]) != (cid, old)] + [{"from": [cid, old], "to": new}]
    data["aliases"] = al
    # 합친 유형의 점수는 처음부터 다시 정한다(강사가 정한 유형이면 그 점수를 둔다)
    data["cases"] = [c for c in data.get("cases", []) if not (c["cell"] == cid and c["type"] in (old, new) and not c.get("teacher"))]
    write_json(p, data)
    cases_, changed = build(work)
    print(f"유형 「{old}」을 「{new}」로 합쳤습니다 — 점수가 달랐던 {changed}칸을 맞춤")
    return 0


def table(cases):
    lines = []
    for c in cases:
        mark = " (새)" if c.get("new") else ""
        lines.append(f"{c['cell']} · {c['type']} · {fmt(c['score'])}/{fmt(c['points'])}점 · {c['count']}칸{' · 강사가 정함' if c.get('teacher') else ''}{mark}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--set")
    ap.add_argument("--merge")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.merge:
        return merge_types(a.work, a.merge)
    if a.set:
        return teacher_set_case(a.work, a.set, a.dry)
    if a.apply:
        print(f"유형 목록으로 맞춘 칸 {apply_cases(a.work)}개")
        return 0
    cases, changed = build(a.work)
    print(f"유형 {len(cases)}개 · 점수가 달랐던 {changed}칸을 많은 쪽(같으면 높은 쪽)으로 맞춤")
    for l in table(cases):
        print("  " + l)
    return 0


if __name__ == "__main__":
    sys.exit(main())

# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""애매한 판단을 줄로 묶어 강사에게 알릴 표를 만든다 — (칸, 루브릭의 기준 요소, 인정|불인정). AI 없음. (9단계)

채점은 서술 칸마다 기준 요소별로 판단(충족·애매-인정·애매-불인정·없음)을 학생 칸의 `elements`에 남긴다. 이 스크립트는 그중 **애매한 것**만 모아
(칸, 기준) 짝으로 묶고, 짝마다 인정한 쪽·안 한 쪽을 나란히 놓은 표(10줄까지)를 만든다. 표는 **AI가 애매하게 본 곳과 그때 어떻게 했는지를 알리는 안내**다 —
줄을 뒤집어 점수를 바꾸지 않는다(8·9단계 실측: 줄 안에서 강사 점수가 갈려 뒤집으면 일치율이 오르지 않았다). 고치려면 칸별로("○반 ○○ 2번 (A) 1점으로") 또는 본보기 규칙으로.

사용: uv run cases.py <작업 폴더>        표를 새로 만들고(dawoni/cases.json) 출력한다. 점수는 바꾸지 않는다.
      uv run cases.py <작업 폴더> --apply  애매한 칸의 검토 필요 표시("애매: …")만 맞춘다(finish가 합치기 뒤에 부른다).
 애매한 요소가 있는 칸은 검토 필요가 된다("애매: 기준의 짧은 말"). 표에 안 든 한두 명짜리(`--min`, 기본 3칸 미만)도 마찬가지.
 표시는 강사가 그 칸을 정하거나("남은 것은 다 그대로") 할 때만 풀린다(강사 칸은 표시를 달지 않는다).
 cases.json: {"min", "max_rows", "lines": [{"cell", "crit", "word", "total", "rows": [{"side", "count", "delta", "examples", "who"}], "lean", "new", "changed", "shown"}], "small": {"pairs", "cells"}, "hidden"}
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import AMBIGUOUS, crit_word, dawoni_dir, display_names, load_classes, load_exam, load_students, num, read_json, write_json  # noqa: E402

MIN_PAIR = 3
MAX_ROWS = 10
SIDE = {"애매-인정": "인정", "애매-불인정": "불인정"}
AMB_RE = re.compile(r"(?:, )?애매: [^,]*")


def fmt(v):
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def save(s):
    write_json(s["_file"], {k: v for k, v in s.items() if k != "_file"})


def all_students(work):
    return [(cls, s) for cls in load_classes(work) for s in load_students(work, cls)]


def amb_entries(work):
    """애매한 요소 [(반, 학생, 칸 id, 칸 dict, 요소 dict)] — 강사가 정한 칸·요소가 점수와 안 맞는 칸·점수를 모르는 요소는 뺀다."""
    out = []
    for cls, s in all_students(work):
        for cid, c in (s.get("cells") or {}).items():
            if c.get("by") == "강사" or c.get("elements_bad") or num(c.get("score")) is None:
                continue
            for e in c.get("elements") or []:
                if e.get("judge") in AMBIGUOUS and num(e.get("points")) is not None and num(e.get("other")) is not None:
                    out.append((cls, s, cid, c, e))
    return out


def load_cases(work):
    p = dawoni_dir(work) / "cases.json"
    return read_json(p) if p.exists() else {}


def examples_of(phrases, n=3):
    """서로 다른 학생 표현 n개까지 — 같은 말은 한 번만, 고르게 흩어서."""
    seen, uniq = set(), []
    for p in phrases:
        key = "".join(p.split())
        if p and key not in seen:
            seen.add(key)
            uniq.append(p)
    if len(uniq) <= n:
        return uniq
    step = (len(uniq) - 1) / (n - 1)
    return [uniq[round(i * step)] for i in range(n)]


def words_of(work):
    rub = read_json(dawoni_dir(work) / "rubric.json")
    return {(cid, k["id"]): crit_word(k) for cid, rc in rub["cells"].items() for k in rc.get("criteria", [])}


def set_review_marks(work):
    """학생 칸의 "애매: …" 검토 표시를 지금 상태에 맞게 다시 단다 — 아직 강사가 안 본(결정이 없는) 애매한 요소가 있으면 검토 필요. 바꾼 칸 수."""
    words = words_of(work)
    n = 0
    for cls, s in all_students(work):
        dirty = False
        for cid, c in (s.get("cells") or {}).items():
            if not c.get("elements") or c.get("by") == "강사":
                if c.get("amb") and c.get("by") == "강사":
                    c.pop("amb", None)
                    dirty = True
                continue
            open_ = [e for e in c["elements"] if e.get("judge") in AMBIGUOUS and num(e.get("points")) is not None] if not c.get("elements_bad") else []
            before = (bool(c.get("review")), c.get("review_reason", ""), bool(c.get("amb")))
            reason = AMB_RE.sub("", c.get("review_reason") or "").strip(", ").strip()
            review = bool(c.get("review"))
            if c.get("amb"):
                review = bool(reason)
            if open_:
                reason = (reason + ", " if reason else "") + "애매: " + words.get((cid, open_[0]["id"]), open_[0]["id"]).replace(",", " ")
                review = True
                c["amb"] = True
            else:
                c.pop("amb", None)
            c["review"], c["review_reason"] = review, reason
            if before != (review, reason, bool(c.get("amb"))):
                dirty = True
                n += 1
        if dirty:
            save(s)
    return n


def apply_cases(work):
    """애매한 칸의 검토 표시를 지금 상태에 맞게 다시 단다(여러 번 불러도 같다). 바꾼 칸 수."""
    return set_review_marks(work)


def build(work, min_pair=MIN_PAIR, max_rows=MAX_ROWS):
    """애매한 판단을 (칸, 기준) 짝으로 묶어 표를 만든다 → (줄 목록, cases dict). 점수는 바꾸지 않는다(검토 표시만 맞춘다)."""
    words = words_of(work)
    prev = load_cases(work)
    old = {(l["cell"], l["crit"]): l for l in prev.get("lines", [])}
    first = not old                                  # 처음 만드는 표(또는 8단계 모양의 옛 cases.json)는 "(새)"를 달지 않는다
    pairs = {}
    for cls, s, cid, c, e in amb_entries(work):
        pairs.setdefault((cid, e["id"]), {"인정": [], "불인정": []})[SIDE[e["judge"]]].append((cls, s["no"], e, c))
    lines = []
    for (cid, crit), sides in pairs.items():
        total = sum(len(v) for v in sides.values())
        rows = []
        for side in ("인정", "불인정"):
            ent = sides[side]
            if ent:
                deltas = [abs(e["other"] - e["points"]) for _, _, e, _ in ent]
                rows.append({"side": side, "count": len(ent), "delta": max(set(deltas), key=deltas.count),
                             "examples": examples_of([e.get("phrase", "") for _, _, e, _ in ent]), "who": [[cls, no] for cls, no, _, _ in ent]})
        n_in, n_out = len(sides["인정"]), len(sides["불인정"])
        lean = "인정" if n_in > n_out else "불인정" if n_out > n_in else "갈림"
        o = old.get((cid, crit))
        lines.append({"cell": cid, "crit": crit, "word": words.get((cid, crit), crit), "total": total, "rows": rows, "lean": lean,
                      "new": not first and o is None, "changed": bool(o and o.get("lean") != lean), "shown": False})
    lines.sort(key=lambda l: (-l["total"], l["cell"], l["crit"]))
    used = 0
    small_pairs = small_cells = 0
    for l in lines:
        if l["total"] < min_pair:
            small_pairs += 1
            small_cells += l["total"]
            continue
        if used + len(l["rows"]) <= max_rows:
            l["shown"] = True
            used += len(l["rows"])
    cases = {"min": min_pair, "max_rows": max_rows, "lines": lines, "small": {"pairs": small_pairs, "cells": small_cells}, "hidden": sum(1 for l in lines if l["total"] >= min_pair and not l["shown"])}
    write_json(dawoni_dir(work) / "cases.json", cases)
    set_review_marks(work)
    return lines, cases


def table(work, cases):
    """강사에게 보이는 표(글). 칸 이름은 시험지의 이름으로, 기준은 짧은 말로."""
    names = display_names(work)
    out = []
    n = 0
    for l in cases["lines"]:
        if not l["shown"]:
            continue
        n += 1
        mark = " (새)" if l.get("new") else " (첫 반과 다르게 기움)" if l.get("changed") else ""
        for i, r in enumerate(l["rows"]):
            ex = " / ".join(f"“{x}”" for x in r["examples"])
            what = f"인정함 (+{fmt(r['delta'])}점)" if r["side"] == "인정" else "인정 안 함"
            head = f"{n}. {names.get(l['cell'], l['cell'])} · {l['word']}" if i == 0 else "   (같은 칸·기준)"
            out.append(f"{head} · {what} · {r['count']}명" + (f" · {ex}" if ex else "") + (mark if i == 0 else ""))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--min", type=int, default=MIN_PAIR, help=f"표에 넣을 짝의 최소 칸 수(기본 {MIN_PAIR})")
    ap.add_argument("--max-rows", type=int, default=MAX_ROWS)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.apply:
        print(f"애매한 칸의 검토 표시를 맞춘 칸 {apply_cases(a.work)}개")
        return 0
    lines, cases = build(a.work, a.min, a.max_rows)
    amb = sum(l["total"] for l in lines)
    shown = [l for l in lines if l["shown"]]
    print(f"애매한 판단 {amb}칸 · (칸, 기준) 짝 {len(lines)}개 · 표에 든 줄 {sum(len(l['rows']) for l in shown)}개({len(shown)}짝)"
          f" · 표에 못 든 짝 {cases['hidden']}개 · {a.min}칸 미만이라 칸별 검토로 남긴 짝 {cases['small']['pairs']}개({cases['small']['cells']}칸)")
    for l in table(a.work, cases):
        print("  " + l)
    print("고치려면: 칸별로 말하거나(\"○반 ○○ 2번 (A) 1점으로\") 같은 종류를 한꺼번에는 본보기 규칙으로 — 표의 줄을 뒤집어 점수를 바꾸지는 않는다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

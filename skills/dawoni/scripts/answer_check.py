# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""값·부호만 쓰는 단답 칸의 AI 점수를 정답과 코드로 대어 보고, 다르면 검토 필요로 표시한다. AI 없음.

사용: uv run answer_check.py <작업 폴더> [--class 1반] [--dry]
 대는 것(스크립트가 확실히 셀 수 있는 표기만 — 나머지는 건드리지 않는다):
  ① 부호 목록 칸 — 루브릭 정답이 `㉠ (-), ㉡ (+)`처럼 기호와 부호 쌍뿐인 칸: 학생 판독문에서 부호만 뽑아 개수가 같을 때 하나씩 대어
     맞은 개수를 센다(기준이 같은 배점 N개이면 맞은 개수 × 배점이 대조 점수, 부분점수 없음이면 모두 맞아야 만점).
  ② 짧은 정답(공백·`$`·`\\mathrm` 뺀 12자 이하, 분수·`/`·`=` 없음) 한 칸 — 학생 판독문이 정답과 글자까지 같으면 만점, 아니면 만점이면 안 됨.
 판독불가·짐작이 걸린 칸, 강사가 정한 칸, 이미 `ask`가 있는 칸은 건너뛴다. 대조 점수와 AI 점수가 다르면 그 칸을 검토 필요
 (`review_reason`: `단답 대조: …`)로 표시한다 — 점수는 바꾸지 않는다(강사가 정한다).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import dawoni_dir, load_classes, load_exam, load_students, num, read_json, write_json  # noqa: E402

SIGN = "+-−–﹣－"
UNREAD = "[판독불가]"


def exp_signs(answer):
    """루브릭 정답이 '기호 (부호)' 쌍뿐이면 부호 목록, 아니면 None."""
    signs = re.findall(r"\(\s*([" + SIGN + r"])\s*\)", answer)
    if len(signs) < 2:
        return None
    rest = re.sub(r"\(\s*[" + SIGN + r"]\s*\)", "", answer)
    rest = re.sub(r"[㉠-㉿①-⑩ⓐ-ⓩA-Za-z0-9가-힣\s,.;·]", "", rest)
    return ["-" if s != "+" else "+" for s in signs] if not rest else None


def stu_signs(text):
    t = re.sub(r"\$[^$]*\$", "", text)   # 수식 속 부호는 센 대상이 아니다
    return ["-" if s != "+" else "+" for s in re.findall("[" + SIGN + "]", t)]


def norm_plain(s):
    s = re.sub(r"\\(mathrm|text)\{([^}]*)\}", r"\2", s)
    s = re.sub(r"[\s$\\{}]", "", s)
    return s.replace("−", "-").lower()


def plain_ok(answer):
    a = norm_plain(answer)
    return 0 < len(a) <= 12 and not re.search(r"[/=]|frac|sqrt|√", a)


def expected_for(rc, texts):
    """→ (대조 점수 또는 None, 만점은 아님 여부, 설명). 둘 다 None/False면 대지 못한 것."""
    ans = str(rc.get("answer", ""))
    crit = rc.get("criteria", [])
    pts = sum(k["points"] for k in crit)
    joined = " ".join(texts)
    es = exp_signs(ans)
    if es:
        ss = stu_signs(joined)
        if len(ss) != len(es):
            return None, False, ""
        ok = sum(1 for a, b in zip(es, ss) if a == b)
        why = f"부호 {ok}/{len(es)}"
        if ok == len(es):
            return pts, False, why
        if not rc.get("no_partial") and len(crit) == len(es) and len({k["points"] for k in crit}) == 1:
            return ok * crit[0]["points"], False, why
        return None, True, why
    if plain_ok(ans) and len(texts) == 1:
        if norm_plain(joined) == norm_plain(ans):
            return pts, False, "정답과 같음"
        return None, True, "정답과 다름"
    return None, False, ""


def check_class(work, cls, dry=False):
    rubric = dawoni_dir(work) / "rubric.json"
    if not rubric.exists():
        return {"checked": 0, "flagged": 0, "cases": []}
    rub = read_json(rubric).get("cells", {})
    exam = load_exam(work)
    cells = {c["id"]: c for it in exam.get("items", []) for c in it.get("cells", [])}
    checked, flagged, cases = 0, 0, []
    for s in load_students(work, cls):
        if s.get("status") != "graded":
            continue
        tr = s.get("transcript") or {}
        changed = False
        for cid, c in cells.items():
            cs = (s.get("cells") or {}).get(cid)
            rc = rub.get(cid)
            band = c.get("band")
            if not cs or not rc or not band or cs.get("by") == "강사":
                continue
            keys = sorted(k for k in tr if k.split("#")[0] == band)
            if not keys or any(tr[k].get("ask") for k in keys):
                continue
            texts = [str(tr[k].get("text", "")) for k in keys]
            if any(UNREAD in t for t in texts) or any(tr[k].get("uncertain") for k in keys) or not any(t.strip() for t in texts):
                continue
            checked += 1
            pts = sum(k["points"] for k in rc.get("criteria", []))
            exp, cap, why = expected_for(rc, texts)
            score = num(cs.get("score"))
            if exp is not None:
                bad, exp_txt = score is None or abs(score - exp) > 1e-9, f"{fmt(exp)}점({why})"
            elif cap:
                bad, exp_txt = score is None or score >= pts, f"만점이 아님({why})"
            else:
                continue
            if bad and not cs.get("review"):
                flagged += 1
                cases.append({"class": cls, "student": s["no"], "cell": cid, "ai": score, "check": exp_txt})
                cs["review"] = True
                cs["review_reason"] = f"단답 대조: 정답과 대어 보면 {exp_txt}인데 AI 점수는 {fmt(score)}점"
                changed = True
        if changed and not dry:
            s2 = {k: v for k, v in s.items() if k != "_file"}
            write_json(s["_file"], s2)
    return {"checked": checked, "flagged": flagged, "cases": cases}


def fmt(v):
    return "없음" if v is None else (str(int(v)) if float(v).is_integer() else str(v))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--class", dest="cls")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    classes = [a.cls] if a.cls else load_classes(a.work)
    tot = {"checked": 0, "flagged": 0, "cases": []}
    for c in classes:
        r = check_class(a.work, c, a.dry)
        tot["checked"] += r["checked"]
        tot["flagged"] += r["flagged"]
        tot["cases"] += r["cases"]
    print(f"단답 대조: {tot['checked']}칸을 대어 {tot['flagged']}칸을 검토 필요로 표시")
    return tot


if __name__ == "__main__":
    main()

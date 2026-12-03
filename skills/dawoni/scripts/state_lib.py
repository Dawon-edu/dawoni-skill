"""작업 폴더의 상태 파일(exam.json·classes.json·students/<반>/<번호>.json)을 읽는 공통 함수. 모양은 references/state.md.

AI 없음. check.py·marked_pdf.py·scores_xlsx.py가 같이 쓴다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def num(v):
    """점수 값이 숫자면 그대로, 아니면 None. (bool은 숫자로 보지 않는다)"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


def dawoni_dir(work):
    return Path(work) / "dawoni"


def load_exam(work):
    """exam.json → dict. 칸마다 `item`(문항 id)을 붙여 둔다."""
    exam = read_json(dawoni_dir(work) / "exam.json")
    cells = []
    for it in exam.get("items", []):
        for c in it.get("cells", []):
            c["item"] = it["id"]
            cells.append(c)
    exam["cells"] = cells
    return exam


def load_classes(work):
    """classes.json → [반 id, …] (엑셀 시트 차례). 파일이 없으면 students/ 아래 폴더 이름순."""
    p = dawoni_dir(work) / "classes.json"
    if p.exists():
        out = []
        for c in read_json(p).get("classes", []):
            out.append(c["id"] if isinstance(c, dict) else c)
        return out
    d = dawoni_dir(work) / "students"
    return sorted(x.name for x in d.iterdir() if x.is_dir()) if d.exists() else []


def load_students(work, cls):
    """반 하나의 학생 파일 → [dict] (번호 순). 각 dict에 `_file`(파일 경로)을 붙인다."""
    d = dawoni_dir(work) / "students" / cls
    out = []
    if d.exists():
        for p in sorted(d.glob("*.json")):
            s = read_json(p)
            s["_file"] = str(p)
            out.append(s)
    out.sort(key=lambda s: (num(s.get("no")) is None, num(s.get("no")) or 0))
    return out


def is_absent(s):
    return s.get("status") == "absent"


def cell_score(s, cid):
    c = (s.get("cells") or {}).get(cid) or {}
    return num(c.get("score"))


def item_sums(exam, s):
    """문항 계 {item id: 합}. 점수가 없는 칸은 0으로 센다(check가 먼저 막는다)."""
    out = {}
    for c in exam["cells"]:
        out[c["item"]] = out.get(c["item"], 0) + (cell_score(s, c["id"]) or 0)
    return out


def total(exam, s):
    return sum(item_sums(exam, s).values())


def fmt_num(v):
    """점수 글자: 3.0 → 3, 2.5 → 2.5"""
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return str(v)


def cell_display(item, cell):
    """채점 칸 → 강사가 알아볼 이름: 문항 이름 + 칸 표시 ("3번 (2) 결과1"). 파일 이름·칸 id를 보이지 않는다."""
    label = str(cell.get("label") or cell["id"]).replace("\n", " ").strip()
    iid = str(item.get("id", ""))
    if iid and label.startswith(iid + "-"):
        label = label[len(iid) + 1:]
    name = str(item.get("name") or f"{iid}번")
    return f"{name} {label}".strip()


def display_names(work):
    """exam.json → {채점 칸 id: 표시, band: 표시}. exam.json이 없으면 빈 사전."""
    p = dawoni_dir(work) / "exam.json"
    names = {}
    if p.exists():
        for it in read_json(p).get("items", []):
            for c in it.get("cells", []):
                d = cell_display(it, c)
                names[c["id"]] = d
                if c.get("band"):
                    names[c["band"]] = d
    return names



# ── 9단계: 기준 요소별 판단 ─────────────────────────────────────────────
JUDGES = ("충족", "애매-인정", "애매-불인정", "없음")
AMBIGUOUS = ("애매-인정", "애매-불인정")


def is_narrative(rc):
    """서술 칸인가 — 채점이 기준 요소별 판단(elements)을 적는 칸. 부분점수 없음·기호 세기 칸은 아니다.
    기준이 둘 이상이거나, 인정 표현이 둘 이상인 기준이 있거나, 기준 글이 20자 이상이면 서술 칸."""
    if rc.get("no_partial") or rc.get("count_by_sign"):
        return False
    crit = rc.get("criteria") or []
    return len(crit) >= 2 or any(len(k.get("accept") or []) >= 2 or len(str(k.get("desc") or "")) >= 20 for k in crit)


def element_points(k, e):
    """기준 k에 대한 요소 판단 e → (그 기준에서 받은 점수, 판단을 반대로 하면 받을 점수). 모르면 None.
    단계(levels)가 있는 기준은 채점이 `points`·`other`를 적어야 안다. 단계 없는 기준은 판단으로 정해진다."""
    pts, other = num(e.get("points")), num(e.get("other"))
    if pts is None:
        if k.get("levels"):
            return None, None
        if e.get("judge") in ("충족", "애매-인정"):
            pts = k["points"]
        else:
            pts = 0
    if other is None and not k.get("levels"):
        if e.get("judge") == "애매-인정":
            other = 0
        elif e.get("judge") == "애매-불인정":
            other = k["points"]
    return pts, other


def crit_word(k):
    """기준의 짧은 말(강사에게 보이는 말) — 못 얻으면 이유, 없으면 기준 글 앞부분."""
    return (k.get("lost_reason") or str(k.get("desc") or k.get("id") or ""))[:24].strip()

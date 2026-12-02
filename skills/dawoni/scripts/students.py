# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""한 스캔 PDF를 학생으로 나눈다 — 표지 쪽에서 새 학생. AI 없음.

사용: uv run students.py <layout_pages.json> [-o students.json]
학생마다 쪽 번호 목록과 문제점(issues)을 낸다. 문제점이 있어도 지어내지 않고 표시만 한다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def split(pages):
    """pages: layout_pages.json의 pages. → 학생 목록."""
    students = []
    cur = None
    for p in pages:
        k = p["kind"]
        if k == "cover":
            cur = {"index": len(students) + 1, "pages": [p["page"]], "kinds": ["cover"], "issues": []}
            students.append(cur)
            continue
        if cur is None:   # 표지 없이 시작
            cur = {"index": 1, "pages": [], "kinds": [], "issues": ["표지 쪽 없음 (파일이 표지 아닌 쪽으로 시작)"]}
            students.append(cur)
        cur["pages"].append(p["page"])
        cur["kinds"].append(k)
    for s in students:
        n_ans = s["kinds"].count("answer")
        if s["kinds"] and s["kinds"][0] != "cover" and "표지 쪽 없음" not in " ".join(s["issues"]):
            s["issues"].append("표지 쪽 없음")
        if n_ans == 0:
            s["issues"].append("답안 쪽 없음")
        elif n_ans > 1:
            s["issues"].append(f"답안 쪽이 {n_ans}장 (표지 1 + 답안 1이 기본)")
        if s["kinds"].count("other"):
            s["issues"].append("표지·답안이 아닌 쪽 포함")
    return students


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layout_pages")
    ap.add_argument("-o", "--out")
    a = ap.parse_args(argv)
    lp = json.loads(Path(a.layout_pages).read_text(encoding="utf-8"))
    st = split(lp["pages"])
    out = {"source": lp["source"], "students": st}
    outp = Path(a.out) if a.out else Path(a.layout_pages).with_name("students.json")
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = sum(1 for s in st if s["issues"])
    print(f"학생 {len(st)}명 (문제 있는 학생 {bad}) → {outp}")


if __name__ == "__main__":
    main()

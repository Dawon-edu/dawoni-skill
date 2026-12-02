# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""물을 것 목록(dawoni/ask.json)과 그림 조각(dawoni/ask/qNNN.png)을 만든다. AI 없음.

사용: uv run make_asks.py <작업 폴더> [--class 1반 …]
 물을 것 = ① 이름을 확정하지 못한 학생(name_confirmed false) → 성명 칸 그림
           ② 채점(5단계)이 '읽기에 따라 점수가 갈린다'고 표시한 칸(transcript의 "ask": "까닭") → 그 칸 그림
             (2026-12-03 사용자: [판독불가]·uncertain은 판독 단계에서 묻지 않는다 — 판독 직후에 돌리면 이름만 나온다)
 이미 ask.json에 있는 물음은 번호·답을 그대로 두고, 새로 생긴 것만 번호를 이어 붙인다(같은 것을 다시 묻지 않는다).
 `where`는 강사가 알아볼 말(반 · 몇 번째 학생 · 칸). exam.json이 있으면 칸 이름은 exam의 label.
 칸 배치 질문 등 스크립트가 못 만드는 물음은 AI가 ask.json에 직접 더한다(kind: "layout"·"other").
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crop import cell_box, crop_box, crop_cell  # noqa: E402
from scan_lib import enhance, imread, imwrite  # noqa: E402
from state_lib import display_names, dawoni_dir, load_classes, load_students, read_json, write_json  # noqa: E402

UNREADABLE = "[판독불가]"


def cell_names(work):
    """칸 id(답안 칸 `3-1#2`의 band) → 강사가 알아볼 이름("3번 (2) 결과1"). exam.json의 문항 이름·label로."""
    return display_names(work)


def human_cell(cid, names):
    band, _, k = cid.partition("#")
    base = names.get(band, band)
    return f"{base} ({k}번째 칸)" if k and k != "1" else base


def scan_index(pages_dir, pages):
    """스캔에서 몇 번째 학생인지(students.json의 index). 못 찾으면 None."""
    f = Path(pages_dir) / "students.json"
    if not f.exists():
        return None
    for st in read_json(f).get("students", []):
        if st.get("pages") and st["pages"][0] == pages[0]:
            return st.get("index")
    return None


def cell_question(text):
    """칸 전체를 다시 쓰게 하지 않고, [판독불가] 자리만 묻는다(강사가 긴 서술을 통째로 옮기지 않게)."""
    n = text.count(UNREADABLE)
    rest = text.replace(UNREADABLE, "").strip(" \n.,")
    if not rest:
        return "무엇이라 썼나요? (읽은 그대로)"
    return "[판독불가] 자리에 무엇이라 썼나요?" + (f" ({n}곳, 앞에서부터 차례로)" if n > 1 else "")


def collect(work, classes=None):
    work = Path(work)
    names = cell_names(work)
    out = []
    for cls in classes or load_classes(work):
        for s in load_students(work, cls):
            sc = s.get("scan")
            if not sc:
                continue
            pd = work / sc["pages_dir"]
            lp = read_json(pd / "layout_pages.json")
            by_page = {p["page"]: p for p in lp["pages"]}
            idx = scan_index(pd, sc["pages"])
            who = s["name"] if s.get("name_confirmed") else (f"{idx}번째 학생" if idx else f"{sc['pages'][0]}쪽부터의 학생")
            if not s.get("name_confirmed"):
                out.append({"kind": "name", "class": cls, "page": sc["pages"][0], "pages_dir": sc["pages_dir"], "cell": "name",
                            "key": f"name|{cls}|{Path(s['_file']).name}|{sc['pages'][0]}",
                            "where": f"{cls} · {who} · 이름 칸",
                            "ai_read": (s.get("name_read") or "(못 읽음)") + (f" — 후보: {', '.join(s['name_candidates'])}" if s.get("name_candidates") else ""),
                            "question": "이름이 무엇인가요?"})
            ans = [n for n in sc["pages"] if by_page[n]["kind"] == "answer"]
            if not ans:
                continue
            for cid, c in (s.get("transcript") or {}).items():
                if c.get("ask") and c.get("by") != "강사":
                    out.append({"kind": "cell", "class": cls, "page": ans[0], "pages_dir": sc["pages_dir"], "cell": cid,
                                "key": f"cell|{cls}|{sc['pages'][0]}|{cid}",
                                "where": f"{cls} · {who} · {human_cell(cid, names)}",
                                "ai_read": c["text"], "why": c["ask"], "question": cell_question(c["text"])})
    return out


def build(work, classes=None):
    work = Path(work)
    ap = dawoni_dir(work) / "ask.json"
    ask = read_json(ap) if ap.exists() else {"version": 1, "items": []}
    have = {it.get("key") for it in ask["items"]}
    found = collect(work, classes)
    now = {it["key"] for it in found}
    for it in ask["items"]:    # 강사가 점수를 정했거나 이름이 확정돼 더 물을 필요가 없어진 물음은 닫는다(강사가 따로 답한 것은 그대로)
        if it.get("answer") in (None, "") and it["key"] not in now and (classes is None or it.get("class") in classes):
            it["answer"], it["answered_by"] = "(이미 정해짐)", "자동"
    n = max([it["no"] for it in ask["items"]] + [0])
    new = 0
    for it in found:
        if it["key"] in have:
            continue
        n += 1
        pd = work / it.pop("pages_dir")
        page, cell = it.pop("page"), it["cell"]
        lp = read_json(pd / "layout_pages.json")
        pg = next(p for p in lp["pages"] if p["page"] == page)
        img = imread(pd / f"p{page:03d}.png")
        # 칸 둘레를 넉넉히(칸 너비의 3%) — 글이 칸 오른쪽 밖으로 넘친 끝이 잘리지 않게(실측: 넘친 끝이 [판독불가]가 된 칸 3개)
        crop = crop_cell(img, pg, cell, pad=0.03 if cell != "name" else 0.004)
        rel = Path("ask") / f"q{n:03d}.png"
        (dawoni_dir(work) / rel).parent.mkdir(parents=True, exist_ok=True)
        imwrite(dawoni_dir(work) / rel, enhance(crop))
        ask["items"].append({"no": n, **it, "image": str(rel).replace("\\", "/"), "answer": None, "answered_by": None})
        new += 1
    write_json(ap, ask)
    open_ = sum(1 for it in ask["items"] if it.get("answer") in (None, ""))
    return new, open_, ask


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--class", dest="classes", action="append")
    a = ap.parse_args(argv)
    new, open_, ask = build(a.work, a.classes)
    print(f"물을 것: 새로 {new}개, 답을 기다리는 것 {open_}개 → {dawoni_dir(Path(a.work)) / 'ask.json'}")


if __name__ == "__main__":
    main()

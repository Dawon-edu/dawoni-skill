"""6단계: 큰 명령(dawoni.py)·폴더 분류·명단 읽기·단답 대조·칸 표시. 가짜 자료만."""
import csv
import json
import shutil
import subprocess
import sys

import openpyxl
import pymupdf
import pytest

import answer_check
import classify
import fakesheet as fs
import roster
from state_lib import cell_display, read_json, write_json
from test_scripts import make_pdf

UV = shutil.which("uv")


def _scan_pdf(path, n=5):
    items = []
    for i in range(n):
        items.append((fs.cover(), 90))
        items.append((fs.sheet(scribble=(i % 2 == 1), seed=i), 90))
    make_pdf(path, items)


def _blank_pdf(path):
    make_pdf(path, [(fs.cover(), 90), (fs.sheet(), 90)])


def _text_pdf(path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_textbox(pymupdf.Rect(50, 50, 550, 700), "Exam text. " * 60, fontsize=10)
    doc.save(str(path))


# ── 칸 표시 ──
def test_cell_display():
    it = {"id": "3", "name": "3번"}
    assert cell_display(it, {"id": "3-(1)", "label": "3-(1)"}) == "3번 (1)"
    assert cell_display(it, {"id": "3-(2)결과1", "label": "3-(2)\n결과1"}) == "3번 (2) 결과1"
    assert cell_display({"id": "2", "name": "2번"}, {"id": "2-A", "label": "2-A"}) == "2번 A"
    assert cell_display({"id": "1"}, {"id": "x"}) == "1번 x"


# ── 명단 ──
def test_roster_multi_sheet_and_files(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "가반"
    ws.append(["번호", "이름", "전화번호"])
    for i, n in enumerate(["김가나", "이다라", "박마바"], 1):
        ws.append([i, n, "010-0000-000%d" % i])
    ws2 = wb.create_sheet("나반")
    ws2.append(["No", "성명"])
    ws2.append([1, "최사아"])
    ws2.append([2, "정자차"])
    wb.save(tmp_path / "명단.xlsx")
    with open(tmp_path / "다반 명단.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["번호", "이름"])
        w.writerows([[1, "한타파"], [2, "오하가"]])
    (tmp_path / "사진.jpg").write_bytes(b"x")
    res, photos, unassigned, notes = roster.gather([tmp_path], ["가반", "나반", "다반"])
    assert [n for _, n in res["가반"]["rows"]] == ["김가나", "이다라", "박마바"]
    assert res["나반"]["rows"][0] == (1, "최사아")
    assert res["다반"]["rows"][1] == (2, "오하가")
    assert photos == ["사진.jpg"] and not unassigned
    rep = roster.write(res, tmp_path / "out")
    text = (tmp_path / "out" / "가반.csv").read_text(encoding="utf-8-sig")
    assert "010" not in text and "김가나" in text and rep["가반"]["rows"] == 3


def test_roster_one_class_guess_and_no_header(tmp_path):
    with open(tmp_path / "list.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerows([[1, "김가나"], [2, "이다라"], [3, "박마바"]])
    res, _, unassigned, notes = roster.gather([tmp_path / "list.csv"], ["가반"])
    assert len(res["가반"]["rows"]) == 3 and "짐작" in res["가반"]["source"] and notes
    # 반을 하나 더 넣으면 짐작하지 않는다
    res, _, unassigned, _ = roster.gather([tmp_path / "list.csv"], ["가반", "나반"])
    assert res["가반"] is None and len(unassigned) == 1


def test_roster_class_column_splits(tmp_path):
    with open(tmp_path / "all.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["반", "번호", "이름"])
        w.writerows([["가반", 1, "김가나"], ["가반", 2, "이다라"], ["나반", 1, "박마바"]])
    res, *_ = roster.gather([tmp_path / "all.csv"], ["가반", "나반"])
    assert len(res["가반"]["rows"]) == 2 and len(res["나반"]["rows"]) == 1


# ── 폴더 분류 ──
def test_classify_pdfs_and_move(tmp_path):
    ex = tmp_path / "시험"
    ex.mkdir()
    _text_pdf(ex / "시험지.pdf")
    _blank_pdf(ex / "빈것.pdf")
    _scan_pdf(ex / "가반.pdf", n=3)
    (ex / "메모.txt").write_text("x")
    with open(ex / "명단.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["번호", "이름"])
        w.writerows([[1, "김가나"], [2, "이다라"], [3, "박마바"]])
    items = {r["name"]: r for r in classify.collect(ex)}
    assert items["시험지.pdf"]["suggest"] == "시험지"
    assert items["빈것.pdf"]["suggest"] == "빈 답안지"
    assert items["가반.pdf"]["suggest"] == "답안지 스캔"
    assert items["명단.csv"]["suggest"] == "반 명단"
    assert items["메모.txt"]["suggest"] == "모름"
    moved, notes = classify.apply_moves(ex, list(items.values()), {})
    assert {m["name"] for m in moved} == {"시험지.pdf", "빈것.pdf", "가반.pdf", "명단.csv"}
    assert (ex / "1_시험지" / "빈것.pdf").exists() and (ex / "2_답안지" / "가반.pdf").exists()
    assert (ex / "메모.txt").exists()   # 모름은 그대로 — 옮기기만 하고 지우지 않는다


# ── 단답 대조 ──
def _state(tmp, answer, crit, texts, score, by="AI"):
    d = tmp / "dawoni"
    write_json(d / "exam.json", {"items": [{"id": "3", "name": "3번", "cells": [{"id": "3-(1)", "points": 4, "band": "3-1"}]}]})
    write_json(d / "classes.json", {"classes": [{"id": "가반"}]})
    write_json(d / "rubric.json", {"cells": {"3-(1)": {"answer": answer, "criteria": crit, "no_partial": False}}})
    tr = {f"3-1#{i + 1}": {"text": t, "uncertain": []} for i, t in enumerate(texts)}
    write_json(d / "students" / "가반" / "01.json", {"class": "가반", "no": 1, "name": "김가나", "status": "graded", "transcript": tr,
                                                     "cells": {"3-(1)": {"score": score, "reason": "", "review": False, "by": by}}})
    return d


CRIT4 = [{"id": f"R{i}", "points": 1, "desc": "x"} for i in range(4)]


def test_answer_check_sign_list_flags_counting_slip(tmp_path):
    _state(tmp_path, "㉠ (-), ㉡ (-), ㉢ (-), ㉣ (+)", CRIT4, ["(-)", "(-)", "(-)", "(+)"], 3)   # 모두 맞는데 3점
    r = answer_check.check_class(tmp_path, "가반")
    assert r["flagged"] == 1 and "4점" in read_json(tmp_path / "dawoni/students/가반/01.json")["cells"]["3-(1)"]["review_reason"]


def test_answer_check_sign_list_ok_and_partial(tmp_path):
    _state(tmp_path, "㉠ (-), ㉡ (-), ㉢ (-), ㉣ (+)", CRIT4, ["−", "−", "+", "+"], 3)   # 하나 틀림 = 3점이 맞다
    assert answer_check.check_class(tmp_path, "가반")["flagged"] == 0


def test_answer_check_skips_what_it_cannot_count(tmp_path):
    _state(tmp_path, "㉠ (-), ㉡ (-), ㉢ (-), ㉣ (+)", CRIT4, ["(-)", "[판독불가]", "(-)", "(+)"], 0)   # 판독불가 → 건드리지 않음
    assert answer_check.check_class(tmp_path, "가반")["flagged"] == 0
    _state(tmp_path, "T = (1/√6) W", [{"id": "R1", "points": 4, "desc": "x"}], ["$\\frac{W}{\\sqrt{6}}$"], 0)   # 분수 표기는 못 댄다
    assert answer_check.check_class(tmp_path, "가반")["flagged"] == 0
    _state(tmp_path, "㉠ (-), ㉡ (-), ㉢ (-), ㉣ (+)", CRIT4, ["(-)", "(-)", "(-)", "(+)"], 3, by="강사")   # 강사가 정한 칸
    assert answer_check.check_class(tmp_path, "가반")["flagged"] == 0


def test_answer_check_main_all_classes(tmp_path):
    _state(tmp_path, "㉠ (-), ㉡ (-), ㉢ (-), ㉣ (+)", CRIT4, ["(-)", "(-)", "(-)", "(+)"], 3)
    assert answer_check.main([str(tmp_path)])["flagged"] == 1   # classes.json 모양을 거쳐 반을 찾는다


def test_answer_check_plain_value(tmp_path):
    crit = [{"id": "R1", "points": 4, "desc": "x"}]
    _state(tmp_path, "2mg", crit, ["$2mg$"], 4)
    assert answer_check.check_class(tmp_path, "가반")["flagged"] == 0
    _state(tmp_path, "2mg", crit, ["3mg"], 4)   # 정답과 다른데 만점
    assert answer_check.check_class(tmp_path, "가반")["flagged"] == 1


# ── 큰 명령 (uv가 있을 때만: 각 스크립트를 uv run으로 부른다) ──
@pytest.mark.skipif(not UV, reason="uv 없음")
def test_dawoni_prepare_status_flow(tmp_path):
    ex = tmp_path / "가짜 시험"
    ex.mkdir()
    _text_pdf(ex / "시험지.pdf")
    _scan_pdf(ex / "가반.pdf", n=6)
    with open(ex / "가반 명단.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["번호", "이름", "전화"])
        w.writerows([[i, f"학생{i}", "010"] for i in range(1, 7)])
    me = [sys.executable, str(__import__("pathlib").Path(classify.__file__).parent / "dawoni.py")]
    uvrun = [UV, "run", "--quiet", me[1]]

    def run(*a):
        r = subprocess.run(uvrun + list(a), capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr

    rc, out = run("prepare", str(ex))   # 폴더 밖 파일 → 멈추고 알림
    assert rc == 0 and "--organize" in out and (ex / "가반.pdf").exists()
    rc, out = run("prepare", str(ex), "--organize")
    assert rc == 0, out
    assert (ex / "2_답안지" / "가반.pdf").exists() and (ex / "1_시험지" / "시험지.pdf").exists()
    prep = json.loads((ex / "dawoni" / "prepare.json").read_text(encoding="utf-8"))
    assert prep["classes"][0]["students"] == 6 and prep["classes"][0]["roster"] and prep["classes"][0]["names_sheets"]
    assert (ex / "dawoni" / "layout.json").exists()
    rc, out2 = run("prepare", str(ex))   # 다시 돌려도 안전
    assert rc == 0 and "준비 끝" in out2
    rc, out = run("read-prep", str(ex))
    assert rc == 0 and "이름 읽기가 먼저" in out
    rc, out = run("status", str(ex))
    assert rc == 0 and "가반" in out and "다음:" in out


def test_roster_title_row_and_beon_numbers(tmp_path):
    """6단계 검수: 머리글 위에 제목 줄 · 번호가 '3번' 꼴 · 반 열 — 전에는 조용히 0명이었다. 이름 열이 없는 표는 알린다."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["2026학년도 명단"])
    ws.append([])
    ws.append(["반", "번호", "성명", "보호자 연락처"])
    for i in (1, 2):
        ws.append(["가반", f"{i}번", f"김가나{i}"[:4], "010-0000-0000"])
    ws.append(["나반", "1번", "최사아", "010"])
    wb.save(tmp_path / "명단.xlsx")
    res, _, unassigned, _ = roster.gather([tmp_path], ["가반", "나반"])
    assert [no for no, _ in res["가반"]["rows"]] == [1, 2] and res["나반"]["rows"] == [(1, "최사아")] and not unassigned
    (tmp_path / "명단.xlsx").unlink()
    with open(tmp_path / "점수.csv", "w", encoding="utf-8") as f:
        f.write("a,b\n1,2\n")
    res, _, _, notes = roster.gather([tmp_path], ["가반"])
    assert res["가반"] is None and any("이름 열을 찾지 못함" in n for n in notes)


# ── 반 이름 잇기 (2026-12-03 사용자: 반 이름은 명단의 것, 스캔 파일 이름은 단서) ──
def test_suggest_scans_abbrev_korean_ambiguous():
    names = ["ABC1-B", "BCD2-C", "1반", "중2A", "3반"]
    s = roster.suggest_scans(["a1b.pdf", "b2c.pdf", "1반.pdf", "중2a.pdf", "z9.pdf", "2026 3반 스캔.pdf"], names)
    assert s["a1b.pdf"] == {"class": "ABC1-B", "confidence": "짐작", "candidates": ["ABC1-B"]}
    assert s["b2c.pdf"]["class"] == "BCD2-C"
    assert s["1반.pdf"]["confidence"] == "확실" and s["중2a.pdf"]["class"] == "중2A"
    assert s["z9.pdf"]["confidence"] == "모름" and s["2026 3반 스캔.pdf"]["class"] == "3반"
    amb = roster.suggest_scans(["a1b.pdf"], ["ABC1-B", "AXY1-B"])["a1b.pdf"]      # 헷갈리는 두 반 → 모름(후보 둘)
    assert amb["class"] is None and amb["candidates"] == ["ABC1-B", "AXY1-B"]
    two = roster.suggest_scans(["a1b.pdf", "ab1b.pdf"], ["ABC1-B"])               # 짐작 둘이 한 반 → 둘 다 모름
    assert all(v["confidence"] == "모름" for v in two.values())
    assert roster.suggest_scans(["a1b.pdf"], [])["a1b.pdf"]["confidence"] == "모름"  # 명단 없음
    assert roster.suggest_scans(["1반.pdf"], ["11반"])["1반.pdf"]["class"] is None  # 숫자가 다르면 잇지 않는다


def test_class_names_from_column_sheets_files(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    with open(a / "명단.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["반", "번호", "이름"])
        w.writerows([["ABC1-B", 1, "김가나"], ["ABC1-B", 2, "이다라"], ["CDE2-D", 1, "박마바"]])
    assert roster.class_names([a]) == ["ABC1-B", "CDE2-D"]
    b = tmp_path / "b"
    b.mkdir()
    wb = openpyxl.Workbook()
    wb.active.title = "중2A"
    wb.active.append(["번호", "이름"])
    wb.active.append([1, "김가나"])
    ws = wb.create_sheet("중2B")
    ws.append(["번호", "이름"])
    ws.append([1, "최사아"])
    wb.save(b / "x.xlsx")
    assert roster.class_names([b]) == ["중2A", "중2B"]
    c = tmp_path / "c"
    c.mkdir()
    for n in ("1반 명단", "2반 명단"):
        with open(c / f"{n}.csv", "w", encoding="utf-8-sig", newline="") as f:
            f.write("번호,이름\n1,김가나\n2,이다라\n")
    assert roster.class_names([c]) == ["1반", "2반"]


def test_roster_does_not_guess_named_class_onto_other_scan(tmp_path):
    with open(tmp_path / "명단.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["반", "번호", "이름"])
        w.writerows([["ABC1-B", 1, "김가나"], ["FGH3-A", 1, "박마바"]])
    res, _, unassigned, notes = roster.gather([tmp_path], ["ABC1-B", "zz"])
    assert res["ABC1-B"]["rows"] == [(1, "김가나")] and res["zz"] is None       # 'FGH3-A' 명단을 zz에 붙이지 않는다
    assert unassigned[0]["label"] == "FGH3-A" and not notes


def test_dawoni_prepare_maps_scans_to_roster_classes(tmp_path):
    ex = tmp_path / "이름 잇기"
    (ex / "2_답안지").mkdir(parents=True)
    (ex / "1_시험지").mkdir()
    _text_pdf(ex / "1_시험지" / "시험지.pdf")
    _scan_pdf(ex / "2_답안지" / "a1b.pdf", n=3)
    _scan_pdf(ex / "2_답안지" / "c2d.pdf", n=3)
    _scan_pdf(ex / "2_답안지" / "c2d-2.pdf", n=3)
    with open(ex / "2_답안지" / "명단.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["반", "번호", "이름"])
        w.writerows([["ABC1-B", i, f"가{i}"] for i in (1, 2, 3)] + [["CDE2-D", i, f"나{i}"] for i in range(1, 7)] + [["FGH3-A", 1, "다"]])
    me = str(__import__("pathlib").Path(classify.__file__).parent / "dawoni.py")
    r = subprocess.run([UV, "run", "--quiet", me, "prepare", str(ex), "--map", "c2d-2.pdf=CDE2-D"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "a1b.pdf → ABC1-B (짐작)" in r.stdout and "c2d.pdf → CDE2-D (짐작)" in r.stdout and "c2d-2.pdf → CDE2-D (정함)" in r.stdout
    assert "스캔이 없는 반: FGH3-A" in r.stdout
    cl = json.loads((ex / "dawoni" / "classes.json").read_text(encoding="utf-8"))["classes"]
    by = {c["id"]: c for c in cl}
    assert set(by) == {"ABC1-B", "CDE2-D"} and by["CDE2-D"]["scans"] == ["c2d.pdf", "c2d-2.pdf"]
    assert by["CDE2-D"]["scan"] == "dawoni/scans/CDE2-D.pdf" and (ex / "dawoni" / "scans" / "CDE2-D.pdf").exists()
    assert (ex / "dawoni" / "roster" / "CDE2-D.csv").exists()
    assert json.loads((ex / "dawoni" / "pages" / "CDE2-D" / "students.json").read_text(encoding="utf-8"))["students"].__len__() == 6


def test_suggest_scans_nfd_file_name():
    import unicodedata
    f = unicodedata.normalize("NFD", "토요.pdf")      # 맥에서 읽은 파일 이름
    assert roster.suggest_scans([f], ["토요반", "1반"])[f]["class"] == "토요반"


def test_make_fake_exam_tool_runs_through_prepare(tmp_path):
    """tools/make_fake_exam.py (Windows 점검표가 쓰는 도구)가 만든 폴더가 한글·공백 경로에서 prepare까지 간다."""
    import make_fake_exam
    base = tmp_path / "강사 폴더"
    assert make_fake_exam.main([str(base), "--students", "3"]) == 0
    ex = base / "가짜 시험"
    assert sorted(p.name for p in ex.iterdir()) == ["abc2b.pdf", "g1.pdf", "반 명단.xlsx", "시험지.pdf"]
    me = str(__import__("pathlib").Path(classify.__file__).parent / "dawoni.py")
    r = subprocess.run([UV, "run", "--quiet", me, "prepare", str(ex), "--organize"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    prep = json.loads((ex / "dawoni" / "prepare.json").read_text(encoding="utf-8"))
    assert len(prep["classes"]) == 2 and all(c["students"] == 3 for c in prep["classes"])
    assert "ABC2-B" in r.stdout


def test_fake_fill_tool_runs_scripts_to_finish(tmp_path):
    """tools/fake_fill.py (점검표 7-A — AI 없이 스크립트만): 가짜 시험 폴더가 finish까지 가서 PDF 2개·엑셀이 생긴다."""
    import make_fake_exam
    base = tmp_path / "강사 폴더"
    make_fake_exam.main([str(base), "--students", "3"])
    ex = base / "가짜 시험"
    tool = str(__import__("pathlib").Path(make_fake_exam.__file__).parent / "fake_fill.py")
    r = subprocess.run([UV, "run", "--quiet", tool, str(ex)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len(list((ex / "채점 답안지").glob("*.pdf"))) == 2 and (ex / "가짜 시험.xlsx").exists()
    me = str(__import__("pathlib").Path(classify.__file__).parent / "dawoni.py")
    r = subprocess.run([UV, "run", "--quiet", me, "read-check", str(ex), "--class", "가나 1반"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "가나 1반: 학생 3명(명단 3)" in r.stdout and "ABC2-B" not in r.stdout, r.stdout + r.stderr
    rc = json.loads((ex / "dawoni" / "read_check.json").read_text(encoding="utf-8"))["classes"][0]
    assert rc["names_confirmed"] == 3 and rc["read"] == 3
    r = subprocess.run([UV, "run", "--quiet", me, "read-prep", str(ex), "--class", "없는 반"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode != 0 and "그런 반이 없습니다" in r.stdout + r.stderr

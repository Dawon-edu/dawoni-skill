"""2단계 시험: check.py · scores_xlsx.py · marked_pdf.py — 가짜 시험(가명 학생)과 1단계의 가짜 답안지로."""
import copy
import json
from pathlib import Path

import numpy as np
import openpyxl
import pymupdf
import pytest

import check as check_mod
import fakesheet as fs
import layout
import marked_pdf
import pages
import scores_xlsx
import students as students_mod
import template
from state_lib import read_json, write_json
from test_scripts import make_pdf

EXAM = {
    "version": 1, "title": "가짜 시험", "total": 20,
    "items": [
        {"id": "1", "name": "1번", "cells": [{"id": "1-(1)", "points": 3, "band": "1-1"},
                                              {"id": "1-(2)", "label": "1-(2)\n결과", "points": 3, "band": "1-2"}]},
        {"id": "2", "name": "2번", "cells": [{"id": "2-A", "points": 4, "band": "2-1"}, {"id": "2-B", "points": 4, "band": "2-2"}]},
        {"id": "3", "name": "3번", "cells": [{"id": "3-(1)", "points": 4, "band": "3-1"}, {"id": "3-(2)", "points": 2, "band": "3-2"}]},
    ],
}


def stu(cls, no, name, scores, **kw):
    cells = {cid: {"score": v, "reason": "이유 " + cid if v is not None and v < 3 else ""} for cid, v in scores.items()}
    d = {"class": cls, "no": no, "name": name, "name_confirmed": True, "status": "graded", "cells": cells}
    d.update(kw)
    return d


S1 = {"1-(1)": 3, "1-(2)": 1, "2-A": 4, "2-B": 0, "3-(1)": 2, "3-(2)": 2}
S2 = {"1-(1)": 0, "1-(2)": 3, "2-A": 2, "2-B": 4, "3-(1)": 4, "3-(2)": 1}


def write_state(work, scan_students=()):
    d = Path(work) / "dawoni"
    write_json(d / "exam.json", EXAM)
    write_json(d / "classes.json", {"classes": [{"id": "가반"}, {"id": "나반"}]})
    write_json(d / "students/가반/01.json", stu("가반", 1, "가명A", S1, **({"scan": scan_students[0]} if scan_students else {})))
    write_json(d / "students/가반/02.json", {"class": "가반", "no": 2, "name": "가명B", "name_confirmed": True,
                                             "status": "absent", "cells": {}, "note": ""})
    write_json(d / "students/가반/03.json", stu("가반", 3, "가명C", S2, name_confirmed=False,
                                                **({"scan": scan_students[1]} if scan_students else {})))
    write_json(d / "students/나반/01.json", stu("나반", 1, "가명D", S1))


def test_check_ok_and_errors(tmp_path):
    write_state(tmp_path)
    errors, warnings, stats = check_mod.check(tmp_path)
    assert errors == [] and stats["students"] == 4 and stats["absent"] == 1 and stats["name_unconfirmed"] == 1
    d = tmp_path / "dawoni"
    s = read_json(d / "students/가반/01.json")
    s["cells"]["9-9"] = {"score": 1}                       # 모르는 칸
    s["cells"]["2-A"]["score"] = 5                          # 배점 초과
    s["cells"]["2-B"]["score"] = -1                         # 음수
    del s["cells"]["3-(2)"]["score"]                        # 누락
    write_json(d / "students/가반/01.json", s)
    s = read_json(d / "students/가반/03.json")
    s["no"] = 1                                             # 같은 반 같은 번호
    write_json(d / "students/가반/03.json", s)
    ex = read_json(d / "exam.json")
    ex["total"] = 30                                        # 배점 합 불일치
    write_json(d / "exam.json", ex)
    errors, _, _ = check_mod.check(tmp_path)
    text = "\n".join(errors)
    for needle in ("모르는 칸 ID '9-9'", "배점 3보다 큽니다".replace("3", "4"), "음수", "점수가 없습니다", "번호 1가 두 학생", "total(30)"):
        assert needle in text, needle
    assert check_mod.main([str(tmp_path)]) == 1


def test_check_absent_with_score_and_sheet_name(tmp_path):
    write_state(tmp_path)
    d = tmp_path / "dawoni"
    s = read_json(d / "students/가반/02.json")
    s["cells"] = {"1-(1)": {"score": 1}}
    write_json(d / "students/가반/02.json", s)
    write_json(d / "classes.json", {"classes": [{"id": "가반"}, {"id": "나/반"}]})
    errors, _, _ = check_mod.check(tmp_path)
    assert any("미응시" in e for e in errors) and any("시트 이름" in e for e in errors)


def test_xlsx(tmp_path):
    write_state(tmp_path)
    s = read_json(tmp_path / "dawoni/students/가반/01.json")
    s["cells"]["2-B"]["review"] = True
    s["cells"]["2-B"]["review_reason"] = "판독 불확실"
    write_json(tmp_path / "dawoni/students/가반/01.json", s)
    out = tmp_path / "점수표.xlsx"
    assert scores_xlsx.main([str(tmp_path), "-o", str(out)]) == 0
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["전체 요약", "가반", "나반", "채점 근거"]
    ws = wb["가반"]
    heads = [c.value for c in ws[3]]
    assert heads == ["번호", "반", "이름", "1-(1)", "1-(2)\n결과", "1번 계", "2-A", "2-B", "2번 계", "3-(1)", "3-(2)", "3번 계",
                     "총점", "석차", "비고"]
    assert [c.value for c in ws[4]][3:13] == [3, 3, 6, 4, 4, 8, 4, 2, 6, 20]
    assert ws["F5"].value == "=SUM(D5:E5)" and ws["M5"].value == "=F5+I5+L5"
    assert ws["N5"].value == "=RANK(M5,$M$5:$M$7)"
    # 미응시: 점수 칸·석차가 비고 수식 오류가 없게 비어 있다
    assert ws["D6"].value is None and ws["M6"].value is None and ws["N6"].value is None and "미응시" in ws["O6"].value
    # 이름 미확인, 검토 필요 칸 노랑 + 비고
    assert ws["C7"].value.endswith("(이름 확인)")
    assert ws["H5"].fill.fgColor.rgb.endswith("FFFF00") and "2-B 판독 불확실" in ws["O5"].value
    assert ws["C8"].value == "평균" and ws["D8"].value == "=AVERAGE(D5:D7)" and ws["D11"].value == "=COUNT(M5:M7)"
    summ = wb["전체 요약"]
    assert summ["C3"].value == "1번 평균(6)" and summ["F3"].value == "총점 평균(20)"
    assert summ["B4"].value == "=COUNT('가반'!M5:M7)" and summ["B5"].value == "=COUNT('나반'!M5:M5)"
    reasons = wb["채점 근거"]
    rows = list(reasons.iter_rows(min_row=2, values_only=True))
    assert ("가반", "가명A", "1-(2) 결과", 1, 3, "이유 1-(2)") in rows
    assert all(r[0] != "가반" or r[1] != "가명B" for r in rows)    # 미응시는 근거에 없음


def test_xlsx_other_exam_shape(tmp_path):
    """문항·칸 수가 예시와 달라도 열이 exam.json에서 만들어진다 (칸 1개짜리 문항 포함)."""
    write_state(tmp_path)
    ex = copy.deepcopy(EXAM)
    ex["items"] = [{"id": "1", "cells": [{"id": "1-(1)", "points": 3}]},
                   {"id": "2", "name": "둘째", "cells": [{"id": "2-A", "points": 4}, {"id": "2-B", "points": 4}, {"id": "3-(1)", "points": 4}]}]
    ex["total"] = 15
    write_json(tmp_path / "dawoni/exam.json", ex)
    for p in (tmp_path / "dawoni/students").glob("*/*.json"):
        s = read_json(p)
        s["cells"] = {k: v for k, v in s["cells"].items() if k in ("1-(1)", "2-A", "2-B", "3-(1)")}
        write_json(p, s)
    out = tmp_path / "x.xlsx"
    assert scores_xlsx.main([str(tmp_path), "-o", str(out)]) == 0
    ws = openpyxl.load_workbook(out)["가반"]
    assert [c.value for c in ws[3]][3:] == ["1-(1)", "1번 계", "2-A", "2-B", "3-(1)", "둘째 계", "총점", "석차", "비고"]


# ---------- PDF ----------

def make_scan(tmp_path, rot=90):
    """가짜 스캔 PDF(학생 둘: 표지 + 답안), 쪽 그림·칸·양식까지 1단계 스크립트로 만든다. → scan 항목 둘."""
    scan = tmp_path / "입력" / "스캔 가.pdf"
    scan.parent.mkdir(parents=True)
    make_pdf(scan, [(fs.cover(), rot), (fs.sheet(), rot), (fs.cover(), rot), (fs.sheet(scribble=True, seed=2), rot)])
    pd = tmp_path / "dawoni" / "pages" / "가"
    pages.main([str(scan), "-o", str(pd)])
    layout.main([str(pd)])
    students_mod.main([str(pd / "layout_pages.json")])
    template.main([str(pd / "layout_pages.json"), "-o", str(tmp_path / "dawoni" / "layout.json")])
    ent = lambda pg: {"file": "입력/스캔 가.pdf", "pages_dir": "dawoni/pages/가", "pages": pg}   # noqa: E731
    return [ent([1, 2]), ent([3, 4])]


@pytest.mark.parametrize("rot", [90, 270])
def test_marked_pdf(tmp_path, rot):
    write_state(tmp_path, make_scan(tmp_path, rot))
    out = tmp_path / "결과" / "가.pdf"
    rep = tmp_path / "보고.json"
    assert marked_pdf.main([str(tmp_path), "--class", "가반", "-o", str(out), "--report", str(rep)]) == 0
    doc = pymupdf.open(str(out))
    assert len(doc) == 4                                   # 학생 2명 × (표지 + 답안), 미응시·스캔 없는 학생은 빠짐
    summ = read_json(rep)["summary"]
    assert summ["outside"] == 0 and summ["reason_fallback"] == 0 and summ["pages"] == 4
    pm = read_json(tmp_path / "dawoni/pages/가/pages.json")["pages"]
    lp = read_json(tmp_path / "dawoni/pages/가/layout_pages.json")["pages"]
    for i, page in enumerate(doc):
        assert page.rotation == pm[i]["rot_cw"] % 360      # 열었을 때 바로 선다
        pix = page.get_pixmap(dpi=200)
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
        r, g, b = (a[..., k].astype(int) for k in range(3))
        red = (r > 150) & (r - g > 90) & (r - b > 90)
        assert red.sum() > 200
        res = lp[i]["resolved"]
        allow = np.zeros(red.shape, bool)
        boxes = []
        if res["kind"] == "cover":
            boxes += [x["box"] for x in res["score_rows"]]
            x0, y0, x1, y1 = res["total_slot"]
            boxes.append([x0 - (x1 - x0), y0, x1, y1])
        else:
            for bd in res["bands"]:
                boxes.append(bd["score_box"])
                boxes += [an["box"] for an in bd["answers"]]
        for p in read_json(rep)["placed"]:                   # 소문항 표시(동그라미·빗금·세모)는 표시 자리 둘레
            if p["kind"] == "mark" and p["tag"].split(":")[1] == f"p{i + 1}":
                boxes.append(p["rect"])
        for x0, y0, x1, y1 in boxes:
            allow[max(0, int(y0) - 6):int(y1) + 6, max(0, int(x0) - 6):int(x1) + 6] = True
        assert (red & ~allow).sum() < 30                    # 글씨가 칸 밖으로 나가지 않는다
        if res["kind"] == "answer":                         # 칸 점수는 점수 칸 안에
            for bd in res["bands"]:
                x0, y0, x1, y1 = bd["score_box"]
                assert red[int(y0):int(y1), int(x0):int(x1)].sum() > 30
    # 원본 쪽 그림을 다시 넣지 않았다 — 이미지 수 = 스캔 쪽 수
    assert sum(len(p.get_images()) for p in doc) == 4


def test_marked_pdf_refuses_bad_state(tmp_path, capsys):
    write_state(tmp_path, make_scan(tmp_path))
    s = read_json(tmp_path / "dawoni/students/가반/01.json")
    s["cells"]["1-(1)"]["score"] = 99
    write_json(tmp_path / "dawoni/students/가반/01.json", s)
    assert marked_pdf.main([str(tmp_path), "--class", "가반", "-o", str(tmp_path / "x.pdf")]) == 1
    assert not (tmp_path / "x.pdf").exists()


def test_fonts_without_any_system_font(monkeypatch):
    """PC에 한글 글꼴이 하나도 없어도(CI·리눅스 최소 설치) pymupdf 내장 CJK로 돌아간다."""
    monkeypatch.setattr(marked_pdf, "main_font_candidates", lambda: [])
    monkeypatch.setattr(marked_pdf, "symbol_font_candidates", lambda: [])
    f = marked_pdf.Fonts()
    assert f.specs == [("builtin", marked_pdf.BUILTIN)] and f.main_label == marked_pdf.BUILTIN
    assert f.width_pt("정답", 10) > 0
    runs = f.runs("정답 ⁵ \u0e01", count=True)
    assert "".join(t for _, t in runs) == "정답 5 ?" and f.missing == {"\u0e01": 1} and f.subst == {"⁵": 1}


def test_font_search_order(monkeypatch, tmp_path):
    win = tmp_path / "malgunbd.ttf"
    mac = tmp_path / "mac.ttc"
    win.write_bytes(b"x")
    mac.write_bytes(b"x")
    monkeypatch.setattr(marked_pdf, "main_font_candidates", lambda: [tmp_path / "없음.ttf", win, mac])
    monkeypatch.setattr(marked_pdf, "symbol_font_candidates", lambda: [])
    monkeypatch.setattr(pymupdf, "Font", lambda *a, **k: pytest.skip("가짜 글꼴 파일") if k.get("fontfile") else object())
    with pytest.raises(pytest.skip.Exception):
        marked_pdf.Fonts()   # 첫 번째로 있는 파일(win)을 열려고 했다는 것까지만 확인


def test_marked_pdf_builtin_font(tmp_path):
    write_state(tmp_path, make_scan(tmp_path))
    rep = tmp_path / "r.json"
    assert marked_pdf.main([str(tmp_path), "--class", "가반", "-o", str(tmp_path / "a.pdf"), "--report", str(rep),
                            "--font", "builtin"]) == 0
    summ = read_json(rep)["summary"]
    assert summ["font"] == "korea" and summ["pages"] == 4 and summ["outside"] == 0


def test_marks_can_be_turned_off(tmp_path):
    write_state(tmp_path, make_scan(tmp_path))
    rep = tmp_path / "r.json"
    marked_pdf.main([str(tmp_path), "--class", "가반", "-o", str(tmp_path / "a.pdf"), "--report", str(rep)])
    on = [p for p in read_json(rep)["placed"] if p["kind"] == "mark"]
    marked_pdf.main([str(tmp_path), "--class", "가반", "-o", str(tmp_path / "b.pdf"), "--report", str(rep), "--no-marks"])
    off = [p for p in read_json(rep)["placed"] if p["kind"] == "mark"]
    assert on and all(p["inside"] for p in on) and off == []
    sizes = {p["rect"][2] - p["rect"][0] for p in on}
    assert max(sizes) - min(sizes) <= 1                      # 모든 칸 같은 크기


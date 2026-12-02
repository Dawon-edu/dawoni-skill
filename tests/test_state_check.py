"""2단계 검수: check.py의 scan.pages는 쪽 수를 박지 않는다(답안 쪽이 여럿인 양식)."""
from pathlib import Path

import check as check_mod
from state_lib import read_json, write_json
from test_output import make_scan, write_state


def _set_pages(work, pages):
    p = work / "dawoni/students/가반/01.json"
    s = read_json(p)
    s["scan"] = {"file": "입력/가.pdf", "pages_dir": "dawoni/pages/가", "pages": pages}
    write_json(p, s)
    errors, _, _ = check_mod.check(work)
    return [e for e in errors if "scan.pages" in e]


def test_scan_pages_any_count(tmp_path):
    write_state(tmp_path)
    assert _set_pages(tmp_path, [1, 2]) == []
    assert _set_pages(tmp_path, [1, 2, 3]) == []          # 표지 + 답안 2쪽
    assert _set_pages(tmp_path, []) != []
    assert _set_pages(tmp_path, [0, 2]) != []
    assert _set_pages(tmp_path, [True, 2]) != []


def test_broken_font_file_falls_through(monkeypatch, tmp_path, capsys):
    """2단계 추가 검수: 있지만 읽지 못하는 글꼴 파일은 조용히 건너뛰고, 내장 글꼴로 떨어지면 알린다."""
    import marked_pdf
    bad = tmp_path / "malgun.ttf"
    bad.write_bytes(b"not a font")
    monkeypatch.setattr(marked_pdf, "main_font_candidates", lambda: [tmp_path / "없음.ttf", bad])
    monkeypatch.setattr(marked_pdf, "symbol_font_candidates", lambda: [bad])
    f = marked_pdf.Fonts()
    assert f.is_builtin and f.specs == [("builtin", marked_pdf.BUILTIN)]
    write_state(tmp_path, make_scan(tmp_path))
    assert marked_pdf.main([str(tmp_path), "--class", "가반", "-o", str(tmp_path / "a.pdf")]) == 0
    assert "내장 글꼴로 썼습니다" in capsys.readouterr().out


# ── 3단계: rubric.json 검사 ──
def _rubric_for(work):
    from state_lib import load_exam
    cells = {}
    for c in load_exam(work)["cells"]:
        p = c["points"]
        cells[c["id"]] = {"answer": "가짜 정답", "source": "해설지", "criteria": [
            {"id": "R1", "points": p - 1, "desc": "핵심 서술", "accept": ["다른 표현"], "lost_reason": "서술 부족"},
            {"id": "R2", "points": 1, "desc": "단위", "lost_reason": "단위 없음"}]}
    write_json(Path(work) / "dawoni/rubric.json", {"version": 1, "cells": cells,
                                                  "asked": [{"id": "Q1", "cell": "2-A", "question": "?", "recommend": "네", "answer": "네"}]})


def test_rubric_check_ok_and_errors(tmp_path):
    write_state(tmp_path)
    _rubric_for(tmp_path)
    errors, warnings, stats = check_mod.check(tmp_path)
    assert errors == [] and stats["rubric_cells"] == 6 and stats["rubric_asked"] == 1 and stats["rubric_unanswered"] == 0
    assert check_mod.main([str(tmp_path), "--rubric"]) == 0
    p = tmp_path / "dawoni/rubric.json"
    r = read_json(p)
    r["cells"]["9-9"] = r["cells"]["2-A"]                               # 모르는 칸
    del r["cells"]["2-B"]                                               # 루브릭 없는 칸
    r["cells"]["1-(1)"]["criteria"][0]["points"] = 1                    # 합 불일치
    r["cells"]["1-(2)"]["criteria"] = []                                # 빈 기준
    r["cells"]["3-(1)"]["criteria"][1]["id"] = "R1"                     # 기준 ID 중복
    r["cells"]["3-(2)"]["criteria"][0]["desc"] = " "                    # 설명 없음
    r["cells"]["2-A"]["no_partial"] = True                              # 부분점수 없음인데 기준 둘
    r["asked"][0]["answer"] = ""                                        # 답 없는 물음
    r["cells"]["3-(2)"]["common_wrong"] = [{"case": "x", "reason": "y", "points": 99}]   # 흔한 오답 점수가 배점 밖
    r["cells"]["2-A2"] = "글"                                            # 칸 내용이 {…}가 아님 — 멈추지 않고 오류로
    write_json(p, r)
    errors, warnings, stats = check_mod.check(tmp_path)
    text = "\n".join(errors)
    for needle in ("모르는 칸 ID '9-9'", "칸 '2-B'의 기준이 없습니다", "기준 점수 합(2)이 배점(3)", "칸 '1-(2)'에 기준",
                   "기준 'R1'가 두 번", "설명(desc)이 없습니다", "부분점수 없음인데 기준이 2개",
                   "흔한 오답 점수 99", "칸 '2-A2'의 내용이"):
        assert needle in text, needle
    assert "강사 답이 아직 없습니다" in "\n".join(warnings) and stats["rubric_unanswered"] == 1
    assert check_mod.main([str(tmp_path), "--rubric"]) == 1


def test_rubric_only_without_students(tmp_path):
    import shutil
    write_state(tmp_path)
    _rubric_for(tmp_path)
    shutil.rmtree(tmp_path / "dawoni/students")
    (tmp_path / "dawoni/classes.json").unlink()
    assert check_mod.main([str(tmp_path), "--rubric"]) == 0
    assert check_mod.main([str(tmp_path)]) == 1            # 학생 검사는 반이 없다고 막는다
    (tmp_path / "dawoni/rubric.json").unlink()
    assert check_mod.main([str(tmp_path), "--rubric"]) == 1

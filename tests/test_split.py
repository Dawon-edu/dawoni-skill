"""8·9단계: 애매한 판단의 줄 목록(cases.py) · 기호 개수 세기(answer_check) · 사용량(dawoni usage). 가짜 상태 파일만. (서술 칸 두 번 채점은 실측 뒤 뺐다.)"""
import answer_check
import cases
import grade_pack
import merge_grades
from state_lib import read_json, write_json
from test_grade import CLS, _work


def _els(r2, phrase="", r1_points=2):
    """1-(2)의 요소 판단: R1(단계 기준)은 r1_points를 받음, R2는 r2 판단."""
    return [{"id": "R1", "judge": "충족" if r1_points == 2 else "없음", "points": r1_points, "other": 2 - r1_points, "phrase": ""},
            {"id": "R2", "judge": r2, "phrase": phrase}]


def _graded(w, items):
    write_json(w / "dawoni" / "grades" / CLS / "a.json", {"items": items})
    merge_grades.merge(w, CLS)


def _cell(w, no):
    return read_json(w / "dawoni" / "students" / CLS / f"{no:02d}.json")["cells"]["1-(2)"]


def test_elements_merge_and_mismatch(tmp_path):
    w = _work(tmp_path)
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "  식만   썼음 ")},
                {"student": 3, "cell": "1-(2)", "score": 4, "reason": "값 틀림", "elements": _els("없음")}])      # 점수 합 2 ≠ 4
    c1, c3 = _cell(w, 1), _cell(w, 3)
    assert c1["elements"][1] == {"id": "R2", "judge": "애매-인정", "phrase": "식만 썼음", "points": 2, "other": 0} and "elements_bad" not in c1
    assert c3["elements_bad"] and c3["review"] and "요소 판단과 점수가 안 맞음" in c3["review_reason"]
    errors, warnings = [], []
    check_mod = __import__("check")
    check_mod.check_elements(w, check_mod.check_exam(w, errors, warnings), ["가반"], warnings)
    assert any("안 맞는" in x for x in warnings)


def test_cases_lines_table_and_review_marks(tmp_path):
    w = _work(tmp_path)
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "식만 씀")},
                {"student": 3, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "elements": _els("애매-불인정", "값 없음")}])
    lines, cs = cases.build(w, min_pair=1)
    assert len(lines) == 1 and lines[0]["total"] == 2 and [r["side"] for r in lines[0]["rows"]] == ["인정", "불인정"] and lines[0]["lean"] == "갈림"
    assert lines[0]["rows"][0]["delta"] == 2 and lines[0]["rows"][0]["examples"] == ["식만 씀"]
    t = "\n".join(cases.table(w, cs))
    assert "인정함 (+2점) · 1명" in t and "(같은 칸·기준) · 인정 안 함 · 1명" in t and "값 틀림" in t
    assert "애매: 값 틀림" in _cell(w, 1)["review_reason"] and _cell(w, 1)["review"] and _cell(w, 1)["score"] == 4     # 점수는 안 바뀐다
    lines2, cs2 = cases.build(w, min_pair=3)                    # 문턱 미만은 표에 안 들고 칸별 검토로 남는다
    assert not lines2[0]["shown"] and cs2["small"] == {"pairs": 1, "cells": 2} and _cell(w, 1)["review"]


def test_review_marks_follow_teacher_and_do_not_change_scores(tmp_path):
    w = _work(tmp_path)
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "식만 씀")},
                {"student": 2, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "표만 씀")},
                {"student": 3, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "elements": _els("애매-불인정", "값 없음")}])
    cases.build(w, min_pair=1)
    assert [_cell(w, n)["score"] for n in (1, 2, 3)] == [4, 4, 2] and all(_cell(w, n)["review"] for n in (1, 2, 3))      # 점수는 그대로, 검토만
    merge_grades.teacher_set(w, CLS, 2, "1-(2)", 3, "")                       # 강사가 2번을 정하면 그 칸은 풀리고 표시가 안 붙는다
    cases.apply_cases(w)
    assert not _cell(w, 2)["review"] and _cell(w, 2)["score"] == 3 and _cell(w, 1)["review"]
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("충족")}])                   # 애매가 없어지면 표시도 풀린다
    cases.apply_cases(w)
    assert not _cell(w, 1)["review"] and "애매" not in _cell(w, 1)["review_reason"]
    merge_grades.accept_rest(w, CLS)
    cases.apply_cases(w)
    assert not _cell(w, 3)["review"] and _cell(w, 3)["by"] == "강사"


def test_teacher_mark_survives_remerge_and_rescore_brings_it_back(tmp_path):
    """finish처럼 합치기 → --apply를 되풀이해도 강사가 푼 칸은 다시 표시되지 않고, 판독을 고쳐 다시 채점하면 새 판단대로 다시 붙는다(검수)."""
    import os
    w = _work(tmp_path)
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "식만 씀")},
                {"student": 3, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "review": True, "review_reason": "단계 사이",
                 "elements": _els("애매-불인정", "값 없음")}])
    cases.apply_cases(w)
    assert _cell(w, 3)["review_reason"] == "단계 사이, 애매: 값 틀림"
    cases.apply_cases(w)                                                       # 여러 번 불러도 같다
    assert _cell(w, 3)["review_reason"] == "단계 사이, 애매: 값 틀림"
    merge_grades.teacher_set(w, CLS, 1, "1-(2)", 4, "")
    for _ in range(2):                                                         # finish를 두 번
        merge_grades.merge(w, CLS)
        cases.apply_cases(w)
    c1 = _cell(w, 1)
    assert not c1["review"] and c1["by"] == "강사" and "amb" not in c1 and "애매" not in c1["review_reason"]
    assert _cell(w, 3)["review"] and "애매" in _cell(w, 3)["review_reason"]   # 강사가 안 본 칸은 그대로 표시
    merge_grades.mark_rescore(w, CLS, 1, "1-(2)")                              # 판독을 고쳐 다시 채점
    g = w / "dawoni" / "grades" / CLS / "b.json"
    write_json(g, {"items": [{"student": 1, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "elements": _els("애매-불인정", "값 비슷")}]})
    f = w / "dawoni" / "students" / CLS / "01.json"
    os.utime(g, (f.stat().st_mtime + 5, f.stat().st_mtime + 5))
    merge_grades.merge(w, CLS)
    cases.apply_cases(w)
    c1 = _cell(w, 1)
    assert c1["by"] == "AI" and c1["score"] == 2 and c1["review"] and "애매" in c1["review_reason"]


def test_new_and_changed_marks_only_after_first_table(tmp_path):
    w = _work(tmp_path)
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "식만 씀")},
                {"student": 3, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "표만 씀")}])
    lines, cs = cases.build(w, min_pair=1)
    assert not lines[0]["new"] and "(새)" not in "\n".join(cases.table(w, cs))      # 첫 표는 모두 새것이라 표시하지 않는다
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "elements": _els("애매-불인정", "식만 씀")},
                {"student": 3, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "elements": _els("애매-불인정", "표만 씀")}])
    lines, cs = cases.build(w, min_pair=1)
    assert lines[0]["changed"] and "(첫 반과 다르게 기움)" in "\n".join(cases.table(w, cs))


def test_old_step8_folder_does_not_break(tmp_path):
    """8단계 모양의 cases.json(`cases`·`aliases`)·학생 칸의 `type`·`type_from`·채점 결과의 `type`을 만나도 죽지 않는다."""
    import check as check_mod
    w = _work(tmp_path)
    write_json(w / "dawoni" / "cases.json", {"cases": [{"cell": "1-(2)", "type": "옛 유형", "score": 2, "count": 3}], "aliases": {"a": "b"}})
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "type": "옛 유형"}])
    p = w / "dawoni" / "students" / CLS / "03.json"
    s = read_json(p)
    s["cells"]["1-(2)"] = {"score": 2, "reason": "값 틀림", "review": False, "by": "AI", "type": "옛 유형", "type_from": 4}
    write_json(p, s)
    assert "앞선 판단" not in grade_pack.build(w, CLS)[0]
    errors, warnings = [], []
    check_mod.check_cases(w, check_mod.check_exam(w, errors, warnings), errors, warnings)
    assert not [e for e in errors if "cases.json" in e]
    cases.apply_cases(w)
    lines, cs = cases.build(w)
    assert lines == [] and "type" not in _cell(w, 1) and "cases" not in read_json(w / "dawoni" / "cases.json")


def test_pack_gives_prior_judgements_and_element_hint(tmp_path):
    w = _work(tmp_path)
    _graded(w, [{"student": 1, "cell": "1-(2)", "score": 4, "elements": _els("애매-인정", "식만 씀")},
                {"student": 3, "cell": "1-(2)", "score": 2, "reason": "값 틀림", "elements": _els("애매-불인정", "값 없음")}])
    cases.build(w, min_pair=1)
    text = grade_pack.build(w, CLS)[0]
    assert "요소 판단: 이 칸은 항목에 `elements`" in text and "앞선 판단 (참고)" in text and "“식만 씀”" in text


def test_count_by_sign_sets_score(tmp_path):
    w = _work(tmp_path)
    d = w / "dawoni"
    rub = read_json(d / "rubric.json")
    rub["cells"]["1-(1)"] = {"answer": "㉠ (-), ㉡ (+)", "count_by_sign": True,
                             "criteria": [{"id": "R1", "points": 1.5, "desc": "㉠", "lost_reason": "부호 틀림"}, {"id": "R2", "points": 1.5, "desc": "㉡", "lost_reason": "부호 틀림"}]}
    write_json(d / "rubric.json", rub)
    p = d / "students" / CLS / "01.json"
    s = read_json(p)
    s["transcript"]["1-1#1"]["text"] = "㉠ (-) ㉡ (-)"
    s["status"] = "graded"
    s["cells"] = {"1-(1)": {"score": 3, "reason": "", "review": False, "by": "AI"}, "1-(2)": {"score": 4, "review": False, "by": "AI"}}
    write_json(p, s)
    r = answer_check.check_class(w, CLS)
    c = read_json(p)["cells"]["1-(1)"]
    assert c["score"] == 1.5 and c["counted"] == "부호 1/2" and c["reason"] == "부호 틀림" and r["flagged"] == 1
    assert "1-(1)" in grade_pack.build(w, CLS)[0] and "스크립트가 기호를 하나씩 세어" in grade_pack.build(w, CLS)[0]


def test_check_cases_json(tmp_path):
    import check as check_mod
    w = _work(tmp_path)
    write_json(w / "dawoni" / "cases.json", {"lines": [{"cell": "9-9", "crit": "R1"}, {"cell": "8-8", "crit": "R1"}, {"cell": "1-(2)", "crit": "R1"}]})
    errors, warnings = [], []
    check_mod.check_cases(w, check_mod.check_exam(w, errors, warnings), errors, warnings)
    assert sum("cases.json" in e for e in errors) == 2


def test_usage_plan_counts_classes_within_limit():
    import dawoni
    rest = [("나", 20), ("다", 20), ("라", 10)]
    p = dawoni.usage_plan(0.5, 60, rest)          # 한 명 0.5%p, 남은 60% - 여유 10% = 50% → 나(10) 다(10) 라(5) 모두
    assert p["fit"] == 3 and p["all_cost"] == 25.0 and p["one_cost"] == 10.0
    p = dawoni.usage_plan(0.5, 25, rest)          # 15% 예산 → 나(10)만, 다는 넘음(이어서 안 센다)
    assert p["fit"] == 1 and p["fit_classes"] == ["나"] and p["fit_cost"] == 10.0
    assert dawoni.usage_plan(0.5, 8, rest)["fit"] == 0



def test_check_warns_sign_list_without_count_by_sign(tmp_path):
    import check as check_mod
    w = _work(tmp_path)
    rub = read_json(w / "dawoni" / "rubric.json")
    rub["cells"]["1-(1)"] = {"answer": "㉠ (-), ㉡ (+)", "criteria": [{"id": "R1", "points": 1.5, "desc": "㉠"}, {"id": "R2", "points": 1.5, "desc": "㉡"}]}
    write_json(w / "dawoni" / "rubric.json", rub)
    errors, warnings = [], []
    check_mod.check_rubric(w, check_mod.check_exam(w, errors, warnings), errors, warnings)
    assert any("count_by_sign이 없습니다" in x for x in warnings)

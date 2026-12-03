"""8단계: 유형 목록(cases.py) · 기호 개수 세기(answer_check) · 사용량(dawoni usage). 가짜 상태 파일만. (서술 칸 두 번 채점은 실측 뒤 뺐다.)"""
import answer_check
import cases
import grade_pack
import merge_grades
from state_lib import read_json, write_json
from test_grade import CLS, _work


def test_cases_harmonize_and_teacher_set(tmp_path):
    w = _work(tmp_path)
    d = w / "dawoni"
    write_json(d / "grades" / CLS / "a.json", {"items": [
        {"student": 1, "cell": "1-(2)", "score": 2, "reason": "r", "type": "T"}, {"student": 3, "cell": "1-(2)", "score": 3, "reason": "r", "type": "T"}]})
    merge_grades.merge(w, CLS)
    cs, changed = cases.build(w)
    assert len(cs) == 1 and cs[0]["count"] == 2 and cs[0]["score"] == 3 and changed == 1     # 같으면 높은 쪽
    assert read_json(d / "students" / CLS / "01.json")["cells"]["1-(2)"]["score"] == 3
    merge_grades.merge(w, CLS)                                                                # 다시 합쳐도
    assert cases.apply_cases(w) == 1 and read_json(d / "students" / CLS / "01.json")["cells"]["1-(2)"]["score"] == 3
    assert cases.teacher_set_case(w, "1-(2);T;1") == 0
    c = read_json(d / "students" / CLS / "03.json")["cells"]["1-(2)"]
    assert c["score"] == 1 and c["by"] == "강사" and c["type"] == "T"
    assert read_json(d / "cases.json")["cases"][0]["teacher"] is True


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


def test_cases_merge_similar_type_words(tmp_path):
    w = _work(tmp_path)
    d = w / "dawoni"
    write_json(d / "grades" / CLS / "a.json", {"items": [
        {"student": 1, "cell": "1-(2)", "score": 2, "reason": "r", "type": "식만 쓰고 까닭 없음"},
        {"student": 3, "cell": "1-(2)", "score": 3, "reason": "r", "type": "식만 있고 까닭 없음"}]})
    merge_grades.merge(w, CLS)
    assert len(cases.build(w)[0]) == 2
    cases.merge_types(w, "1-(2);식만 있고 까닭 없음;식만 쓰고 까닭 없음")
    cs = read_json(d / "cases.json")
    assert len(cs["cases"]) == 1 and cs["cases"][0]["count"] == 2 and len(cs["aliases"]) == 1
    merge_grades.merge(w, CLS)                      # 다시 합쳐도 합친 말이 유지된다
    cases.apply_cases(w)
    assert read_json(d / "students" / CLS / "03.json")["cells"]["1-(2)"]["type"] == "식만 쓰고 까닭 없음"
    assert read_json(d / "students" / CLS / "01.json")["cells"]["1-(2)"]["score"] == 3   # 같은 유형 → 높은 쪽으로


def test_check_cases_json(tmp_path):
    import check as check_mod
    w = _work(tmp_path)
    write_json(w / "dawoni" / "cases.json", {"cases": [{"cell": "9-9", "type": "x", "score": 1}, {"cell": "1-(2)", "type": "y", "score": 9}]})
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



def test_case_set_keeps_individual_teacher_fix(tmp_path):
    """강사가 한 학생 칸을 따로 정한 것(fix --teacher)은 유형 결정(fix --case)이 덮지 않는다. '남은 것은 다 그대로'는 덮는다."""
    w = _work(tmp_path)
    d = w / "dawoni"
    write_json(d / "grades" / CLS / "a.json", {"items": [
        {"student": 1, "cell": "1-(2)", "score": 2, "reason": "r", "type": "T"}, {"student": 3, "cell": "1-(2)", "score": 2, "reason": "r", "type": "T"}]})
    merge_grades.merge(w, CLS)
    cases.build(w)
    merge_grades.teacher_set(w, CLS, 1, "1-(2)", 4, "")                    # 강사가 1번만 따로 4점
    s1 = read_json(d / "students" / CLS / "01.json")
    s1["cells"]["1-(2)"]["type"] = "T"
    write_json(d / "students" / CLS / "01.json", s1)
    merge_grades.accept_rest(w, CLS)
    assert cases.teacher_set_case(w, "1-(2);T;1") == 0
    assert read_json(d / "students" / CLS / "01.json")["cells"]["1-(2)"]["score"] == 4
    assert read_json(d / "students" / CLS / "03.json")["cells"]["1-(2)"]["score"] == 1


def test_check_warns_sign_list_without_count_by_sign(tmp_path):
    import check as check_mod
    w = _work(tmp_path)
    rub = read_json(w / "dawoni" / "rubric.json")
    rub["cells"]["1-(1)"] = {"answer": "㉠ (-), ㉡ (+)", "criteria": [{"id": "R1", "points": 1.5, "desc": "㉠"}, {"id": "R2", "points": 1.5, "desc": "㉡"}]}
    write_json(w / "dawoni" / "rubric.json", rub)
    errors, warnings = [], []
    check_mod.check_rubric(w, check_mod.check_exam(w, errors, warnings), errors, warnings)
    assert any("count_by_sign이 없습니다" in x for x in warnings)

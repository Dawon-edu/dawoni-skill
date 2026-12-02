"""5단계: 채점 묶음(grade_pack) · 점수 합치기(merge_grades) · 강사 점수 구분. 가짜 상태 파일만(그림 없음)."""
import json

import pytest

import check as check_mod
import grade_pack
import merge_grades
from state_lib import read_json, write_json

CLS = "가반"


def _work(tmp):
    d = tmp / "dawoni"
    write_json(d / "exam.json", {"version": 1, "title": "시험", "total": 7, "items": [
        {"id": "1", "cells": [{"id": "1-(1)", "points": 3, "band": "1-1"}, {"id": "1-(2)", "points": 4, "band": "1-2"}]}]})
    write_json(d / "classes.json", {"classes": [{"id": CLS}]})
    write_json(d / "layout.json", {"answer": {"bands": [{"id": "1-1", "answers": [{"id": "1-1#1"}]},
                                                       {"id": "1-2", "answers": [{"id": "1-2#1"}, {"id": "1-2#2"}]}]}})
    write_json(d / "rubric.json", {"version": 1, "cells": {
        "1-(1)": {"answer": "12 N", "no_partial": True, "criteria": [{"id": "R1", "points": 3, "desc": "12 N", "lost_reason": "값 틀림"}]},
        "1-(2)": {"answer": "x", "criteria": [{"id": "R1", "points": 2, "desc": "식", "levels": [{"points": 2, "desc": "a"}, {"points": 1, "desc": "b"}],
                                              "lost_reason": "식 틀림"},
                                             {"id": "R2", "points": 2, "desc": "값", "lost_reason": "값 틀림"}]}},
        "asked": [{"id": "Q1", "cell": "1-(2)", "question": "2점?", "recommend": "네", "answer": "네"}]})
    pd = tmp / "dawoni" / "pages" / "가"
    write_json(pd / "students.json", {"source": "가.pdf", "students": [{"index": i, "pages": [2 * i - 1, 2 * i]} for i in (1, 2, 3)]})
    write_json(d / "views" / CLS / "002_views.json", {"blank": ["1-1#1", "1-2#1", "1-2#2"], "page": 4, "cells": []})
    write_json(d / "views" / CLS / "001_views.json", {"blank": [], "page": 2, "cells": []})
    write_json(d / "views" / CLS / "003_views.json", {"blank": [], "page": 6, "cells": []})
    texts = {1: ("12 N", ["식 A", "답 B"], ["B"]), 2: ("", ["", ""], []), 3: ("", ["식 [판독불가]", "답"], [])}
    for i in (1, 2, 3):
        t1, t2, unc = texts[i]
        write_json(d / "students" / CLS / f"{i:02d}.json", {
            "class": CLS, "no": i, "name": f"학생{i}", "name_confirmed": True, "status": "read",
            "scan": {"file": "가.pdf", "pages_dir": "dawoni/pages/가", "pages": [2 * i - 1, 2 * i]}, "cells": {},
            "transcript": {"1-1#1": {"text": t1, "uncertain": [], "by": "AI"},
                           "1-2#1": {"text": t2[0], "uncertain": unc, "by": "AI"}, "1-2#2": {"text": t2[1], "uncertain": [], "by": "AI"}}})
    return tmp


def test_pack_blank_check_and_grade(tmp_path):
    w = _work(tmp_path)
    text, n, autos = grade_pack.build(w, CLS)
    assert autos == {"1-(1)": [2], "1-(2)": [2]}     # 2번 학생 = 빈 칸 판정에 든 것
    assert "강사의 답: 2점? → 네" in text
    assert "학생 3 (그림: 쪽 6) | (판독문이 빈 칸인데" in text   # 판독문 ""인데 빈 칸 판정에 없음 → 그림 확인
    assert "(짐작으로 읽음: B)" in text and "[1-2#1] 식 A" in text
    assert n == 4        # 학생 1·3의 2칸씩(3의 1-(1)은 그림 확인 항목)


def test_merge_validates_and_marks(tmp_path):
    w = _work(tmp_path)
    g = w / "dawoni" / "grades" / CLS
    write_json(g / "x.json", {"items": [
        {"student": 1, "cell": "1-(1)", "score": 3, "reason": "정답"},
        {"student": 1, "cell": "1-(2)", "score": 3, "reason": "값 틀림", "ask": "B가 A로 읽히면 점수가 갈림"},
        {"student": 3, "cell": "1-(1)", "score": 0, "reason": "무응답"},
        {"student": 3, "cell": "1-(2)", "score": 2.5, "reason": "x"},     # 0.5 단위 허용, 범위 안, 루브릭 없는 점수
        {"student": 9, "cell": "1-(1)", "score": 1, "reason": "x"}]})
    r = merge_grades.merge(w, CLS)
    assert r["blank_auto"] == 2 and len(r["rejected"]) == 1 and r["asked"] == 1
    s1 = read_json(w / "dawoni" / "students" / CLS / "01.json")
    assert s1["status"] == "graded" and s1["cells"]["1-(1)"]["reason"] == ""    # 만점은 이유 없음
    assert s1["cells"]["1-(2)"]["review"] is True
    assert s1["transcript"]["1-2#1"]["ask"].startswith("B가")                    # 짐작으로 읽은 칸에 ask
    s2 = read_json(w / "dawoni" / "students" / CLS / "02.json")
    assert s2["cells"]["1-(2)"] == {"score": 0, "reason": "무응답", "memo": "", "review": False, "review_reason": "", "by": "AI"}
    s3 = read_json(w / "dawoni" / "students" / CLS / "03.json")
    assert s3["cells"]["1-(2)"]["review"] and "루브릭에 없는 점수" in s3["cells"]["1-(2)"]["review_reason"]
    assert r["off_rubric"] == ["3:1-(2)=2.5"]
    assert check_mod.main([str(w)]) in (0, 1)   # 검사가 새 키(by·ask·rescore)에서 멈추지 않는다


def test_teacher_score_is_kept_and_rescore(tmp_path):
    w = _work(tmp_path)
    g = w / "dawoni" / "grades" / CLS
    write_json(g / "x.json", {"items": [{"student": 1, "cell": "1-(1)", "score": 0, "reason": "값 틀림"},
                                       {"student": 1, "cell": "1-(2)", "score": 4}, {"student": 3, "cell": "1-(1)", "score": 0, "reason": "무응답"},
                                       {"student": 3, "cell": "1-(2)", "score": 4}]})
    merge_grades.merge(w, CLS)
    merge_grades.teacher_set(w, CLS, 1, "1-(1)", "3", "", "강사가 만점으로")
    c = read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(1)"]
    assert c["score"] == 3 and c["by"] == "강사" and c["ai_score"] == 0
    merge_grades.merge(w, CLS)                                  # 다시 합쳐도 강사 점수는 그대로
    assert read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(1)"]["score"] == 3
    merge_grades.mark_rescore(w, CLS, 1, "1-(1)")
    text, n, _ = grade_pack.build(w, CLS, only_needed=True)
    assert n == 1 and "학생 1" in text and "학생 3 " not in text


def test_regrade_clears_old_ask(tmp_path):
    w = _work(tmp_path)
    g = w / "dawoni" / "grades" / CLS
    write_json(g / "x.json", {"items": [{"student": 1, "cell": "1-(2)", "score": 3, "reason": "값 틀림", "ask": "B에 따라 갈림"}]})
    merge_grades.merge(w, CLS)
    assert "ask" in read_json(w / "dawoni" / "students" / CLS / "01.json")["transcript"]["1-2#1"]
    write_json(g / "x.json", {"items": [{"student": 1, "cell": "1-(2)", "score": 3, "reason": "값 틀림"}]})
    merge_grades.merge(w, CLS)
    assert "ask" not in read_json(w / "dawoni" / "students" / CLS / "01.json")["transcript"]["1-2#1"]


def test_band_id_is_accepted_as_cell(tmp_path):
    w = _work(tmp_path)
    write_json(w / "dawoni" / "grades" / CLS / "x.json", {"items": [{"student": 1, "cell": "1-1", "score": 3}]})   # band 이름으로 쓴 것
    r = merge_grades.merge(w, CLS)
    assert not r["rejected"]
    assert read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(1)"]["score"] == 3


def test_duplicate_in_one_file_is_rejected(tmp_path):
    w = _work(tmp_path)
    write_json(w / "dawoni" / "grades" / CLS / "x.json", {"items": [
        {"student": 1, "cell": "1-(1)", "score": 3}, {"student": 1, "cell": "1-(1)", "score": 0, "reason": "값 틀림"}]})
    r = merge_grades.merge(w, CLS)
    assert any("두 번" in x for x in r["rejected"])
    assert "1-(1)" not in read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]   # 어느 쪽도 넣지 않는다


def test_rescore_uses_newer_file_not_file_name(tmp_path):
    import os
    import time
    w = _work(tmp_path)
    g = w / "dawoni" / "grades" / CLS
    write_json(g / "z_first.json", {"items": [{"student": 1, "cell": "1-(1)", "score": 0, "reason": "값 틀림"},
                                             {"student": 1, "cell": "1-(2)", "score": 4}]})
    merge_grades.merge(w, CLS)
    merge_grades.teacher_set(w, CLS, 1, "1-(1)", "3", "", "")
    merge_grades.mark_rescore(w, CLS, 1, "1-(1)")
    r = merge_grades.merge(w, CLS)                     # 새 채점 전에 합쳐도 옛 점수가 rescore 칸을 덮지 않는다
    c = read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(1)"]
    assert c.get("rescore") is True and c["score"] == 3 and r["stale"] == 1
    time.sleep(0.05)
    write_json(g / "a_rescore.json", {"items": [{"student": 1, "cell": "1-(1)", "score": 3}]})   # 이름은 앞이지만 더 새 파일
    st = (g / "a_rescore.json").stat()
    os.utime(g / "a_rescore.json", (st.st_atime, st.st_mtime + 5))
    r = merge_grades.merge(w, CLS)
    c = read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(1)"]
    assert c["score"] == 3 and "rescore" not in c and c["by"] == "AI" and not r["rejected"]


def test_teacher_score_clears_ask(tmp_path):
    w = _work(tmp_path)
    write_json(w / "dawoni" / "grades" / CLS / "x.json", {"items": [{"student": 1, "cell": "1-(2)", "score": 3, "reason": "값 틀림", "ask": "B에 따라 갈림"}]})
    merge_grades.merge(w, CLS)
    merge_grades.teacher_set(w, CLS, 1, "1-(2)", "4", "")
    s = read_json(w / "dawoni" / "students" / CLS / "01.json")
    assert "ask" not in s["transcript"]["1-2#1"]
    write_json(w / "dawoni" / "grades" / CLS / "y.json", {"items": [{"student": "1", "cell": "1-(1)", "score": 3}]})   # 번호를 글로 써도
    assert not merge_grades.merge(w, CLS)["rejected"]


def test_format_only_review_reason_is_checked(tmp_path):
    w = _work(tmp_path)
    write_json(w / "dawoni" / "grades" / CLS / "x.json", {"items": [
        {"student": 1, "cell": "1-(1)", "score": 0, "reason": "기호 틀림", "review": True, "review_reason": "형식만 틀림: 보기 번호 — 내용은 맞음, 봐주면 3점"},
        {"student": 1, "cell": "1-(2)", "score": 0, "reason": "기호 틀림", "review": True, "review_reason": "형식만 틀림: 보기 번호 — 내용은 맞음"},
        {"student": 3, "cell": "1-(1)", "score": 0, "reason": "무응답"},
        {"student": 3, "cell": "1-(2)", "score": 2, "reason": "x", "review": True, "review_reason": "형식만 틀림: 단위 — 내용은 맞음, 봐주면 9점"}]})
    merge_grades.merge(w, CLS)
    _, warnings, _ = check_mod.check(w)
    bad = [x for x in warnings if "형식만 틀림" in x]
    assert len(bad) == 2 and any("'1-(2)'" in x and "봐주면 n점" in x for x in bad) and any("9" in x for x in bad)


def test_teacher_keep_score_keeps_reason_and_check_only_class(tmp_path):
    """6단계 검수: '그대로 두라'(점수만, 이유 없이)면 지금 이유가 남고 검토 표시가 풀린다 · check(only=)는 그 반만 본다."""
    w = _work(tmp_path)
    write_json(w / "dawoni" / "grades" / CLS / "x.json", {"items": [
        {"student": 1, "cell": "1-(1)", "score": 0, "reason": "값 틀림", "review": True, "review_reason": "엄격함을 가르는 답"},
        {"student": 1, "cell": "1-(2)", "score": 4}, {"student": 3, "cell": "1-(1)", "score": 0}, {"student": 3, "cell": "1-(2)", "score": 4}]})
    merge_grades.merge(w, CLS)
    merge_grades.teacher_set(w, CLS, 1, "1-(1)", "0", "")
    c = read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(1)"]
    assert c["reason"] == "값 틀림" and c["review"] is False and c["by"] == "강사"
    # 다른 반이 아직 판독만 끝났어도 이 반만 보면 막히지 않는다
    write_json(w / "dawoni" / "classes.json", {"classes": [{"id": CLS}, {"id": "나반"}]})
    write_json(w / "dawoni" / "students" / "나반" / "01.json", {"class": "나반", "no": 1, "name": "x", "status": "read", "cells": {}})
    assert any("채점 전" in e for e in check_mod.check(w)[0])
    assert not any("채점 전" in e for e in check_mod.check(w, only=[CLS])[0])


def test_accept_rest_confirms_review_cells(tmp_path):
    w = _work(tmp_path)
    write_json(w / "dawoni" / "grades" / CLS / "x.json", {"items": [
        {"student": 1, "cell": "1-(1)", "score": 1, "reason": "값 틀림", "review": True, "review_reason": "후하게 줌: 핵심만 있음"},
        {"student": 1, "cell": "1-(2)", "score": 4}]})
    merge_grades.merge(w, CLS)
    assert merge_grades.accept_rest(w, CLS) == 1
    c = read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]
    assert c["1-(1)"]["by"] == "강사" and c["1-(1)"]["score"] == 1 and not c["1-(1)"]["review"] and c["1-(1)"]["reason"] == "값 틀림"
    assert merge_grades.accept_rest(w, CLS) == 0


def test_rescore_cell_skips_blank_and_preview_counts(tmp_path, capsys):
    import os
    import dawoni
    w = _work(tmp_path)
    g = w / "dawoni" / "grades" / CLS
    write_json(g / "b01.json", {"items": [{"student": 1, "cell": "1-(1)", "score": 0, "reason": "값 틀림"},
                                          {"student": 1, "cell": "1-(2)", "score": 2, "reason": "값 틀림"},
                                          {"student": 3, "cell": "1-(1)", "score": 0, "reason": "값 틀림"},
                                          {"student": 3, "cell": "1-(2)", "score": 1, "reason": "값 틀림"}]})
    merge_grades.merge(w, CLS)
    with pytest.raises(SystemExit):
        dawoni.main(["fix", str(w), "--rescore-cell", "1-(1);1-(2)"])
    out = capsys.readouterr().out
    assert "칸 4개(학생 2명)" in out and "빈 칸(2개)" in out          # 2번 학생(빈 칸)은 다시 채점하지 않는다
    assert not read_json(w / "dawoni" / "students" / CLS / "02.json")["cells"]["1-(1)"].get("rescore")
    write_json(g / "r1.json", {"items": [{"student": 1, "cell": "1-(2)", "score": 4}, {"student": 3, "cell": "1-(2)", "score": 1},
                                         {"student": 3, "cell": "1-(1)", "score": 3}]})
    st = (g / "r1.json").stat()
    os.utime(g / "r1.json", (st.st_atime, st.st_mtime + 5))
    with pytest.raises(SystemExit):
        dawoni.main(["fix", str(w), "--preview"])
    out = capsys.readouterr().out
    assert "바뀔 점수 2칸" in out and "1-(2): 2점 → 4점 1명 (학생1)" in out and "1-(1): 0점 → 3점 1명 (학생3)" in out
    assert read_json(w / "dawoni" / "students" / CLS / "01.json")["cells"]["1-(2)"]["score"] == 2   # 합치지 않는다

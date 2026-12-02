"""4단계: 양식 우선(blank_form·template --form) · 판독용 그림 · 이름/판독문 상태 · 확인할 것 PDF. 가짜 답안지만."""
import json
from pathlib import Path

import cv2
import numpy as np
import pymupdf

import answer_views
import ask_sheet
import blank_form
import check as check_mod
import fakesheet as fs
import form_labels
import init_students
import layout
import make_asks
import merge_transcripts
import names_sheet
import pages
import students
import template
from scan_lib import imwrite
from state_lib import read_json, write_json
from test_scripts import make_pdf

CLS = "가반"


def _scan(tmp, n=4, scribble_ids=(1,)):
    """학생 n명(표지 + 답안 쪽)짜리 가짜 스캔 → 쪽 그림 폴더 하나 (pages·layout·students까지)."""
    items = []
    for i in range(n):
        items.append((fs.cover(), 90))
        items.append((fs.sheet(scribble=(i in scribble_ids), seed=i), 90))
    pdf = tmp / "가.pdf"
    make_pdf(pdf, items)
    pd = tmp / "dawoni" / "pages" / "가"
    pages.main([str(pdf), "-o", str(pd), "--dpi", "100"])
    layout.main([str(pd)])
    students.main([str(pd / "layout_pages.json")])
    return pd


def test_form_first_resolves_every_answer_page(tmp_path):
    pd = _scan(tmp_path, n=5, scribble_ids=(1, 3))
    form = tmp_path / "form"
    blank_form.main([str(pd / "layout_pages.json"), "-o", str(form)])
    assert (form / "p002.png").exists()
    layout.main([str(form)])
    lay = tmp_path / "dawoni" / "layout.json"
    template.main([str(form / "layout_pages.json"), "--blank", "-o", str(lay)])
    assert read_json(lay)["from_blank"] is True
    template.main(["--form", str(lay), str(pd / "layout_pages.json"), "-o", str(lay)])
    lp = read_json(pd / "layout_pages.json")
    ans = [p for p in lp["pages"] if p["kind"] == "answer"]
    assert len(ans) == 5
    assert all(p["resolved"]["source"] == "form" for p in ans)
    assert all([len(b["answers"]) for b in p["resolved"]["bands"]] == [1, 1, 1, 1, 4, 1] for p in ans)


def test_form_rejects_other_shaped_table(tmp_path):
    pd = _scan(tmp_path, n=3, scribble_ids=())
    form = tmp_path / "form"
    blank_form.main([str(pd / "layout_pages.json"), "-o", str(form)])
    layout.main([str(form)])
    lay = tmp_path / "layout.json"
    template.main([str(form / "layout_pages.json"), "--blank", "-o", str(lay)])
    # 표 틀의 가로세로 비가 크게 다른 쪽(다른 양식)은 칸을 지어내지 않는다
    lp = read_json(pd / "layout_pages.json")
    p = next(x for x in lp["pages"] if x["kind"] == "answer")
    p["table"]["x"] = [p["table"]["x"][0]] + p["table"]["x"][1:-1] + [p["table"]["x"][-1] + 400]
    write_json(pd / "layout_pages.json", lp)
    template.main(["--form", str(lay), str(pd / "layout_pages.json"), "-o", str(tmp_path / "out.json")])
    lp = read_json(pd / "layout_pages.json")
    bad = [x for x in lp["pages"] if x["kind"] == "answer" and x["resolved"]["kind"] == "other"]
    assert len(bad) == 1


def test_blank_form_removes_handwriting(tmp_path):
    pd = _scan(tmp_path, n=5, scribble_ids=(0, 2, 4))
    cover, answer, dpi, info = blank_form.build([str(pd / "layout_pages.json")])
    assert info["answer_pages"] == 5
    # 학생마다 다른 낙서는 사라지고 인쇄된 선만 남는다: 낙서가 가장 많은 쪽보다 어두운 화소가 적다
    from scan_lib import imread
    dark = [(cv2.cvtColor(imread(pd / f"p{n:03d}.png"), cv2.COLOR_BGR2GRAY) < 100).mean() for n in (2, 4, 6, 8, 10)]
    assert (answer < 100).mean() < max(dark) - 0.0005


def test_form_labels_on_printed_heads(tmp_path):
    img = fs.sheet()
    cv2.putText(img, "(1)", (200, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2)   # 첫 칸 머리 글
    d = tmp_path / "form"
    d.mkdir()
    imwrite(d / "p001.png", img)
    write_json(d / "pages.json", {"source": "빈", "pages": [{"page": 1, "file": "p001.png", "dpi": 150, "size": [fs.W, fs.H],
               "pdf_size": [1, 1], "pdf_rotation": 0, "rot_cw": 0, "skew": 0, "flipped": False, "orient": "ok"}]})
    layout.main([str(d)])
    lp = read_json(d / "layout_pages.json")
    lp["pages"][0]["resolved"] = dict(lp["pages"][0])
    write_json(d / "layout_pages.json", lp)
    form_labels.main([str(d)])
    lab = read_json(d / "labels.json")
    assert "1-1#1" in lab["box"] and (d / "labels.png").exists()


def _pipeline(tmp):
    pd = _scan(tmp, n=4, scribble_ids=(1,))
    form = tmp / "form"
    blank_form.main([str(pd / "layout_pages.json"), "-o", str(form)])
    layout.main([str(form)])
    lay = tmp / "dawoni" / "layout.json"
    template.main([str(form / "layout_pages.json"), "--blank", "-o", str(lay)])
    template.main(["--form", str(lay), str(pd / "layout_pages.json"), "-o", str(lay)])
    return pd


def test_names_sheet_and_answer_views(tmp_path):
    pd = _pipeline(tmp_path)
    crops, skipped = names_sheet.name_crops(pd)
    assert [c[0] for c in crops] == [1, 2, 3, 4] and not skipped
    sheets, meta = names_sheet.make_sheets(crops, cols=2, per_sheet=3)
    assert len(sheets) == 2 and len(meta) == 4
    img, info = answer_views.build(pd, 2, "cells", 600)
    assert img.shape[1] == 600
    # 가짜 답안지는 글씨가 없어 전부 빈 칸 — 낙서가 있는 쪽(학생 2)은 빈 칸이 아닌 칸이 있다
    assert len(info["blank"]) + len(info["cells"]) == 9
    img0, info0 = answer_views.build(pd, 1, "cells", 600)
    assert img0 is None and len(info0["blank"]) == 9
    pg, _ = answer_views.build(pd, 1, "page", 500)
    assert pg.shape[1] == 500


def _roster(tmp):
    r = tmp / "명단.csv"
    r.write_text("번호,이름\n1,가나다\n2,라마바\n3,사아자\n4,차카타\n5,파하\n", encoding="utf-8-sig")
    return r


def test_init_students_name_rules(tmp_path):
    pd = _pipeline(tmp_path)
    names = {"items": [
        {"student": 1, "read": "가나다", "match": "가나다"},
        {"student": 2, "read": "라마", "match": "라마바"},
        {"student": 3, "read": "사아", "match": "라마바"},          # 같은 명단 이름을 두 학생이 가리킴 → 둘 다 미확정
        {"student": 4, "read": "홍길동", "match": None, "candidates": ["차카타"]},
    ]}
    rep = init_students.init(tmp_path, CLS, names, init_students.read_roster(_roster(tmp_path)), "dawoni/pages/가", "입력/가.pdf")
    assert rep["confirmed"] == 1 and rep["unconfirmed"] == 3 and rep["duplicate_matches"] == ["라마바"]
    assert sorted(m["name"] for m in rep["unmatched_roster"]) == ["라마바", "사아자", "차카타", "파하"]
    sd = tmp_path / "dawoni" / "students" / CLS
    assert (sd / "01.json").exists() and (sd / "902.json").exists()
    s = read_json(sd / "904.json")
    assert s["name_confirmed"] is False and s["name_candidates"] == ["차카타"] and s["no"] == 904
    # 다시 돌려도 덮어쓰지 않는다
    rep2 = init_students.init(tmp_path, CLS, names, init_students.read_roster(_roster(tmp_path)), "dawoni/pages/가", "입력/가.pdf")
    assert rep2["made"] == 0 and rep2["kept"] == 4


def test_merge_check_and_asks_pdf(tmp_path):
    pd = _pipeline(tmp_path)
    names = {"items": [{"student": i, "read": n, "match": n} for i, n in enumerate(["가나다", "라마바", "사아자", "홍길동"], 1)]}
    names["items"][3]["match"] = None
    init_students.init(tmp_path, CLS, names, init_students.read_roster(_roster(tmp_path)), "dawoni/pages/가", "입력/가.pdf")
    ids = ["1-1#1", "1-2#1", "2-1#1", "2-2#1", "3-1#1", "3-1#2", "3-1#3", "3-1#4", "3-2#1"]
    td = tmp_path / "dawoni" / "transcripts" / CLS
    for i in (1, 2, 3, 4):
        cells = {c: {"text": "", "uncertain": [], "by": "AI"} for c in ids}
        if i == 2:
            cells["2-1#1"]["text"] = "첫 줄 [판독불가] 둘째"
            cells["2-1#1"]["uncertain"] = ["둘째"]
        write_json(td / f"{i:03d}.json", {"cells": cells})
    rep = merge_transcripts.merge(tmp_path, CLS)
    assert rep["merged"] == 4 and rep["unreadable_cells"] == 1 and not rep["missing_file"] and not rep["unknown_cells"]
    assert check_mod.check_transcripts(tmp_path)[0] == []
    new, open_, ask = make_asks.build(tmp_path)
    assert new == 1 and ask["items"][0]["kind"] == "name"   # 판독 직후에는 이름만 묻는다([판독불가]는 채점 뒤에)
    # 채점(5단계)이 "읽기에 따라 점수가 갈린다"고 표시한 칸만 물음이 된다
    sf2 = next((tmp_path / "dawoni" / "students" / CLS).glob("02.json"))
    s2 = read_json(sf2)
    s2["transcript"]["2-1#1"]["ask"] = "읽기에 따라 0점/2점"
    write_json(sf2, s2)
    new, open_, ask = make_asks.build(tmp_path)
    assert new == 1 and open_ == 2                      # 이름 하나 + 점수가 갈리는 칸 하나
    assert {it["kind"] for it in ask["items"]} == {"name", "cell"}
    assert make_asks.build(tmp_path)[0] == 0            # 같은 것을 다시 묻지 않는다
    ap = tmp_path / "dawoni" / "ask.json"
    a = read_json(ap)
    a["items"][0]["answer"] = "홍길동"
    write_json(ap, a)
    out = tmp_path / "확인할_것.pdf"
    n, _ = ask_sheet.build(ap, out, font="builtin")
    assert n == 1 and len(pymupdf.open(str(out))) == 1
    n2, _ = ask_sheet.build(ap, out, font="builtin", include_answered=True)
    assert n2 == 2
    # 강사가 고친 칸은 다시 합쳐도 덮어쓰지 않는다
    sf = next((tmp_path / "dawoni" / "students" / CLS).glob("02.json"))
    s = read_json(sf)
    s["transcript"]["2-1#1"] = {"text": "고침", "uncertain": [], "by": "강사"}
    write_json(sf, s)
    merge_transcripts.merge(tmp_path, CLS)
    assert read_json(sf)["transcript"]["2-1#1"]["text"] == "고침"


def test_short_sign_is_not_blank():
    """부호 하나(−)만 쓴 칸을 빈 칸으로 보면 안 된다(실측: 문턱이 높을 때 단답 칸이 빈 칸으로 빠졌다)."""
    img = np.full((120, 900, 3), 255, np.uint8)
    box = [0, 0, 900, 120]
    cv2.line(img, (300, 60), (322, 60), (50, 50, 50), 3)      # 200dpi에서 짧은 − 하나
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    assert answer_views.cell_ink_ratio(g, box, 200) >= answer_views.BLANK_INK
    # 잔점만 있는 칸은 빈 칸
    img2 = np.full((120, 900, 3), 255, np.uint8)
    cv2.circle(img2, (300, 60), 1, (50, 50, 50), -1)
    assert answer_views.cell_ink_ratio(cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY), box, 200) < answer_views.BLANK_INK


def test_cover_template_follows_scan_scale():
    """빈 답안지 PDF와 학생 스캔의 축척이 다를 때(스캐너 배율) 표지의 빠진 칸을 옮기기만 하지 않고 늘여 채운다."""
    tpl = {"score_rows": [{"item": i + 1, "box": [800, 500 + 40 * i, 900, 535 + 40 * i]} for i in range(3)],
           "name_row": {"name_box": [100, 300, 400, 340], "class_box": [100, 250, 400, 290], "school_box": [100, 200, 400, 240]},
           "total_slot": [850, 100, 950, 150]}
    k, ox, oy = 1.25, 30, 20
    S = lambda b: [round(ox + v * k) if i % 2 == 0 else round(oy + v * k) for i, v in enumerate(b)]
    page = {"name_row": {kk: S(v) for kk, v in tpl["name_row"].items()},
            "score_rows": [{"item": 1, "box": S(tpl["score_rows"][0]["box"])}, {"item": 2, "box": S(tpl["score_rows"][1]["box"])}],
            "total_slot": S(tpl["total_slot"])}
    res, filled = template.apply_cover(tpl, page)
    assert filled == ["score:3"]
    assert max(abs(x - y) for x, y in zip(res["score_rows"][2]["box"], S(tpl["score_rows"][2]["box"]))) <= 2
    # 같은 축척이면 예전처럼 옮기기만
    page1 = {"name_row": {kk: [v[0] + 5, v[1] + 7, v[2] + 5, v[3] + 7] for kk, v in tpl["name_row"].items()},
             "score_rows": [], "total_slot": tpl["total_slot"]}
    res, _ = template.apply_cover(tpl, page1)
    assert res["score_rows"][2]["box"] == [805, 587, 905, 622]


def test_ask_question_points_at_unreadable_spot():
    """긴 서술 속 [판독불가]는 그 자리만 묻는다 — 강사가 칸 전체를 다시 옮겨 쓰지 않게."""
    assert make_asks.cell_question("[판독불가]") == "무엇이라 썼나요? (읽은 그대로)"
    assert make_asks.cell_question("물이 [판독불가] 퍼진다") == "[판독불가] 자리에 무엇이라 썼나요?"
    assert "2곳" in make_asks.cell_question("[판독불가] 물이 [판독불가] 퍼진다")


def test_enhance_darkens_faint_strokes_keeps_paper_white():
    """판독용 대비 보정: 옅은 연필 획은 진해지고, 빈 바탕·잔잡티는 흰색 그대로."""
    from scan_lib import enhance
    img = np.full((200, 400, 3), 250, np.uint8)           # 살짝 회색 종이
    img[:, :200] = 235                                      # 그림자 진 반쪽
    cv2.line(img, (20, 100), (195, 100), (210, 210, 210), 2)  # 옅은 획(바탕보다 25 어두움 — 실측 옅은 연필은 바탕을 고른 뒤 190~247)
    cv2.line(img, (205, 100), (380, 100), (225, 225, 225), 2)
    cv2.rectangle(img, (5, 5), (395, 195), (90, 90, 90), 2)   # 인쇄된 진한 줄
    img[150, 300] = 246                                     # 잔잡티
    out = cv2.cvtColor(enhance(img), cv2.COLOR_BGR2GRAY)
    assert out[100, 100] < 200 and out[100, 300] < 200      # 옅은 획이 진해짐(그림자 쪽도)
    assert out[50, 100] >= 250 and out[50, 300] >= 250       # 바탕은 흰색(그림자 지움)
    assert out[150, 300] >= 245                              # 잔잡티가 글씨처럼 되지 않음


def test_asks_close_when_no_longer_needed(tmp_path, monkeypatch):
    """강사가 점수를 정하거나 이름이 확정돼 물음이 없어지면, 열린 물음은 자동으로 닫힌다(강사가 답한 것은 그대로)."""
    from state_lib import dawoni_dir
    (dawoni_dir(tmp_path)).mkdir(parents=True, exist_ok=True)
    items = [{"no": 1, "kind": "cell", "class": "A", "key": "k1", "answer": None, "answered_by": None},
             {"no": 2, "kind": "cell", "class": "A", "key": "k2", "answer": "3점", "answered_by": "강사"},
             {"no": 3, "kind": "name", "class": "A", "key": "k3", "answer": None, "answered_by": None}]
    write_json(dawoni_dir(tmp_path) / "ask.json", {"version": 1, "items": items})
    monkeypatch.setattr(make_asks, "collect", lambda w, c=None: [])
    new, open_, ask = make_asks.build(tmp_path)
    assert new == 0 and open_ == 0
    assert [(i["answer"], i["answered_by"]) for i in ask["items"]] == [("(이미 정해짐)", "자동"), ("3점", "강사"), ("(이미 정해짐)", "자동")]

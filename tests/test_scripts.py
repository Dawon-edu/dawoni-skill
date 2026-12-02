import json
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

import crop as crop_mod
import fakesheet as fs
import layout
import pages
import students
import template
from scan_lib import deskew, img_to_pdf, imread, imwrite, rotate90


def gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def test_answer_page_cells():
    res = layout.analyze(gray(fs.sheet()))
    assert res["kind"] == "answer"
    ids = [(b["id"], len(b["answers"])) for b in res["bands"]]
    assert ids == [("1-1", 1), ("1-2", 1), ("2-1", 1), ("2-2", 1), ("3-1", 4), ("3-2", 1)]
    b = res["bands"][0]
    assert abs(b["score_box"][0] - fs.X[3]) <= 4 and abs(b["score_box"][1] - fs.HEAD) <= 4
    # 소문항 표시 칸이 있는 3번은 답안 칸이 그 오른쪽에서 시작
    assert abs(res["bands"][4]["answers"][0]["box"][0] - fs.SUB_X) <= 4
    assert abs(res["bands"][0]["answers"][0]["box"][0] - fs.X[1]) <= 4


def test_scribbles_do_not_break_cells():
    res = layout.analyze(gray(fs.sheet(scribble=True, seed=3)))
    assert res["kind"] == "answer"
    assert [len(b["answers"]) for b in res["bands"]] == [1, 1, 1, 1, 4, 1]
    # 문항 표시·점수 칸의 좌표는 낙서에 영향받지 않는다 (답안 칸 왼쪽은 template.py가 바로잡는다 — 아래 시험)
    assert abs(res["bands"][2]["score_box"][0] - fs.X[3]) <= 4


def test_cover_cells():
    res = layout.analyze(gray(fs.cover()))
    assert res["kind"] == "cover"
    assert len(res["score_rows"]) == 3
    assert set(res["name_row"]) == {"name_box", "class_box", "school_box"}
    assert res["name_row"]["name_box"][0] < res["name_row"]["class_box"][0] < res["name_row"]["school_box"][0]
    assert "total_slot" in res


def test_other_page_is_failure_not_invention():
    blank = np.full((fs.H, fs.W), 255, np.uint8)
    assert layout.analyze(blank)["kind"] == "other"


def make_pdf(path, items):
    """items: [(그림, 붙이는 회전)] → 쪽마다 PDF 캔버스. 회전이 90/270이면 캔버스가 가로로 눕는다."""
    doc = pymupdf.open()
    for img, rot in items:
        im = rotate90(img, rot)
        h, w = im.shape[:2]
        page = doc.new_page(width=w * 72 / 150, height=h * 72 / 150)
        ok, buf = cv2.imencode(".png", im)
        page.insert_image(page.rect, stream=buf.tobytes())
    doc.save(str(path))
    doc.close()


@pytest.mark.parametrize("rot", [90, 270, 180, 0])
def test_orientation_and_skew(tmp_path, rot):
    # 종이를 rot만큼 돌려 스캔한 것 → 바로 세워지고 기울기(1.2°)도 잡힌다
    tilted = deskew(fs.sheet(scribble=True), 1.2)
    cvr = deskew(fs.cover(), -0.8)
    pdf = tmp_path / "scan.pdf"
    make_pdf(pdf, [(cvr, rot), (tilted, rot)])
    doc = pymupdf.open(str(pdf))
    kinds = []
    for i in range(2):
        img, info = pages.process_page(doc[i], 100)
        assert info["orient"] == "ok", info
        res = layout.analyze(gray(img))
        kinds.append(res["kind"])
        assert abs(info["skew"]) <= 3
    assert kinds == ["cover", "answer"]


def test_img_to_pdf_roundtrip(tmp_path):
    # 답안지 한 곳에 빨간 점을 찍고, PDF에서의 위치와 img_to_pdf 결과가 맞는지
    for rot in (90, 270, 180):
        sheet = fs.sheet()
        cv2.circle(sheet, (700, 800), 14, (0, 0, 255), -1)
        pdf = tmp_path / f"r{rot}.pdf"
        make_pdf(pdf, [(deskew(sheet, 1.0), rot)])
        page = pymupdf.open(str(pdf))[0]
        raw = pages.render_page(page, 100)
        img, info = pages.process_page(page, 100)

        def red_center(a):
            m = (a[:, :, 2] > 200) & (a[:, :, 0] < 80) & (a[:, :, 1] < 80)
            ys, xs = np.nonzero(m)
            return xs.mean(), ys.mean()

        rx, ry = red_center(raw)
        ux, uy = red_center(img)
        meta = {"dpi": 100, "rot_cw": info["rot_cw"], "skew": info["skew"], "size": [img.shape[1], img.shape[0]],
                "pdf_size": [page.rect.width, page.rect.height]}
        px, py = img_to_pdf(meta, ux, uy)
        assert abs(px - rx * 72 / 100) < 2.5 and abs(py - ry * 72 / 100) < 2.5, (rot, px, py, rx * .72, ry * .72)


@pytest.mark.parametrize("pdf_rot", [90, 180, 270])
def test_img_to_pdf_with_pdf_rotate(tmp_path, pdf_rot):
    # 스캔 PDF 쪽에 /Rotate 값이 있어도 img_to_pdf는 pymupdf로 그릴 좌표(회전 전)를 준다
    sheet = fs.sheet()
    cv2.circle(sheet, (700, 800), 14, (0, 0, 255), -1)
    pdf = tmp_path / "rot.pdf"
    make_pdf(pdf, [(sheet, 90)])
    doc = pymupdf.open(str(pdf))
    doc[0].set_rotation(pdf_rot)
    doc.save(str(tmp_path / "rot2.pdf"))
    page = pymupdf.open(str(tmp_path / "rot2.pdf"))[0]
    img, info = pages.process_page(page, 100)
    m = (img[:, :, 2] > 200) & (img[:, :, 0] < 80) & (img[:, :, 1] < 80)
    ys, xs = np.nonzero(m)
    meta = {"dpi": 100, "rot_cw": info["rot_cw"], "skew": info["skew"], "size": [img.shape[1], img.shape[0]],
            "pdf_size": [page.rect.width, page.rect.height], "pdf_rotation": page.rotation}
    px, py = img_to_pdf(meta, xs.mean(), ys.mean())
    # 그 좌표에 pymupdf로 점을 찍고 다시 그려 보면 같은 자리에 나와야 한다
    page.draw_circle((px, py), 3, color=(0, 0, 1), fill=(0, 0, 1))
    raw = pages.render_page(page, 100)
    blue = (raw[:, :, 0] > 200) & (raw[:, :, 2] < 80) & (raw[:, :, 1] < 80)
    red = (raw[:, :, 2] > 200) & (raw[:, :, 0] < 80) & (raw[:, :, 1] < 80)
    by, bx = np.nonzero(blue)
    ry, rx = np.nonzero(red)
    assert abs(bx.mean() - rx.mean()) < 3 and abs(by.mean() - ry.mean()) < 3


def test_cover_template_item_count_not_fixed(tmp_path):
    # 문항이 4개인 표지 — 양식의 점수 칸 수는 학생 표지에서 정한다 (3으로 박지 않는다)
    def cover4():
        img = fs.cover()
        cv2.rectangle(img, (90, 940), (1160, 1310), (255, 255, 255), -1)   # 주의 사항 칸을 아래로 옮긴다
        cv2.rectangle(img, (100, 1050), (1150, 1400), (40, 40, 40), 3)
        y = 700 + 3 * 70
        cv2.rectangle(img, (850, y), (950, y + 70), (40, 40, 40), 3)
        cv2.rectangle(img, (950, y), (1150, y + 70), (40, 40, 40), 3)
        return img
    lp = _lp("c.pdf", [fs.sheet(), fs.sheet(), cover4(), cover4(), cover4()])
    assert len(lp["pages"][2]["score_rows"]) == 4
    del lp["pages"][4]["score_rows"][3]            # 한 표지는 마지막 칸을 못 찾은 것으로
    p = tmp_path / "layout_pages.json"
    p.write_text(json.dumps(lp), encoding="utf-8")
    out = tmp_path / "layout.json"
    template.main([str(p), "-o", str(out)])
    lay = json.loads(out.read_text(encoding="utf-8"))
    assert len(lay["cover"]["score_rows"]) == 4
    r = json.loads(p.read_text(encoding="utf-8"))["pages"][4]["resolved"]
    assert len(r["score_rows"]) == 4 and r["source"] == "template" and "score:4" in r["filled"]


def test_students_split():
    pg = [{"page": i + 1, "kind": k} for i, k in enumerate(["cover", "answer", "cover", "answer", "answer", "cover"])]
    st = students.split(pg)
    assert [s["pages"] for s in st] == [[1, 2], [3, 4, 5], [6]]
    assert not st[0]["issues"] and st[1]["issues"] and st[2]["issues"]
    st = students.split([{"page": 1, "kind": "answer"}, {"page": 2, "kind": "cover"}])
    assert "표지 쪽 없음" in st[0]["issues"][0]


def _lp(source, imgs):
    out = {"source": source, "pages": []}
    for i, im in enumerate(imgs):
        r = layout.analyze(gray(im))
        r["page"] = i + 1
        out["pages"].append(r)
    return out


def test_template_fills_what_failed(tmp_path):
    good = [fs.sheet(), fs.sheet(), fs.sheet(), fs.sheet(scribble=True, seed=1)]
    # 한 쪽은 문항 경계 줄 하나가 지워진 것 (구조가 다름)
    broken = fs.sheet()
    cv2.line(broken, (fs.X[0], 840), (fs.X[-1], 840), (255, 255, 255), 9)
    lp = _lp("a.pdf", good + [broken] + [fs.cover(), fs.cover()])
    p = tmp_path / "layout_pages.json"
    p.write_text(json.dumps(lp), encoding="utf-8")
    out = tmp_path / "layout.json"
    template.main([str(p), "-o", str(out)])
    lay = json.loads(out.read_text(encoding="utf-8"))
    assert lay["answer"]["signature"][-1] == ["3-2", 1]
    d = json.loads(p.read_text(encoding="utf-8"))
    r = d["pages"][4]["resolved"]   # 줄이 지워진 쪽
    assert r["source"] == "template" and len(r["bands"]) == 6
    assert d["pages"][0]["resolved"]["source"] == "found"
    # 낙서한 세로줄에 속아 답안 칸 왼쪽이 어긋난 쪽도 양식으로 바뀐다
    s = d["pages"][3]["resolved"]
    assert s["source"] == "template" and abs(s["bands"][2]["answers"][0]["box"][0] - fs.X[1]) <= 4
    assert lay["check"]["a.pdf"]["template"] == 2


def test_crop(tmp_path):
    img = fs.sheet()
    res = layout.analyze(gray(img))
    page = {**res, "page": 1}
    c = crop_mod.crop_cell(img, page, "3-1#2", pad=0.0, scale=2.0)
    assert c.shape[1] > 1000
    both = crop_mod.crop_cell(img, page, "3-1")
    assert both.shape[0] > c.shape[0] / 2 * 3
    with pytest.raises(KeyError):
        crop_mod.cell_box(page, "9-9")


REAL = Path(__file__).resolve().parent.parent / "real_data" / "학생답안지"
REAL_PDFS = sorted(REAL.glob("*.pdf")) if REAL.exists() else []


@pytest.mark.skipif(not REAL_PDFS, reason="real_data 없음")
def test_real_scan_first_pages(tmp_path):
    out = tmp_path / "p"
    pages.main([str(REAL_PDFS[0]), "-o", str(out), "--pages", "1-4", "--small", "0"])
    layout.main([str(out)])
    lp = json.loads((out / "layout_pages.json").read_text(encoding="utf-8"))
    assert [p["kind"] for p in lp["pages"]] == ["cover", "answer", "cover", "answer"]
    assert sum(len(b["answers"]) for b in lp["pages"][1]["bands"]) == 11

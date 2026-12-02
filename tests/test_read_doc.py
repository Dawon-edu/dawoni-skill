"""read_doc.py 시험 — 가짜 HWPX·DOCX·PDF를 코드로 만들어서(실제 시험지 없이)."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import read_doc

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001"
                    "e221bc330000000049454e44ae426082")

NS = ('xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
      'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core"')

HEADER = f"""<hh:head {NS}><hh:refList>
<hh:numberings><hh:numbering id="1" start="1">
<hh:paraHead start="1" level="1" numFormat="DIGIT">^1.</hh:paraHead>
<hh:paraHead start="1" level="2" numFormat="HANGUL_SYLLABLE">^2.</hh:paraHead></hh:numbering></hh:numberings>
<hh:paraProperties>
<hh:paraPr id="0"><hh:heading type="NONE" idRef="0" level="0"/></hh:paraPr>
<hh:paraPr id="1"><hh:heading type="NUMBER" idRef="1" level="0"/></hh:paraPr>
<hh:paraPr id="2"><hh:heading type="NUMBER" idRef="1" level="1"/></hh:paraPr>
</hh:paraProperties></hh:refList></hh:head>"""


def para(text, pr="0", extra=""):
    return f'<hp:p id="0" paraPrIDRef="{pr}"><hp:run><hp:t>{text}</hp:t>{extra}</hp:run></hp:p>'


SECTION = f"""<hs:sec {NS}>
{para("가짜 문제지 머리")}
<hp:p id="0" paraPrIDRef="1"><hp:run><hp:t>첫째 문제를 푸시오.</hp:t>
<hp:ctrl><hp:endNote><hp:subList>
{para("정답은 ①이다.")}
{para("[부분점수 없음]")}
</hp:subList></hp:endNote></hp:ctrl></hp:run></hp:p>
<hp:p id="0" paraPrIDRef="2"><hp:run><hp:t>가짜 소문항</hp:t><hp:equation><hp:script>x over 2</hp:script></hp:equation></hp:run></hp:p>
<hp:p id="0" paraPrIDRef="1"><hp:run><hp:t>둘째 문제</hp:t><hp:pic><hc:img binaryItemIDRef="image1"/>
<hp:caption><hp:subList>{para("[그림 1]")}</hp:subList></hp:caption></hp:pic></hp:run></hp:p>
<hp:p id="0" paraPrIDRef="0"><hp:run><hp:tbl><hp:tr><hp:tc><hp:subList>{para("칸A")}</hp:subList></hp:tc>
<hp:tc><hp:subList>{para("칸B")}</hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>
<hp:p id="0" paraPrIDRef="0"><hp:run><hp:pic><hc:img binaryItemIDRef="없는그림"/></hp:pic></hp:run></hp:p>
</hs:sec>"""


def make_hwpx(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/hwp+zip")
        z.writestr("Contents/header.xml", HEADER)
        z.writestr("Contents/section0.xml", SECTION)
        z.writestr("BinData/image1.PNG", PNG)
    return path


def run(doc, out):
    rc = read_doc.main([str(doc), "-o", str(out)])
    assert rc == 0
    return (out / "text.md").read_text(encoding="utf-8"), json.loads((out / "meta.json").read_text(encoding="utf-8"))


def test_hwpx(tmp_path):
    text, meta = run(make_hwpx(tmp_path / "한글 시험 지.hwpx"), tmp_path / "o")
    assert "1. 첫째 문제를 푸시오.[미주1]" in text          # 자동 번호를 글로 풀고, 미주 표시
    assert "> [미주1] 정답은 ①이다." in text                               # 미주 내용은 문단 바로 뒤
    assert text.index("> [미주1]") < text.index("가. 가짜 소문항")        # 미주는 달린 문단이 끝난 뒤에
    assert "> [부분점수 없음]" in text
    assert "가. 가짜 소문항$x over 2$" in text                            # 둘째 수준 번호 + 수식
    assert "2. 둘째 문제[그림: images/image1.png] (캡션: [그림 1])" in text   # 문제가 그림을 캡션 이름으로 부른다
    assert "| 칸A | 칸B |" in text
    assert "[못 옮김: 그림]" in text
    assert (tmp_path / "o" / "images" / "image1.png").exists()
    assert meta["endnotes"] == 1 and meta["equations"] == 1 and meta["tables"] == 1 and meta["images"] == 1
    assert meta["not_marked"] == 1 and meta["images_unresolved"] == 1 and meta["format"] == "hwpx"


def test_hwpx_numbering_restarts_per_note(tmp_path):
    text, _ = run(make_hwpx(tmp_path / "a.hwpx"), tmp_path / "o")
    assert "[못 옮김: 자동 번호]" not in text


def make_docx(path):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" ' \
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' \
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    doc = f"""<w:document {W}><w:body>
<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>첫 문제</w:t></w:r>
 <w:r><w:endnoteReference w:id="2"/></w:r></w:p>
<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>둘째 문제 </w:t></w:r>
 <m:oMath><m:r><m:t>x+1</m:t></m:r></m:oMath><w:r><w:drawing><a:blip r:embed="rId5"/></w:drawing></w:r></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>가</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>나</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
</w:body></w:document>"""
    notes = f"""<w:endnotes {W}><w:endnote w:id="2"><w:p><w:r><w:t>해설 내용</w:t></w:r></w:p></w:endnote></w:endnotes>"""
    numbering = f"""<w:numbering {W}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>
<w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>"""
    rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' \
           '<Relationship Id="rId5" Target="media/image1.png"/></Relationships>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)
        z.writestr("word/endnotes.xml", notes)
        z.writestr("word/numbering.xml", numbering)
        z.writestr("word/_rels/document.xml.rels", rels)
        z.writestr("word/media/image1.png", PNG)
        z.writestr("docProps/app.xml", "<Properties><Pages>2</Pages></Properties>")
    return path


def test_docx(tmp_path):
    text, meta = run(make_docx(tmp_path / "x.docx"), tmp_path / "o")
    assert "1. 첫 문제[미주1]" in text and "> [미주1] 해설 내용" in text
    assert "2. 둘째 문제 $x+1$[그림: images/image1.png]" in text
    assert "| 가 | 나 |" in text
    assert meta["format"] == "docx" and meta["pages"] == 2 and meta["endnotes"] == 1 and meta["equations"] == 1


def make_pdf(path, with_text=True):
    import pymupdf
    doc = pymupdf.open()
    for i in range(2):
        pg = doc.new_page()
        if with_text:
            pg.insert_text((72, 100), f"Question {i + 1}: find the value. " * 3)
        else:
            pg.draw_rect(pymupdf.Rect(50, 50, 200, 200), fill=(0, 0, 0))
    doc.save(str(path))
    return path


def test_pdf_text_and_scanned(tmp_path):
    text, meta = run(make_pdf(tmp_path / "t.pdf"), tmp_path / "o1")
    assert "## 쪽 1" in text and "Question 2" in text
    assert meta["pages"] == 2 and meta["has_text_layer"] is True and not (tmp_path / "o1" / "images").exists()
    text, meta = run(make_pdf(tmp_path / "s.pdf", with_text=False), tmp_path / "o2")
    assert meta["has_text_layer"] is False and meta["rendered"] == 2
    assert (tmp_path / "o2" / "images" / "page-2.png").exists()


def test_probe_and_errors(tmp_path, capsys):
    assert read_doc.main([str(make_pdf(tmp_path / "t.pdf")), "--probe"]) == 0
    p = json.loads(capsys.readouterr().out)
    assert p["format"] == "pdf" and p["pages"] == 2 and p["has_text_layer"] is True
    bad = tmp_path / "x.txt"
    bad.write_text("hello")
    with pytest.raises(SystemExit):
        read_doc.main([str(bad), "-o", str(tmp_path / "o")])
    broken = tmp_path / "b.hwpx"
    broken.write_bytes(b"PK not a zip")
    with pytest.raises(SystemExit):
        read_doc.main([str(broken), "-o", str(tmp_path / "o")])


def test_cli_with_spaces_and_korean(tmp_path):
    src = make_hwpx(tmp_path / "시험지 (1).hwpx")
    out = tmp_path / "한글 폴더" / "읽기"
    r = subprocess.run([sys.executable, str(Path(read_doc.__file__)), str(src), "-o", str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert (out / "text.md").exists()


REAL_HWP = sorted((Path(__file__).resolve().parent.parent / "real_data" / "시험지").glob("*.hwp"))


@pytest.mark.skipif(not REAL_HWP, reason="real_data/시험지에 HWP가 없음")
def test_real_hwp_converts(tmp_path):
    text, meta = run(REAL_HWP[0], tmp_path / "o")
    assert meta["converted_from"] == "hwp" and meta["endnotes"] >= 1 and (tmp_path / "o" / "converted.hwpx").exists()
    assert meta["not_marked"] == 0

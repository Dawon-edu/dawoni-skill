"""2단계 검수: check.py의 scan.pages는 쪽 수를 박지 않는다(답안 쪽이 여럿인 양식)."""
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

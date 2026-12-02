# /// script
# requires-python = ">=3.9"
# dependencies = ["openpyxl"]
# ///
"""엑셀 점수표 — 전체 요약 · 반마다 시트 · 채점 근거. AI 없음.

사용: uv run scores_xlsx.py <작업 폴더> [-o 점수표.xlsx]
 - 상태 파일(dawoni/exam.json · classes.json · students/<반>/*.json)만 읽는다. 시작할 때 check.py를 돌린다.
 - 문항 계·총점·석차·평균·최고·최저·응시·전체 요약은 모두 엑셀 수식(강사가 점수를 고치면 다시 계산).
 - 반 시트: 번호 | 반 | 이름 | 칸마다 점수(문항마다 '○번 계') | 총점 | 석차 | 비고, 4행은 배점.
 - 미응시는 점수 칸을 비우고 석차도 비운다(석차 수식이 오류를 내지 않게). 검토 필요 칸은 노랑 + 비고에 까닭.
   이름 미확인 학생은 이름 옆에 '(이름 확인)'.
 - 서식(열 너비·글꼴·색)은 강사들이 보정한 성적 엑셀의 것을 따랐다. 칸 수·문항 수는 exam.json에서 만든다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import check, report as check_report  # noqa: E402
from state_lib import cell_score, is_absent, load_classes, load_exam, load_students  # noqa: E402

HEAD_FILL = PatternFill("solid", fgColor="D9E1F2")
BAND_FILL = PatternFill("solid", fgColor="F2F2F2")
SUM_FILL = PatternFill("solid", fgColor="FFF2CC")
TOTAL_FILL = PatternFill("solid", fgColor="FCE4D6")
REVIEW_FILL = PatternFill("solid", fgColor="FFFF00")
THIN = Side(style="thin")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
F = lambda **k: Font(name="Arial", size=k.pop("size", 10), **k)   # noqa: E731
CENTER = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
CENTER_H = Alignment(horizontal="center")   # 전체 요약은 세로 맞춤 없음
HEAD_WRAP = Alignment(horizontal="center", vertical="center", wrap_text=True)
ABSENT_NOTE = "미응시 (답안지 없음)"
FOOTNOTE = ('※ 평균·석차는 응시자 기준입니다. 노란 칸과 비고의 "검토 필요"는 판독·채점이 불확실해 확인이 필요한 곳입니다. '
            "점수를 고치면 합계·석차가 자동으로 다시 계산됩니다.")


def _q(name):
    return "'" + name.replace("'", "''") + "'"


def columns(exam):
    """열 배치 → (칸 열 {칸 id: 열 번호}, 문항 계 열 {문항 id: 열 번호}, 총점 열, 석차 열, 비고 열, 머리 목록)."""
    col = 4
    cell_col, sum_col, heads = {}, {}, []
    for it in exam["items"]:
        for c in it["cells"]:
            cell_col[c["id"]] = col
            heads.append((col, c.get("label") or c["id"], "cell", c))
            col += 1
        sum_col[it["id"]] = col
        heads.append((col, f"{it.get('name') or str(it['id']) + '번'} 계", "sum", it))
        col += 1
    return cell_col, sum_col, col, col + 1, col + 2, heads


def student_note(exam, s):
    parts = []
    if is_absent(s):
        parts.append(s.get("note") or ABSENT_NOTE)
    elif s.get("note"):
        parts.append(s["note"])
    rev = []
    for c in exam["cells"]:
        d = (s.get("cells") or {}).get(c["id"]) or {}
        if d.get("review"):
            rev.append(f"{c['id']} {d.get('review_reason') or ''}".strip())
    if rev:
        parts.append("검토 필요: " + " / ".join(rev))
    return " · ".join(parts)


def class_sheet(wb, exam, cls, students):
    ws = wb.create_sheet(cls)
    cell_col, sum_col, tcol, rcol, ncol, heads = columns(exam)
    title = exam.get("title") or "성적"
    ws["A1"] = f"{title} 성적 — {cls}"
    ws["A1"].font = F(size=13, bold=True)
    for c, text in ((1, "번호"), (2, "반"), (3, "이름")):
        ws.cell(3, c, text)
    for c, text, kind, obj in heads:
        ws.cell(3, c, text)
    ws.cell(3, tcol, "총점")
    ws.cell(3, rcol, "석차")
    ws.cell(3, ncol, "비고")
    ws.row_dimensions[3].height = 30
    for c in range(1, ncol + 1):
        x = ws.cell(3, c)
        x.font, x.fill, x.alignment, x.border = F(bold=True), HEAD_FILL, HEAD_WRAP, BOX
    # 4행: 배점
    ws.cell(4, 3, "배점")
    for c, text, kind, obj in heads:
        ws.cell(4, c, obj["points"] if kind == "cell" else sum(x["points"] for x in obj["cells"]))
    ws.cell(4, tcol, sum(c["points"] for c in exam["cells"]))
    for c in range(1, ncol + 1):
        x = ws.cell(4, c)
        x.font, x.fill, x.alignment, x.border = F(bold=True), BAND_FILL, CENTER_H, BOX
    first = 5
    last = max(first, first + len(students) - 1)
    sumcols = list(sum_col.values())
    for n, s in enumerate(students):
        r = first + n
        ws.cell(r, 1, s["no"])
        ws.cell(r, 2, cls)
        name = s.get("name") or ""
        if s.get("name_confirmed") is False:
            name += " (이름 확인)"
        ws.cell(r, 3, name)
        absent = is_absent(s)
        for it in exam["items"]:
            for c in it["cells"]:
                v = None if absent else cell_score(s, c["id"])
                x = ws.cell(r, cell_col[c["id"]], v)
                d = (s.get("cells") or {}).get(c["id"]) or {}
                if d.get("review"):
                    x.fill = REVIEW_FILL
            cs = [cell_col[c["id"]] for c in it["cells"]]
            ws.cell(r, sum_col[it["id"]], None if absent else f"=SUM({L(min(cs))}{r}:{L(max(cs))}{r})")
        ws.cell(r, tcol, None if absent else "=" + "+".join(f"{L(c)}{r}" for c in sumcols))
        if not absent:
            ws.cell(r, rcol, f"=RANK({L(tcol)}{r},${L(tcol)}${first}:${L(tcol)}${last})")
        ws.cell(r, ncol, student_note(exam, s) or None)
        for c in range(1, ncol + 1):
            x = ws.cell(r, c)
            x.border = BOX
            x.alignment = LEFT if c == ncol else CENTER
            x.font = F(bold=(c == 3 or c == tcol))
            if c in sumcols:
                x.fill = SUM_FILL
            elif c == tcol:
                x.fill = TOTAL_FILL
    # 평균·최고·최저·응시
    stat_rows = ((last + 1, "평균", "AVERAGE", "0.0"), (last + 2, "최고", "MAX", "0"), (last + 3, "최저", "MIN", "0"))
    stat_cols = [c for c in range(4, tcol + 1)]
    for r, label, fn, fmt in stat_rows:
        ws.cell(r, 3, label)
        for c in stat_cols:
            x = ws.cell(r, c, f"={fn}({L(c)}{first}:{L(c)}{last})")
            x.number_format = fmt
        for c in range(1, ncol + 1):
            x = ws.cell(r, c)
            x.font, x.fill, x.alignment, x.border = F(bold=True), BAND_FILL, CENTER_H, BOX
    r = last + 4
    ws.cell(r, 3, "응시").font = F(bold=True)
    ws.cell(r, 4, f"=COUNT({L(tcol)}{first}:{L(tcol)}{last})").font = F(bold=True)
    ws.cell(r, 5, "명").font = F(bold=True)
    ws.cell(r + 2, 1, FOOTNOTE).font = F(size=9, italic=True)
    # 열 너비·틀 고정
    ws.column_dimensions["A"].width = 5
    ws.column_dimensions["B"].width = 9
    ws.column_dimensions["C"].width = 10
    for c, text, kind, obj in heads:
        ws.column_dimensions[L(c)].width = 8 if (kind == "cell" and "\n" in str(text)) else 7
    ws.column_dimensions[L(tcol)].width = 7
    ws.column_dimensions[L(rcol)].width = 6
    ws.column_dimensions[L(ncol)].width = 62
    ws.freeze_panes = "D5"
    return {"first": first, "last": last}


def summary_sheet(wb, exam, classes, rows):
    ws = wb["전체 요약"]
    cell_col, sum_col, tcol, rcol, ncol, heads = columns(exam)
    ws["A1"] = f"{exam.get('title') or '성적'} 반별 요약"
    ws["A1"].font = F(size=13, bold=True)
    heads_txt = ["반", "응시"]
    for it in exam["items"]:
        heads_txt.append(f"{it.get('name') or str(it['id']) + '번'} 평균({sum(c['points'] for c in it['cells'])})")
    total_pts = sum(c["points"] for c in exam["cells"])
    heads_txt += [f"총점 평균({total_pts})", "최고", "최저"]
    for i, t in enumerate(heads_txt, 1):
        x = ws.cell(3, i, t)
        x.font, x.fill, x.alignment, x.border = F(bold=True), HEAD_FILL, CENTER_H, BOX
    for n, cls in enumerate(classes):
        r = 4 + n
        a, b = rows[cls]["first"], rows[cls]["last"]
        q = _q(cls)
        rng = lambda col: f"{q}!{L(col)}{a}:{L(col)}{b}"   # noqa: E731
        vals = [cls, f"=COUNT({rng(tcol)})"]
        fmts = ["General", "General"]
        for it in exam["items"]:
            vals.append(f"=AVERAGE({rng(sum_col[it['id']])})")
            fmts.append("0.0")
        vals += [f"=AVERAGE({rng(tcol)})", f"=MAX({rng(tcol)})", f"=MIN({rng(tcol)})"]
        fmts += ["0.0", "General", "General"]
        for i, (v, fm) in enumerate(zip(vals, fmts), 1):
            x = ws.cell(r, i, v)
            x.font, x.alignment, x.border, x.number_format = F(), CENTER_H, BOX, fm
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 7
    for i in range(len(exam["items"])):
        ws.column_dimensions[L(3 + i)].width = 13
    ws.column_dimensions[L(3 + len(exam["items"]))].width = 15
    ws.column_dimensions[L(4 + len(exam["items"]))].width = 7
    ws.column_dimensions[L(5 + len(exam["items"]))].width = 7


def reasons_sheet(wb, exam, classes, by_class):
    ws = wb.create_sheet("채점 근거")
    for i, t in enumerate(["반", "이름", "문항", "득점", "배점", "감점 사유 / 메모"], 1):
        x = ws.cell(1, i, t)
        x.font, x.fill, x.border = F(bold=True), HEAD_FILL, BOX
    r = 2
    for cls in classes:
        for s in by_class[cls]:
            if is_absent(s):
                continue
            for c in exam["cells"]:
                d = (s.get("cells") or {}).get(c["id"]) or {}
                sc = cell_score(s, c["id"])
                text = d.get("memo") or d.get("reason") or ""
                if sc is None or (sc >= c["points"] and not text):
                    continue
                for i, v in enumerate([cls, s.get("name") or "", (c.get("label") or c["id"]).replace("\n", " "), sc, c["points"], text], 1):
                    x = ws.cell(r, i, v)
                    x.font, x.border = F(), BOX
                r += 1
    for k, w in zip("ABCDEF", (9, 10, 13, 6, 6, 50)):
        ws.column_dimensions[k].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{max(2, r - 1)}"


def build(work, out_path):
    work = Path(work)
    errors, warnings, stats = check(work)
    if errors:
        check_report(errors, warnings, stats, quiet=True)
        print("상태 파일에 오류가 있어 엑셀을 만들지 않았습니다.")
        return 1
    exam = load_exam(work)
    classes = load_classes(work)
    wb = Workbook()
    wb.active.title = "전체 요약"
    by_class, rows = {}, {}
    for cls in classes:
        by_class[cls] = load_students(work, cls)
        rows[cls] = class_sheet(wb, exam, cls, by_class[cls])
    summary_sheet(wb, exam, classes, rows)
    reasons_sheet(wb, exam, classes, by_class)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))
    n = sum(len(v) for v in by_class.values())
    print(f"점수표: 반 {len(classes)}개 · 학생 {n}명 · 시트 {len(wb.sheetnames)}개 → {out_path}")
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("work", help="작업 폴더(dawoni/ 가 들어 있는 곳)")
    ap.add_argument("-o", "--out", help="결과 엑셀 (기본: <작업 폴더>/<시험명>.xlsx — 폴더 이름이 시험명)")
    a = ap.parse_args(argv)
    return build(a.work, a.out or str(Path(a.work).resolve() / f"{Path(a.work).resolve().name}.xlsx"))


if __name__ == "__main__":
    sys.exit(main())

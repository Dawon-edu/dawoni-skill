# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy", "pymupdf>=1.24.3", "fonttools"]
# ///
"""채점 답안지 PDF — 반 하나. 원본 스캔 PDF의 쪽 위에 빨간 글씨(총점·문항 점수·칸 점수·이유)를 얹는다. AI 없음.

사용: uv run marked_pdf.py <작업 폴더> --class <반> [--font auto|builtin|<글꼴 파일>] [--no-marks] [-o 결과.pdf]
                           [--students 1,5,7] [--report 보고.json]
 - 상태 파일(dawoni/exam.json · dawoni/students/<반>/*.json)만 읽는다. 시작할 때 check.py를 돌린다.
 - 쪽 그림을 다시 넣지 않는다(원본 쪽을 그대로 복사하고 글씨만 얹음 → 용량 그대로). 열었을 때 바로 서도록 쪽 회전을 맞춘다.
 - 학생 순서: 스캔 순서(스캔 파일, 쪽). 스캔이 없는 학생(미응시·추가 응시)은 빠진다.
 - 이유는 답안 칸의 잉크가 가장 적은 자리에 쓴다. 자리가 없으면 글씨를 줄인다.
 - 표시: 칸 왼쪽 위 구석(인쇄된 소문항 표시 자리)에 모든 칸 같은 작은 크기로 — 만점 동그라미, 0점 빗금, 부분 점수 세모. `--no-marks`로 끈다.
 - 글꼴: PC에 깔린 한글 글꼴(Windows 맑은 고딕 → 맥 산돌고딕 Neo·애플고딕 → 리눅스 Noto CJK·나눔 → pymupdf 내장 CJK).
   저장소에는 글꼴 파일이 없다. 주 글꼴에 없는 글자(√ ㉠ 그리스 문자 …)는 깔린 기호 글꼴·내장 글꼴로 대신하고, 그래도 없으면 ?.
   쓴 글꼴과 대체한 글자 수는 한 줄 보고에 나온다. 식은 유니코드 글자(√ ² ½ × ÷ →)까지만.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from pathlib import Path

import cv2
import numpy as np
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import check, report as check_report  # noqa: E402
from scan_lib import imread, img_to_pdf, ink_mask  # noqa: E402
from state_lib import (fmt_num, is_absent, item_sums, load_exam, load_students, read_json, total,  # noqa: E402
                       cell_score, write_json)

RED = (0.86, 0.06, 0.06)
MARGIN = 5          # 칸 테두리에서 글씨까지 띄우는 픽셀
INK_OK = 0.012      # 이유 글씨 자리의 잉크 비율이 이 아래면 '빈자리'
REASON_SIZES = (14, 12, 10.5, 9, 8, 7, 6)   # pt, 큰 것부터
SCORE_MAX_PT = 30


def _win_fonts():
    import os
    root = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows") / "Fonts"
    return root


# 주 글꼴 후보(앞이 우선). Windows 맑은 고딕(굵게) → 맥 산돌고딕 Neo / 애플고딕 → 리눅스 Noto CJK·나눔. 없으면 pymupdf 내장 CJK("korea").
def main_font_candidates():
    w = _win_fonts()
    return [w / "malgunbd.ttf", w / "malgun.ttf",
            Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
            Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf"), Path("/Library/Fonts/AppleGothic.ttf"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
            Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
            Path("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
            Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf")]


# 주 글꼴에 없는 글자(√ ㉠ 그리스 문자 …)를 대신할 글꼴 후보 — 있는 것을 차례로 쓴다.
def symbol_font_candidates():
    w = _win_fonts()
    return [w / "seguisym.ttf", w / "cambria.ttc", w / "arial.ttf",
            Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"), Path("/System/Library/Fonts/Apple Symbols.ttf"),
            Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]


def _single_face(path):
    """글꼴 모음(.ttc/.otc, 맥 산돌고딕 Neo 등)은 첫 글꼴 하나만 따로 떼어 낸다 — pymupdf는 모음 파일을 통째로
    PDF에 넣어 버려 용량이 수십 MB가 되고 글자만 줄이기(subset_fonts)도 안 된다. 낱개 글꼴 파일이면 None."""
    path = Path(path)
    if path.suffix.lower() not in (".ttc", ".otc"):
        return None
    try:
        import io
        from fontTools.ttLib import TTFont
        buf = io.BytesIO()
        TTFont(str(path), fontNumber=0, lazy=True).save(buf)
        return buf.getvalue()
    except Exception as e:  # noqa: BLE001 — fontTools 없음 등: 모음 파일 그대로(용량만 커진다)
        print("글꼴 모음에서 첫 글꼴을 떼지 못했습니다(용량만 커짐):", e)
        return None


BUILTIN = "korea"   # pymupdf에 내장된 CJK 글꼴(PDF에 넣지 않고 보는 쪽이 대신 그린다 — 마지막 수단)


class Fonts:
    """주 글꼴 + 대체 글꼴 사슬. 글자마다 처음 가진 글꼴을 고르고, 같은 글꼴로 이어지는 글자를 한 덩이(run)로 묶는다.

    main: None(자동: PC에 깔린 글꼴) · "builtin" · 글꼴 파일 경로. 어느 것이든 뒤에 대체 글꼴(깔린 기호 글꼴 → 내장 CJK)이 붙는다.
    """

    def __init__(self, main=None):
        self.specs, self.fonts, self.names, self.buffers = [], [], [], []   # specs: [("file", Path) | ("builtin", 이름)]
        if main and str(main) != "builtin":
            if not self._add_file(Path(main)):
                raise SystemExit(f"글꼴 파일을 읽지 못했습니다: {main}")
        elif main is None:
            for c in main_font_candidates():   # 있어도 못 읽는 파일은 조용히 다음 후보로
                if self._add_file(c):
                    break
        if not self.specs:
            self._add_builtin()
        for c in symbol_font_candidates():
            if not any(sp[1] == c for sp in self.specs):
                self._add_file(c)
        if not any(sp[0] == "builtin" for sp in self.specs):
            self._add_builtin()
        self.subst = {}     # 주 글꼴에 없어 다른 글꼴로 쓴 글자 → 횟수
        self.missing = {}   # 어디에도 없어 ?로 쓴 글자 → 횟수

    def _add_file(self, path):
        """글꼴 파일 하나를 사슬 끝에 붙인다. 없거나 읽지 못하면 False(붙이지 않음)."""
        try:
            if not path.is_file():
                return False
            buf = _single_face(path)
            font = pymupdf.Font(fontbuffer=buf) if buf else pymupdf.Font(fontfile=str(path))
        except Exception:  # noqa: BLE001 — 깨진 글꼴·권한 없음 등
            return False
        self.names.append(f"F{len(self.specs)}")
        self.specs.append(("file", path))
        self.buffers.append(buf)
        self.fonts.append(font)
        return True

    def _add_builtin(self):
        self.names.append(BUILTIN)
        self.specs.append(("builtin", BUILTIN))
        self.buffers.append(None)
        self.fonts.append(pymupdf.Font(BUILTIN))

    @property
    def is_builtin(self):
        return self.specs[0][0] == "builtin"

    @property
    def main_label(self):
        kind, ref = self.specs[0]
        return ref if kind == "builtin" else Path(ref).name

    def pick(self, ch):
        """글자 하나 → 글꼴 번호, 또는 (글꼴 번호, 바꾼 글자들), 또는 None."""
        for i, f in enumerate(self.fonts):
            if f.has_glyph(ord(ch)):
                return i
        alt = unicodedata.normalize("NFKD", ch)   # ₂ → 2, ㎏ → kg
        if alt != ch:
            for i, f in enumerate(self.fonts):
                if all(f.has_glyph(ord(c)) for c in alt):
                    return i, alt
        return None

    def runs(self, text, count=False):
        out = []   # [(글꼴 번호, 글자들)]
        for ch in text:
            if ch in "\n\r\t":
                ch = " "
            if ch == " ":
                i, c = (out[-1][0] if out else 0), " "
            else:
                r = self.pick(ch)
                if r is None:
                    i, c = 0, "?"
                    if not self.fonts[0].has_glyph(ord("?")):
                        i = len(self.fonts) - 1
                    if count:
                        self.missing[ch] = self.missing.get(ch, 0) + 1
                elif isinstance(r, tuple):
                    i, c = r
                    if count:
                        self.subst[ch] = self.subst.get(ch, 0) + 1
                else:
                    i, c = r, ch
                    if count and i != 0:
                        self.subst[ch] = self.subst.get(ch, 0) + 1
            if out and out[-1][0] == i:
                out[-1] = (i, out[-1][1] + c)
            else:
                out.append((i, c))
        return out

    def width_pt(self, text, size):
        return sum(self.fonts[i].text_length(t, fontsize=size) for i, t in self.runs(text))


MARK_FRAC = 0.025   # 표시 한 변 = 쪽 너비의 이 비율(200dpi 2000px 폭에서 약 50px = 인쇄된 소문항 표시 글자 높이의 1.7배쯤)
MARK_INDENT = 0.006  # 칸 왼쪽 위 구석에서 들여 쓰는 정도(쪽 너비 비율)


def label_corner(res, band, meta):
    """표시를 그릴 자리 — 모든 칸에 같은 크기, 칸 안쪽 왼쪽 위 구석에서 조금 들여. → [x0, y0, x1, y1] (쪽 그림 픽셀)
    · 한 소문항에 답안 칸이 여럿이고 좁은 소문항 표시 칸(답안 칸 왼쪽 열)이 있으면 그 열의 왼쪽 위,
    · 아니면 답안 칸(여럿이면 첫 칸)의 왼쪽 위.
    인쇄된 소문항 표시 위에 겹쳐 앉는다. 자리를 한 함수에 모아 둬서, 빈 답안지 양식이 오면 여기만 고친다."""
    W = meta["size"][0]
    side, ind = MARK_FRAC * W, MARK_INDENT * W
    ans = band["answers"][0]["box"]
    tx = res.get("table", {}).get("x") or []
    if len(tx) >= 2 and ans[0] - tx[1] > 50 * meta["dpi"] / 200 and len(band["answers"]) > 1:   # 소문항 표시 열 (200dpi에서 50px)
        x0, y0 = tx[1], band["score_box"][1]
    else:
        x0, y0 = ans[0], ans[1]
    return [x0 + ind, y0 + ind, x0 + ind + side, y0 + ind + side]


def parse_pages_meta(pages_dir):
    pm = read_json(Path(pages_dir) / "pages.json")
    lp = read_json(Path(pages_dir) / "layout_pages.json")
    return {p["page"]: p for p in pm["pages"]}, {p["page"]: p for p in lp["pages"]}


class Marker:
    def __init__(self, doc, fonts: Fonts):
        self.doc = doc
        self.fonts = fonts
        self.placed = []     # 보고용
        self.xref = {}

    def _font_on(self, page):
        self._page_fonts = set()

    def _use(self, page, i):
        """쓰는 글꼴만 그 쪽에 넣는다(안 쓴 기호 글꼴이 수십 MB씩 들어가지 않게)."""
        if i in self._page_fonts:
            return
        self._page_fonts.add(i)
        kind, ref = self.fonts.specs[i]
        if kind != "file":
            return
        if self.fonts.buffers[i]:
            page.insert_font(fontname=self.fonts.names[i], fontbuffer=self.fonts.buffers[i])
        else:
            page.insert_font(fontname=self.fonts.names[i], fontfile=str(ref))

    @staticmethod
    def _axis(meta):
        """바로 선 그림의 +x 방향이 PDF(회전 전) 좌표에서 어디인지 → (dx, dy, rotate)."""
        x0, y0 = img_to_pdf(meta, 500.0, 500.0)
        x1, y1 = img_to_pdf(meta, 600.0, 500.0)
        dx, dy = x1 - x0, y1 - y0
        if abs(dx) >= abs(dy):
            return (1, 0, 0) if dx > 0 else (-1, 0, 180)
        return (0, -1, 90) if dy < 0 else (0, 1, 270)

    def text_lines(self, page, meta, x, y, lines, size_pt, line_gap=1.15):
        """바로 선 그림의 픽셀 (x, y) = 첫 줄 글줄 바탕선의 왼쪽 끝. lines = [문자열]."""
        k = meta["dpi"] / 72.0
        dx, dy, rot = self._axis(meta)
        for n, line in enumerate(lines):
            by = y + n * size_pt * line_gap * k
            px, py = x, by
            for i, t in self.fonts.runs(line, count=True):
                ax, ay = img_to_pdf(meta, px, py)
                self._use(page, i)
                page.insert_text((ax, ay), t, fontname=self.fonts.names[i], fontsize=size_pt, color=RED,
                                 rotate=rot)
                px += self.fonts.fonts[i].text_length(t, fontsize=size_pt) * k

    def line(self, page, meta, x0, y0, x1, y1, width_pt=1.0):
        a = img_to_pdf(meta, x0, y0)
        b = img_to_pdf(meta, x1, y1)
        page.draw_line(a, b, color=RED, width=width_pt)

    # --- 한 칸 안에 가운데로 쓰기 (점수) ---
    def centered(self, page, meta, box, text, kind, max_pt=SCORE_MAX_PT, frac=0.62, tag=None, underline=False):
        k = meta["dpi"] / 72.0
        x0, y0, x1, y1 = box
        bw, bh = x1 - x0 - 2 * MARGIN, y1 - y0 - 2 * MARGIN
        size = min(max_pt, bh / k * frac)
        w = self.fonts.width_pt(text, size) * k
        if w > bw:
            size *= bw / w
            w = self.fonts.width_pt(text, size) * k
        h = size * k            # 글자 높이(근사: 글자 크기)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        bx = cx - w / 2
        by = cy + h * 0.35      # 바탕선 (글자 높이의 가운데가 칸 가운데)
        self.text_lines(page, meta, bx, by, [text], size)
        if underline:
            self.line(page, meta, bx, by + h * 0.18, bx + w, by + h * 0.18, max(0.8, size / 14))
        rect = [bx, by - h * 0.8, bx + w, by + h * 0.22]
        self._record(kind, tag, rect, box)
        return rect

    def _record(self, kind, tag, rect, container, ink=None, fallback=False):
        rect = [float(v) for v in rect]
        inside = (rect[0] >= container[0] - 1 and rect[1] >= container[1] - 1 and rect[2] <= container[2] + 1
                  and rect[3] <= container[3] + 1)
        self.placed.append({"kind": kind, "tag": tag, "rect": [int(round(v)) for v in rect], "inside": bool(inside),
                            "ink": None if ink is None else round(ink, 4), "fallback": fallback})

    # --- 동그라미(만점) · 빗금(0점) · 세모(부분 점수): 칸 왼쪽 위의 작은 고정 크기 ---
    def mark(self, page, meta, r, score, points, tag=None, container=None):
        cx, cy, side = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, r[2] - r[0]
        w = 1.3
        pt = lambda x, y: img_to_pdf(meta, x, y)   # noqa: E731
        if score >= points:
            pts = [pt(cx + side / 2 * np.cos(t), cy + side / 2 * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 49)]
            page.draw_polyline(pts, color=RED, width=w, closePath=True)
        elif score <= 0:
            page.draw_line(pt(r[0], r[3]), pt(r[2], r[1]), color=RED, width=w)
        else:
            page.draw_polyline([pt(cx, r[1]), pt(r[2], r[3]), pt(r[0], r[3])], color=RED, width=w, closePath=True)
        self._record("mark", tag, r, container or r)

    # --- 이유: 잉크가 가장 적은 자리 ---
    def reason(self, page, meta, boxes, text, ink_int, tag=None):
        k = meta["dpi"] / 72.0
        best = None
        for size in REASON_SIZES:
            for box in boxes:
                x0, y0, x1, y1 = box[0] + MARGIN, box[1] + MARGIN, box[2] - MARGIN, box[3] - MARGIN
                bw, bh = x1 - x0, y1 - y0
                if bw < 20 or bh < 10:
                    continue
                lines = self._wrap(text, size, bw / k)
                if lines is None:
                    continue
                w = max(self.fonts.width_pt(ln, size) for ln in lines) * k
                h = (size * 1.15 * (len(lines) - 1) + size * 1.0) * k
                if w > bw or h > bh:
                    continue
                cand = self._slide(ink_int, x0, y0, x1, y1, w, h)
                if cand is None:
                    continue
                frac, cx, cy = cand
                cost = frac + 0.03 * (1 - (cx + w - x0) / max(1, bw))   # 비슷하면 오른쪽(점수 칸 가까운 쪽)
                if best is None or cost < best[0]:
                    best = (cost, frac, size, lines, cx, cy, w, h, box)
            if best is not None and best[1] <= INK_OK:
                break
        if best is None:
            self._record("reason", tag, [0, 0, 0, 0], boxes[0], fallback=True)
            self.placed[-1]["inside"] = False
            return None
        cost, frac, size, lines, cx, cy, w, h, box = best
        self.text_lines(page, meta, cx, cy + size * k * 0.82, lines, size)
        self._record("reason", tag, [cx, cy, cx + w, cy + h], box, ink=frac, fallback=frac > INK_OK)
        return best

    def _wrap(self, text, size_pt, width_pt, max_lines=3):
        if self.fonts.width_pt(text, size_pt) <= width_pt:
            return [text]
        lines, cur = [], ""
        for ch in text:
            if self.fonts.width_pt(cur + ch, size_pt) > width_pt and cur:
                lines.append(cur.rstrip())
                cur = ch.lstrip() if ch == " " else ch
            else:
                cur += ch
        if cur.strip():
            lines.append(cur.rstrip())
        return lines if len(lines) <= max_lines else None

    @staticmethod
    def _slide(ii, x0, y0, x1, y1, w, h, step=6):
        """(x0..x1, y0..y1) 안에서 w×h 창을 밀어 잉크 비율이 가장 낮은 자리 → (비율, x, y)."""
        w, h = int(np.ceil(w)), int(np.ceil(h))
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        H, W = ii.shape[0] - 1, ii.shape[1] - 1
        x1, y1 = min(x1, W), min(y1, H)
        x0, y0 = max(0, x0), max(0, y0)
        if x1 - x0 < w or y1 - y0 < h:
            return None
        xs = np.arange(x0, x1 - w + 1, step)
        ys = np.arange(y0, y1 - h + 1, step)
        if xs[-1] != x1 - w:
            xs = np.append(xs, x1 - w)
        if ys[-1] != y1 - h:
            ys = np.append(ys, y1 - h)
        X, Y = np.meshgrid(xs, ys)
        s = ii[Y + h, X + w] - ii[Y, X + w] - ii[Y + h, X] + ii[Y, X]
        frac = s / float(w * h * 255)
        # 가장 낮은 비율 중 오른쪽(x 큰 것)·위쪽을 고른다
        m = frac.min()
        cand = np.argwhere(frac <= m + 1e-9)
        iy, ix = max(cand, key=lambda t: (xs[t[1]], -ys[t[0]]))
        return float(m), int(xs[ix]), int(ys[iy])


def build(work, cls, font, out_path, only=None, report_path=None, quiet=False, marks=True):
    work = Path(work)
    errors, warnings, stats = check(work, only=[cls])
    if errors:
        check_report(errors, warnings, stats, quiet=True)
        print("상태 파일에 오류가 있어 PDF를 만들지 않았습니다.")
        return 1
    exam = load_exam(work)
    cells_by_band = {c["band"]: c for c in exam["cells"] if c.get("band")}
    students = [s for s in load_students(work, cls) if s.get("scan") and not is_absent(s)]
    if only:
        students = [s for s in students if s["no"] in only]
    if not students:
        print(f"반 {cls}에 스캔이 있는 학생이 없습니다.")
        return 1
    main_file = max({s["scan"]["file"] for s in students}, key=lambda f: sum(1 for s in students if s["scan"]["file"] == f))
    students.sort(key=lambda s: (s["scan"]["file"] != main_file, s["scan"]["file"], s["scan"]["pages"][0]))

    fonts = Fonts(None if font in (None, "auto") else font)
    out = pymupdf.open()
    srcs, metas = {}, {}
    plan = []   # (student, [(쪽 번호 in out, 스캔 쪽 번호, kind)])
    t0 = time.time()
    for s in students:
        f = s["scan"]["file"]
        if f not in srcs:
            srcs[f] = pymupdf.open(str(work / f))
            metas[f] = parse_pages_meta(work / s["scan"]["pages_dir"])
        pm, lp = metas[f]
        entry = []
        for pg in s["scan"]["pages"]:
            out.insert_pdf(srcs[f], from_page=pg - 1, to_page=pg - 1)
            page = out[-1]
            page.set_rotation((pm[pg].get("pdf_rotation", 0) + pm[pg]["rot_cw"]) % 360)
            entry.append((len(out) - 1, pg, f))
        plan.append((s, entry))

    mk = Marker(out, fonts)
    n_pages = 0
    for s, entry in plan:
        for oi, pg, f in entry:
            pm, lp = metas[f]
            meta, res = pm[pg], lp[pg].get("resolved")
            page = out[oi]
            mk._font_on(page)
            n_pages += 1
            if not res:
                mk.placed.append({"kind": "skip", "tag": f"{s['no']}:p{pg}", "rect": [0, 0, 0, 0], "inside": True,
                                  "ink": None, "fallback": False})
                continue
            tagp = f"{s['no']}:p{pg}"
            if res["kind"] == "cover":
                _cover(mk, page, meta, res, exam, s, tagp)
            elif res["kind"] == "answer":
                gray = cv2.cvtColor(imread(Path(work) / s["scan"]["pages_dir"] / meta["file"]), cv2.COLOR_BGR2GRAY)
                mask = ink_mask(gray)
                ii = cv2.integral(mask)
                _answer(mk, page, meta, res, cells_by_band, s, tagp, ii, marks)
    try:
        out.subset_fonts()
    except Exception as e:  # noqa: BLE001 — fontTools가 없으면 글꼴 전체가 들어가 용량이 커질 뿐
        print("글꼴 줄이기 실패(용량만 커짐):", e)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(str(out_path), garbage=4, deflate=True)
    dt = time.time() - t0
    placed = mk.placed
    reasons = [p for p in placed if p["kind"] == "reason"]
    inks = [p["ink"] for p in reasons if p["ink"] is not None]
    summ = {"class": cls, "students": len(students), "pages": len(out), "texts": len(placed),
            "outside": sum(1 for p in placed if not p["inside"]),
            "reasons": len(reasons), "reason_fallback": sum(1 for p in reasons if p["fallback"]),
            "reason_ink_mean": round(float(np.mean(inks)), 4) if inks else 0.0,
            "reason_ink_max": round(float(max(inks)), 4) if inks else 0.0,
            "marks": sum(1 for p in placed if p["kind"] == "mark"),
            "seconds": round(dt, 1), "bytes": out_path.stat().st_size, "font": fonts.main_label,
            "font_substituted": dict(fonts.subst), "font_missing": dict(fonts.missing)}
    if report_path:
        write_json(report_path, {"summary": summ, "placed": placed})
    if not quiet:
        print(f"{cls}: 학생 {summ['students']}명 {summ['pages']}쪽, 글씨 {summ['texts']}개(칸 밖 {summ['outside']}), "
              f"이유 {summ['reasons']}개(빈자리 못 찾음 {summ['reason_fallback']}, 겹침 평균 {summ['reason_ink_mean']:.3f}"
              f" 최대 {summ['reason_ink_max']:.3f}), 표시 {summ['marks']}개, {summ['seconds']}초, {summ['bytes'] // 1024}KB → {out_path}")
        sub = "".join(summ["font_substituted"]) or "-"
        print(f"  글꼴: {summ['font']} (대체 글꼴로 쓴 글자 {sum(summ['font_substituted'].values())}개: {sub}; "
              f"어디에도 없어 ?로 쓴 글자 {sum(summ['font_missing'].values())}개)")
        if fonts.is_builtin:
            print("  주의: PC에서 한글 글꼴(맑은 고딕 등)을 찾지 못해 내장 글꼴로 썼습니다. 이 글꼴은 PDF에 들어가지 않아 "
                  "보는 프로그램에 따라 빨간 글씨가 다르게 보이거나 깨질 수 있습니다.")
    return 0


def _cover(mk, page, meta, res, exam, s, tag):
    sums = item_sums(exam, s)
    rev = {}
    for c in exam["cells"]:
        cell = (s.get("cells") or {}).get(c["id"]) or {}
        if cell.get("review"):
            rev[c["item"]] = True
    rows = {str(r["item"]): r for r in res.get("score_rows", [])}
    for it in exam["items"]:
        r = rows.get(str(it["id"]))
        if not r:
            continue
        mk.centered(page, meta, r["box"], fmt_num(sums[it["id"]]) + ("?" if rev.get(it["id"]) else ""), "item_score",
                    max_pt=22, tag=f"{tag}:item{it['id']}")
    slot = res.get("total_slot")
    if slot:
        pts = sum(c["points"] for c in exam["cells"])
        x0, y0, x1, y1 = slot
        wide = x1 - x0
        top = [x0 - wide, y0, x1, y0 + (y1 - y0) * 0.62]   # 총점은 크게: 총점 자리에서 왼쪽의 빈 머리 여백까지 쓴다
        mk.centered(page, meta, top, f"{fmt_num(total(exam, s))} / {fmt_num(pts)}", "total", max_pt=34, frac=0.7,
                    tag=f"{tag}:total", underline=True)
        if s.get("name_confirmed") is False:
            mk.centered(page, meta, [x0 - wide, y0 + (y1 - y0) * 0.62, x1, y1], "(이름 확인)", "name_check", max_pt=11,
                        frac=0.6, tag=f"{tag}:name")


def _answer(mk, page, meta, res, cells_by_band, s, tag, ii, marks=True):
    for b in res.get("bands", []):
        cell = cells_by_band.get(b["id"])
        if not cell:
            continue
        data = (s.get("cells") or {}).get(cell["id"]) or {}
        sc = cell_score(s, cell["id"])
        if sc is None:
            continue
        mk.centered(page, meta, b["score_box"], fmt_num(sc) + ("?" if data.get("review") else ""), "cell_score",
                    max_pt=SCORE_MAX_PT, tag=f"{tag}:{cell['id']}")
        reason = str(data.get("reason") or "").strip()
        if reason and b.get("answers"):
            mk.reason(page, meta, [a["box"] for a in b["answers"]], reason, ii, tag=f"{tag}:{cell['id']}")
        if marks and b.get("answers"):
            r = label_corner(res, b, meta)
            m = 20 * meta["dpi"] / 200.0   # 표시는 칸 줄을 걸쳐도 된다
            ans = [a["box"] for a in b["answers"]]
            tx = res.get("table", {}).get("x") or [ans[0][0]]
            cont = [min(min(a[0] for a in ans), tx[1] if len(tx) > 1 else 1e9) - m, min(a[1] for a in ans) - m,
                    max(a[2] for a in ans), max(a[3] for a in ans)]
            mk.mark(page, meta, r, sc, cell["points"], tag=f"{tag}:{cell['id']}", container=cont)


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("work", help="작업 폴더(dawoni/ 가 들어 있는 곳)")
    ap.add_argument("--class", dest="cls", required=True, help="반 ID (엑셀 시트 이름과 같음)")
    ap.add_argument("--font", default="auto", help="auto(기본: PC에 깔린 한글 글꼴) · builtin(pymupdf 내장) · 글꼴 파일 경로")
    ap.add_argument("--no-marks", action="store_true", help="동그라미·빗금·세모를 그리지 않는다")
    ap.add_argument("-o", "--out", help="결과 PDF (기본: <작업 폴더>/채점 답안지/<반>_채점답안지.pdf)")
    ap.add_argument("--students", help="이 번호만(쉼표) — 견본용")
    ap.add_argument("--report", help="글씨 자리 보고 JSON")
    a = ap.parse_args(argv)
    out = a.out or str(Path(a.work) / "채점 답안지" / f"{a.cls}_채점답안지.pdf")
    only = {int(x) for x in a.students.split(",")} if a.students else None
    return build(a.work, a.cls, a.font, out, only, a.report, marks=not a.no_marks)


if __name__ == "__main__":
    sys.exit(main())

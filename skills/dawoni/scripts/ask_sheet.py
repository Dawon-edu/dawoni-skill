# /// script
# requires-python = ">=3.9"
# dependencies = ["opencv-python-headless", "numpy", "pymupdf>=1.24.3", "fonttools"]
# ///
"""물을 것 목록(ask.json) → 번호 붙인 확대 그림이 든 `확인할_것.pdf` 한 개. AI 없음.

사용: uv run ask_sheet.py <ask.json> -o 확인할_것.pdf [--font auto|builtin|<글꼴 파일>] [--all]
 ask.json: {"items": [{"no": 1, "where": "1반 · 학생 3 · 3번 ㉡칸", "image": "ask/q001.png",
                       "ai_read": "AI가 읽은 것", "question": "짧은 물음", "answer": null}]}
 - image는 ask.json이 있는 폴더 기준(절대 경로도 됨). 그림이 없으면 글만 적는다.
 - 답(answer)이 이미 있는 물음은 빼고 만든다(`--all`이면 전부). 한 쪽(A4)에 여러 개.
 - 그림은 칸·이름 칸을 자른 것(crop.py·names_sheet.py의 결과)을 그대로 쓴다 — 쪽 너비·높이 안에 맞춰 키우거나 줄인다.
 - 글꼴은 marked_pdf.py와 같은 PC 글꼴 사슬.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import pymupdf

sys.path.insert(0, str(Path(__file__).resolve().parent))
from marked_pdf import Fonts  # noqa: E402
from scan_lib import imread  # noqa: E402

PW, PH, MG = 595.0, 842.0, 36.0          # A4(pt)와 여백
BLACK, RED, GRAY = (0, 0, 0), (0.75, 0.05, 0.05), (0.45, 0.45, 0.45)


class Writer:
    def __init__(self, doc, fonts):
        self.doc, self.fonts = doc, fonts
        self.page, self.y = None, 0.0
        self.new_page()

    def new_page(self):
        self.page = self.doc.new_page(width=PW, height=PH)
        self.used = set()
        self.y = MG

    def _use(self, i):
        if i in self.used:
            return
        self.used.add(i)
        kind, ref = self.fonts.specs[i]
        if kind == "file":
            buf = self.fonts.buffers[i]
            if buf:
                self.page.insert_font(fontname=self.fonts.names[i], fontbuffer=buf)
            else:
                self.page.insert_font(fontname=self.fonts.names[i], fontfile=str(ref))

    def text(self, x, text, size, color=BLACK):
        """한 줄(넘치면 줄바꿈). 쓴 높이를 돌려준다."""
        lines, cur = [], ""
        for ch in text:
            if ch == "\n" or self.fonts.width_pt(cur + ch, size) > PW - MG - x:
                lines.append(cur)
                cur = "" if ch == "\n" else ch
            else:
                cur += ch
        lines.append(cur)
        h = size * 1.35
        for ln in lines:
            if self.y + h > PH - MG:
                self.new_page()
            px = x
            for i, t in self.fonts.runs(ln):
                self._use(i)
                self.page.insert_text((px, self.y + size), t, fontname=self.fonts.names[i], fontsize=size, color=color)
                px += self.fonts.fonts[i].text_length(t, fontsize=size)
            self.y += h
        return h * len(lines)

    def need(self, h):
        if self.y + h > PH - MG:
            self.new_page()


def build(ask_path, out_path, font="auto", include_answered=False):
    ask_path = Path(ask_path)
    ask = json.loads(ask_path.read_text(encoding="utf-8"))
    items = [it for it in ask["items"] if include_answered or it.get("answer") in (None, "")]
    fonts = Fonts(None if font == "auto" else font)
    doc = pymupdf.open()
    w = Writer(doc, fonts)
    w.text(MG, "확인할 것", 18, RED)
    w.text(MG, f"{len(items)}개 — 번호마다 한 줄씩 답해 주세요 (예: \"3번은 2mg, 5번은 김○○\"). 모르겠으면 \"못 읽음\".", 10, GRAY)
    w.y += 8
    for it in items:
        img_h = 0.0
        img_path = None
        if it.get("image"):
            ip = Path(it["image"])
            img_path = ip if ip.is_absolute() else ask_path.parent / ip
            im = imread(img_path)
            ih, iw = im.shape[:2]
            maxw = PW - 2 * MG
            sc = min(1.0 * maxw / iw, 190.0 / ih)
            img_w, img_h = iw * sc, ih * sc
        w.need(20 + img_h + 52)
        w.text(MG, f"{it['no']}번 · {it.get('where', '')}", 12, RED)
        if img_path is not None:
            rect = pymupdf.Rect(MG, w.y + 2, MG + img_w, w.y + 2 + img_h)
            w.page.insert_image(rect, filename=str(img_path))
            w.page.draw_rect(rect, color=(0.8, 0.8, 0.8), width=0.5)
            w.y += img_h + 6
        if it.get("ai_read") not in (None, ""):
            w.text(MG, f"AI가 읽은 것: {it['ai_read']}", 11, BLACK)
        w.text(MG, it.get("question", ""), 11, RED)
        w.y += 12
    doc.save(str(out_path), garbage=3, deflate=True)
    return len(items), fonts


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ask_json")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--font", default="auto")
    ap.add_argument("--all", action="store_true", help="답이 있는 물음도 넣는다")
    a = ap.parse_args(argv)
    n, fonts = build(a.ask_json, a.out, a.font, a.all)
    print(f"물음 {n}개 → {a.out}" + (" (글꼴이 내장이라 보는 프로그램에 따라 다르게 보일 수 있다)" if fonts.is_builtin else ""))


if __name__ == "__main__":
    main()

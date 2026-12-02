# /// script
# requires-python = ">=3.10"
# dependencies = ["python-hwpx>=7.0.3,<8", "pymupdf"]   # HWP→HWPX에 hwpx.hwp5.package를 쓴다 — 큰 판이 바뀌면 시험 후 올린다
# ///
"""시험지·해설지(HWP·HWPX·DOCX·PDF)를 읽어 글(text.md) + 그림(images/) + meta.json으로 낸다. AI 없음.

사용: uv run read_doc.py <문서> -o <출력 폴더>        # 읽기
      uv run read_doc.py <문서> --probe              # meta만 빨리 (글자 층 유무·쪽 수·그림 수) — 파일 분류용
 --render   PDF의 모든 쪽을 그림(images/page-N.png)으로도 낸다 (글자 층이 없거나 수식이 깨질 때 자동으로도 낸다)
 --dpi N    쪽 그림 해상도 (기본 130)

text.md 모양 — 문단은 빈 줄로 나뉜다:
 - 표: 줄마다 `| 칸 | 칸 |`, 칸 안의 줄바꿈은 `<br>`. 병합 칸은 그대로(합치지 않음).
 - 수식: `$한글 수식 스크립트$`(HWP·HWPX는 LaTeX가 아니라 한글 수식 표기, DOCX는 글자만 뽑은 것).
 - 그림: `[그림: images/파일]`. 옮기지 못한 것은 `[못 옮김: 종류]` 자리 표시.
 - 미주·각주: 달린 자리에 `[미주1]`, 그 문단(표)이 끝난 바로 뒤에 `> [미주1] 내용`(여러 문단이면 `>` 줄 여럿).
   미주의 번호는 문서 차례대로 센 번호다(한글의 미주 번호와 같다).
 - PDF: `## 쪽 N` 머리 아래에 그 쪽의 글.
HWP는 먼저 HWPX로 바꿔 출력 폴더에 `converted.hwpx`로 두고 그것을 읽는다(원본은 그대로). 변환에서 옮기지 못한 것은
meta.json의 `not_converted`에 센다. 한글 프로그램이 필요 없다.

meta.json: format, pages, has_text_layer, chars, paragraphs, tables, endnotes, footnotes, equations, images, images_unresolved,
 not_marked(못 옮긴 것의 수), not_converted(HWP 변환에서 못 옮긴 것), warnings.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

try:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔
except Exception:  # noqa: BLE001
    pass

IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".emf", ".wmf"}


def ln(e):
    """네임스페이스를 뗀 태그 이름."""
    t = e.tag
    return t.rsplit("}", 1)[-1] if isinstance(t, str) else ""


class Out:
    """문단 모으기와 개수 세기. 미주는 달린 블록이 끝난 뒤에 붙인다."""

    def __init__(self, img_dir: Path | None):
        self.blocks: list[str] = []
        self.pending: list[str] = []
        self.count = Counter()
        self.notes = {"endnote": 0, "footnote": 0}
        self.warnings: list[str] = []
        self.images: dict[str, str] = {}      # 문서 안 이름 → images/ 안의 파일 이름
        self.img_dir = img_dir
        self.unresolved: set[str] = set()

    def block(self, text: str):
        text = text.rstrip()
        if text.strip():
            self.blocks.append(text)
        self.flush()

    def flush(self):
        if self.pending:
            self.blocks.extend(self.pending)
            self.pending = []

    def lost(self, what: str):
        self.count["not_marked"] += 1
        self.count["lost:" + what] += 1
        return f"[못 옮김: {what}]"


def save_image(out: Out, name: str, data: bytes, suffix: str) -> str:
    """그림을 images/에 둔다. BMP·TIFF는 보기 좋게 PNG로(못 바꾸면 그대로)."""
    if name in out.images:
        return out.images[name]
    stem = re.sub(r"[^\w.-]", "_", Path(name).stem)
    suffix = suffix.lower()
    if suffix in (".bmp", ".tif", ".tiff"):
        try:
            import pymupdf
            data = pymupdf.Pixmap(data).tobytes("png")
            suffix = ".png"
        except Exception:  # noqa: BLE001
            pass
    fn = stem + suffix
    if out.img_dir is not None:
        out.img_dir.mkdir(parents=True, exist_ok=True)
        (out.img_dir / fn).write_bytes(data)
    out.images[name] = f"images/{fn}"
    out.count["images"] = len(out.images)
    return out.images[name]


# ───────────────────────── HWPX ─────────────────────────

class Hwpx:
    def __init__(self, path: Path, out: Out):
        self.z = zipfile.ZipFile(path)
        self.out = out
        self.names = {n: n for n in self.z.namelist()}
        self.bin = {}   # binaryItemIDRef(이름, 확장자 없이) → zip 안 경로
        for n in self.z.namelist():
            if n.startswith("BinData/"):
                self.bin[Path(n).stem] = n
        self.note_no = {"endnote": 0, "footnote": 0}
        self.heading = {}    # paraPr id → (type, numbering id, level)
        self.numbering = {}  # numbering id → {level: (형식 글, numFormat, 시작)}
        self.counters = {}   # (미주 안인가, numbering id) → {level: 지금 번호}
        self.in_note = False
        self.read_header()

    def read_header(self):
        try:
            root = ET.fromstring(self.z.read("Contents/header.xml"))
        except KeyError:
            return
        for e in root.iter():
            t = ln(e)
            if t == "paraPr":
                for h in e:
                    if ln(h) == "heading":
                        self.heading[e.get("id")] = (h.get("type"), h.get("idRef"), int(h.get("level") or 0))
            elif t == "numbering":
                lv = {}
                for ph in e:
                    if ln(ph) == "paraHead":
                        lv[int(ph.get("level"))] = ((ph.text or ""), ph.get("numFormat"), int(ph.get("start") or 1))
                self.numbering[e.get("id")] = lv

    FMT = {"HANGUL_SYLLABLE": "가나다라마바사아자차카타파하", "HANGUL_JAMO": "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ",
           "CIRCLED_DIGIT": "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳",
           "CIRCLED_HANGUL_SYLLABLE": "㉮㉯㉰㉱㉲㉳㉴㉵㉶㉷㉸㉹㉺㉻",
           "LATIN_SMALL": "abcdefghijklmnopqrstuvwxyz", "LATIN_CAPITAL": "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
           "CIRCLED_LATIN_SMALL": "ⓐⓑⓒⓓⓔⓕⓖⓗⓘⓙⓚⓛⓜⓝⓞⓟⓠⓡⓢⓣⓤⓥⓦⓧⓨⓩ"}

    def fmt_num(self, v, fmt):
        chars = self.FMT.get(fmt)
        if chars:
            return chars[(v - 1) % len(chars)]
        if fmt in ("ROMAN_CAPITAL", "ROMAN_SMALL"):
            pairs = [(10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
            r, n = "", v
            for val, sym in pairs:
                while n >= val:
                    r, n = r + sym, n - val
            return r.upper() if fmt == "ROMAN_CAPITAL" else r
        return str(v)

    def num_prefix(self, p) -> str:
        """문단 모양의 자동 번호(1. 2. … / 가. 나. …)를 글로 푼다. 한글은 이 번호를 글이 아니라 모양으로 붙인다."""
        h = self.heading.get(p.get("paraPrIDRef"))
        if not h or h[0] in (None, "NONE"):
            return ""
        typ, nid, level = h
        if typ == "BULLET":
            return ""
        lv = self.numbering.get(nid)
        if not lv or level + 1 not in lv:
            self.out.count["not_marked"] += 1
            self.out.count["lost:자동 번호"] += 1
            return "[못 옮김: 자동 번호] "
        c = self.counters.setdefault((self.in_note, nid), {})
        c[level + 1] = c.get(level + 1, lv[level + 1][2] - 1) + 1
        for k in [k for k in c if k > level + 1]:
            del c[k]
        s = lv[level + 1][0]
        for k in range(1, level + 2):
            fmt = lv.get(k, ("", "DIGIT", 1))[1]
            s = s.replace(f"^{k}", self.fmt_num(c.get(k, lv.get(k, ("", "", 1))[2]), fmt))
        return s + " "

    def sections(self):
        names = sorted((n for n in self.z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"(\d+)", Path(n).stem).group(1)))
        return names

    def run(self):
        for sec in self.sections():
            root = ET.fromstring(self.z.read(sec))
            for p in root:
                if ln(p) == "p":
                    self.top_para(p)

    # --- 문단 ---
    def top_para(self, p):
        text = self.para_text(p)
        # 문단에 표가 들어 있으면 para_text가 표를 `\x00TABLE`로 두고 따로 낸다
        self.out.count["paragraphs"] += 1
        self.emit_text(text)

    def emit_text(self, text):
        parts = text.split("\x01")   # \x01 = 표 블록 경계
        for part in parts:
            self.out.block(part)

    def para_text(self, p) -> str:
        """문단 하나의 글. 표는 \x01로 문단 글과 나눠 앞뒤에 붙인다."""
        buf: list[str] = [self.num_prefix(p)]
        for run in p:
            if ln(run) != "run":
                continue
            for el in run:
                t = ln(el)
                if t == "t":
                    buf.append(self.t_text(el))
                elif t == "tbl":
                    buf.append("\x01" + self.table(el) + "\x01")
                elif t == "ctrl":
                    buf.append(self.ctrl(el))
                elif t == "equation":
                    buf.append(self.equation(el))
                elif t == "pic":
                    buf.append(self.pic(el))
                elif t in ("rect", "container", "ellipse", "line", "polygon", "arc", "curve", "connectLine",
                           "textart", "ole", "compose", "dutmal", "chart", "video"):
                    buf.append(self.shape(el))
                elif t in ("secPr", "colPr", "linesegarray"):
                    continue
                else:
                    pass
        return "".join(buf)

    def t_text(self, t) -> str:
        s = [t.text or ""]
        for ch in t:
            name = ln(ch)
            if name == "tab":
                s.append("\t")
            elif name in ("lineBreak",):
                s.append("\n")
            elif name == "nbSpace" or name == "fwSpace":
                s.append(" ")
            elif name == "hyphen":
                s.append("-")
            elif name in ("markpenBegin", "markpenEnd", "titleMark", "insertBegin", "insertEnd", "deleteBegin",
                          "deleteEnd"):
                pass
            s.append(ch.tail or "")
        return "".join(s)

    def equation(self, el) -> str:
        self.out.count["equations"] += 1
        sc = next((c for c in el if ln(c) == "script"), None)
        s = (sc.text or "").strip() if sc is not None else ""
        if not s:
            return self.out.lost("수식")
        return f"${s}$"

    def pic(self, el) -> str:
        ref = None
        for e in el.iter():
            if ln(e) == "img":
                ref = e.get("binaryItemIDRef")
                break
        if not ref or ref not in self.bin:
            self.out.unresolved.add(str(ref))
            return self.out.lost("그림") + self.caption(el)
        n = self.bin[ref]
        fn = save_image(self.out, ref, self.z.read(n), Path(n).suffix)
        return f"[그림: {fn}]" + self.caption(el)

    def caption(self, el) -> str:
        """그림·도형의 캡션(`[그림 1]` 같은 것 — 문제가 그림을 이 이름으로 부른다)."""
        for sub in el:
            if ln(sub) == "caption":
                for sl in sub:
                    if ln(sl) == "subList":
                        t = " ".join(self.sublist_text(sl).split())
                        if t:
                            return f" (캡션: {t})"
        return ""

    def shape(self, el) -> str:
        """글상자·도형. 안의 글·그림·수식은 읽고, 그림뿐인 도형은 자리만."""
        found = []
        for sub in el:
            if ln(sub) == "drawText":
                for sl in sub:
                    if ln(sl) == "subList":
                        found.append(self.sublist_text(sl))
            elif ln(sub) in ("pic", "equation"):
                found.append(self.pic(sub) if ln(sub) == "pic" else self.equation(sub))
            elif ln(sub) in ("rect", "container", "ellipse", "line", "polygon", "arc", "curve", "connectLine"):
                found.append(self.shape(sub))
        found.append(self.caption(el).strip())
        text = " ".join(x for x in found if x.strip())
        if text.strip():
            return text
        self.out.count["shapes_empty"] += 1
        return ""

    def sublist_text(self, sl) -> str:
        paras = []
        for p in sl:
            if ln(p) == "p":
                self.out.count["paragraphs"] += 1
                paras.append(self.para_text(p).replace("\x01", "\n"))
        return "\n".join(x for x in paras if x.strip())

    def ctrl(self, c) -> str:
        s = []
        for el in c:
            t = ln(el)
            if t in ("endNote", "footNote"):
                s.append(self.note(el, "endnote" if t == "endNote" else "footnote"))
            elif t == "equation":
                s.append(self.equation(el))
            elif t == "pic":
                s.append(self.pic(el))
            elif t == "autoNum":
                pass   # 번호는 한글이 자동으로 붙이는 것 — 아래 note()가 센다
            elif t in ("rect", "container", "ellipse", "line", "polygon", "arc", "curve", "textart"):
                s.append(self.shape(el))
        return "".join(s)

    def note(self, el, kind) -> str:
        self.note_no[kind] += 1
        n = self.note_no[kind]
        self.out.notes[kind] += 1
        label = ("미주" if kind == "endnote" else "각주") + str(n)
        body = []
        old, self.in_note = self.in_note, True
        for k in [k for k in self.counters if k[0]]:
            del self.counters[k]   # 미주마다 번호를 다시 센다
        for sl in el:
            if ln(sl) == "subList":
                for p in sl:
                    if ln(p) == "p":
                        self.out.count["paragraphs"] += 1
                        body.append(self.para_text(p).replace("\x01", "\n"))
        self.in_note = old
        lines = [b for b in "\n".join(body).split("\n") if b.strip()]
        quote = "\n".join(("> [%s] " % label if i == 0 else "> ") + b.strip() for i, b in enumerate(lines))
        self.out.pending.append(quote or f"> [{label}] (빈 미주)")
        return f"[{label}]"

    def table(self, tbl) -> str:
        self.out.count["tables"] += 1
        rows = []
        for tr in tbl:
            if ln(tr) != "tr":
                continue
            cells = []
            for tc in tr:
                if ln(tc) != "tc":
                    continue
                txt = []
                for sl in tc:
                    if ln(sl) == "subList":
                        txt.append(self.sublist_text(sl))
                cells.append(" ".join(x for x in txt if x).replace("\n", "<br>").strip())
            rows.append("| " + " | ".join(cells) + " |")
        return "\n".join(rows)


def read_hwpx(path: Path, out: Out):
    h = Hwpx(path, out)
    h.run()
    return {"pages": None}


def hwp_to_hwpx(src: Path, dest: Path):
    """HWP → HWPX (python-hwpx, 한글 프로그램 없이). (옮기지 못한 것 개수 dict) 돌려준다."""
    from hwpx.hwp5.package import convert, to_hwpx_bytes
    conv = convert(src.read_bytes())
    data = to_hwpx_bytes(conv.files)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dict(conv.report.unconverted)


# ───────────────────────── DOCX ─────────────────────────

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


class Docx:
    def __init__(self, path: Path, out: Out):
        self.z = zipfile.ZipFile(path)
        self.out = out
        self.rels = self.read_rels("word/_rels/document.xml.rels")
        self.num = self.read_numbering()
        self.counters: dict = {}
        self.notes_xml = {}
        for kind, part in (("endnote", "word/endnotes.xml"), ("footnote", "word/footnotes.xml")):
            if part in self.z.namelist():
                root = ET.fromstring(self.z.read(part))
                self.notes_xml[kind] = {el.get(W + "id"): el for el in root if ln(el) == kind}
        self.note_no = {"endnote": 0, "footnote": 0}
        self.in_note = False

    def read_rels(self, part):
        if part not in self.z.namelist():
            return {}
        return {r.get("Id"): r.get("Target") for r in ET.fromstring(self.z.read(part))}

    def read_numbering(self):
        """numId → ilvl → (numFmt, lvlText, start). 자동 번호를 글로 풀기 위한 최소한."""
        if "word/numbering.xml" not in self.z.namelist():
            return {}
        root = ET.fromstring(self.z.read("word/numbering.xml"))
        absn = {}
        for a in root.findall(W + "abstractNum"):
            lv = {}
            for l in a.findall(W + "lvl"):
                fmt = l.find(W + "numFmt")
                txt = l.find(W + "lvlText")
                st = l.find(W + "start")
                lv[int(l.get(W + "ilvl"))] = (fmt.get(W + "val") if fmt is not None else "decimal",
                                              txt.get(W + "val") if txt is not None else "",
                                              int(st.get(W + "val")) if st is not None else 1)
            absn[a.get(W + "abstractNumId")] = lv
        res = {}
        for n in root.findall(W + "num"):
            ab = n.find(W + "abstractNumId")
            if ab is not None and ab.get(W + "val") in absn:
                res[n.get(W + "numId")] = absn[ab.get(W + "val")]
        return res

    @staticmethod
    def fmt_num(v, fmt):
        if fmt == "lowerLetter":
            return chr(ord("a") + (v - 1) % 26)
        if fmt == "upperLetter":
            return chr(ord("A") + (v - 1) % 26)
        if fmt == "decimalEnclosedCircle":
            return chr(0x2460 + v - 1) if 1 <= v <= 20 else str(v)
        if fmt == "koreanGanada":
            return "가나다라마바사아자차카타파하"[(v - 1) % 14]
        if fmt == "bullet":
            return "•"
        return str(v)

    def number_prefix(self, p) -> str:
        ppr = p.find(W + "pPr")
        npr = ppr.find(W + "numPr") if ppr is not None else None
        if npr is None:
            return ""
        nid = npr.find(W + "numId")
        il = npr.find(W + "ilvl")
        if nid is None or nid.get(W + "val") in (None, "0"):
            return ""
        nid = nid.get(W + "val")
        il = int(il.get(W + "val")) if il is not None else 0
        lv = self.num.get(nid)
        if not lv or il not in lv:
            self.out.count["not_marked"] += 1
            self.out.count["lost:자동 번호"] += 1
            return "[못 옮김: 자동 번호] "
        scope = (self.in_note, nid)
        c = self.counters.setdefault(scope, {})
        c[il] = c.get(il, lv[il][2] - 1) + 1
        for k in [k for k in c if k > il]:
            del c[k]
        fmt, txt, _ = lv[il]
        s = txt
        for k in range(il + 1):
            f = lv.get(k, ("decimal", "", 1))[0]
            s = s.replace(f"%{k+1}", self.fmt_num(c.get(k, lv.get(k, (0, 0, 1))[2]), f))
        return (s or self.fmt_num(c[il], fmt)) + " "

    def run(self):
        root = ET.fromstring(self.z.read("word/document.xml"))
        body = root.find(W + "body")
        for el in body:
            if ln(el) == "p":
                self.out.count["paragraphs"] += 1
                self.out.block(self.walk_para(el, numbered=True))
            elif ln(el) == "tbl":
                self.out.block(self.table(el))

    def walk_para(self, p, numbered) -> str:
        s = [self.number_prefix(p)] if numbered else []

        def walk(node):
            for ch in node:
                t = ln(ch)
                tag = ch.tag
                if tag == W + "t":
                    s.append(ch.text or "")
                elif tag == W + "tab":
                    s.append("\t")
                elif tag in (W + "br", W + "cr"):
                    s.append("\n")
                elif tag in (M + "oMath",):
                    self.out.count["equations"] += 1
                    s.append("$" + "".join(x.text or "" for x in ch.iter(M + "t")).strip() + "$")
                elif tag == M + "oMathPara":
                    walk(ch)
                elif tag == W + "drawing" or tag == W + "pict":
                    s.append(self.drawing(ch))
                elif tag in (W + "endnoteReference", W + "footnoteReference"):
                    s.append(self.note(ch, "endnote" if tag == W + "endnoteReference" else "footnote"))
                elif tag in (W + "pPr", W + "rPr", W + "numPr"):
                    continue
                else:
                    walk(ch)
        walk(p)
        return "".join(s)

    def drawing(self, d) -> str:
        for e in d.iter():
            if e.tag == A + "blip":
                rid = e.get(R + "embed")
                tgt = self.rels.get(rid)
                if tgt:
                    part = "word/" + tgt if not tgt.startswith("/") else tgt[1:]
                    if part in self.z.namelist():
                        fn = save_image(self.out, part, self.z.read(part), Path(part).suffix)
                        return f"[그림: {fn}]"
        self.out.unresolved.add("drawing")
        return self.out.lost("그림")

    def note(self, ref, kind) -> str:
        nid = ref.get(W + "id")
        el = self.notes_xml.get(kind, {}).get(nid)
        self.note_no[kind] += 1
        n = self.note_no[kind]
        self.out.notes[kind] += 1
        label = ("미주" if kind == "endnote" else "각주") + str(n)
        if el is None:
            self.out.pending.append(f"> [{label}] (내용 없음)")
            return f"[{label}]"
        old = self.in_note
        self.in_note = True
        lines = []
        for p in el.iter(W + "p"):
            self.out.count["paragraphs"] += 1
            lines.append(self.walk_para(p, numbered=True))
        self.in_note = old
        lines = [x for x in "\n".join(lines).split("\n") if x.strip()]
        self.out.pending.append("\n".join(("> [%s] " % label if i == 0 else "> ") + x.strip()
                                          for i, x in enumerate(lines)) or f"> [{label}] (빈 미주)")
        return f"[{label}]"

    def table(self, tbl) -> str:
        self.out.count["tables"] += 1
        rows = []
        for tr in tbl.findall(W + "tr"):
            cells = []
            for tc in tr.findall(W + "tc"):
                ps = []
                for p in tc.findall(W + "p"):
                    self.out.count["paragraphs"] += 1
                    ps.append(self.walk_para(p, numbered=True))
                cells.append("<br>".join(x for x in ps if x.strip()).strip())
            rows.append("| " + " | ".join(cells) + " |")
        return "\n".join(rows)


def docx_pages(path: Path):
    try:
        z = zipfile.ZipFile(path)
        m = re.search(r"<Pages>(\d+)</Pages>", z.read("docProps/app.xml").decode("utf-8", "ignore"))
        return int(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


# ───────────────────────── PDF ─────────────────────────

def read_pdf(path: Path, out: Out, outdir: Path | None, render: bool, dpi: int, probe: bool):
    import pymupdf
    doc = pymupdf.open(path)
    chars = 0
    pages_text = []
    img_count = 0
    blank_pages = 0
    for i, pg in enumerate(doc, 1):
        t = pg.get_text("text").strip()
        chars += len(re.sub(r"\s", "", t))
        if not re.sub(r"\s", "", t):
            blank_pages += 1
        img_count += len(pg.get_images(full=False))
        pages_text.append(t)
    n = len(doc)
    has_text = chars >= 30 * max(1, n) * 0.2 and blank_pages < n
    info = {"pages": n, "has_text_layer": bool(chars > 0 and blank_pages < n), "chars": chars,
            "blank_pages": blank_pages}
    out.count["images"] = img_count
    # 글자가 아주 적으면 스캔으로 본다
    scanned = chars < 20 * n
    info["looks_scanned"] = scanned
    if probe:
        return info
    for i, t in enumerate(pages_text, 1):
        out.blocks.append(f"## 쪽 {i}")
        out.blocks.append(t if t else "[글자 없음 — 쪽 그림을 보세요]")
        out.count["paragraphs"] += len([x for x in t.split("\n") if x.strip()])
    if (render or scanned or has_text is False) and outdir is not None:
        d = outdir / "images"
        d.mkdir(parents=True, exist_ok=True)
        mat = pymupdf.Matrix(dpi / 72, dpi / 72)
        for i, pg in enumerate(doc, 1):
            pg.get_pixmap(matrix=mat).save(str(d / f"page-{i}.png"))
        out.blocks.append(f"[쪽 그림 {n}장: images/page-1.png … images/page-{n}.png]")
        info["rendered"] = n
    return info


# ───────────────────────── 공통 ─────────────────────────

def detect(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".hwp", ".hwpx", ".docx", ".pdf"):
        return ext[1:]
    head = path.read_bytes()[:8]
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "hwp"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK"):
        z = zipfile.ZipFile(path)
        n = z.namelist()
        if "word/document.xml" in n:
            return "docx"
        if any(x.startswith("Contents/section") for x in n):
            return "hwpx"
    raise SystemExit(f"지원하지 않는 문서입니다: {path.name} (HWP·HWPX·DOCX·PDF만 읽습니다)")


def make_meta(fmt, out: Out, info, extra=None):
    c = out.count
    meta = {"format": fmt, "pages": info.get("pages"), "has_text_layer": info.get("has_text_layer", True),
            "chars": sum(len(b) for b in out.blocks),
            "paragraphs": c["paragraphs"], "tables": c["tables"], "endnotes": out.notes["endnote"],
            "footnotes": out.notes["footnote"], "equations": c["equations"], "images": len(out.images) or c["images"],
            "images_unresolved": len(out.unresolved), "not_marked": c["not_marked"],
            "not_marked_detail": {k[5:]: v for k, v in c.items() if k.startswith("lost:")},
            "not_converted": {}, "warnings": out.warnings}
    meta.update(info)
    if extra:
        meta.update(extra)
    return meta


def probe(path: Path) -> dict:
    fmt = detect(path)
    if fmt == "pdf":
        info = read_pdf(path, Out(None), None, False, 0, True)
        return {"format": "pdf", **info}
    if fmt == "docx":
        return {"format": "docx", "pages": docx_pages(path), "has_text_layer": True}
    # HWP·HWPX는 쪽 수가 파일에 없다 — 글자 층은 있다고 본다
    return {"format": fmt, "pages": None, "has_text_layer": True}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc", type=Path)
    ap.add_argument("-o", "--out", type=Path, help="출력 폴더 (text.md · images/ · meta.json)")
    ap.add_argument("--probe", action="store_true", help="meta만 빨리 (파일은 만들지 않음)")
    ap.add_argument("--render", action="store_true", help="PDF 쪽을 그림으로도")
    ap.add_argument("--dpi", type=int, default=130)
    a = ap.parse_args(argv)
    if not a.doc.exists():
        raise SystemExit(f"파일이 없습니다: {a.doc}")
    if a.probe:
        print(json.dumps(probe(a.doc), ensure_ascii=False))
        return 0
    if not a.out:
        raise SystemExit("-o <출력 폴더>를 주세요 (meta만 보려면 --probe).")
    outdir = a.out
    outdir.mkdir(parents=True, exist_ok=True)
    fmt = detect(a.doc)
    out = Out(outdir / "images")
    info, extra = {}, {}
    try:
        if fmt == "hwp":
            conv = outdir / "converted.hwpx"
            try:
                not_conv = hwp_to_hwpx(a.doc, conv)
            except Exception as e:  # noqa: BLE001 — 깨진 파일·python-hwpx가 모르는 구조
                raise SystemExit(f"HWP를 HWPX로 바꾸지 못했습니다({type(e).__name__}: {e}). "
                                 "한글에서 열어 'HWPX로 저장'한 파일을 주세요.")
            extra["not_converted"] = not_conv
            extra["converted_from"] = "hwp"
            info = read_hwpx(conv, out)
            fmt = "hwpx"
        elif fmt == "hwpx":
            info = read_hwpx(a.doc, out)
        elif fmt == "docx":
            Docx(a.doc, out).run()
            info = {"pages": docx_pages(a.doc)}
        else:
            info = read_pdf(a.doc, out, outdir, a.render, a.dpi, False)
    except zipfile.BadZipFile:
        raise SystemExit(f"문서가 깨졌습니다: {a.doc.name}")
    text = "\n\n".join(out.blocks) + "\n"
    (outdir / "text.md").write_text(text, encoding="utf-8")
    meta = make_meta(fmt, out, info, extra)
    (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    nc = sum(meta["not_converted"].values()) if meta["not_converted"] else 0
    print(f"{a.doc.name} → {outdir}/text.md  ({meta['format']}, 문단 {meta['paragraphs']}, 표 {meta['tables']}, "
          f"미주 {meta['endnotes']}, 수식 {meta['equations']}, 그림 {meta['images']}, "
          f"못 옮긴 것 {meta['not_marked']}" + (f", HWP 변환에서 못 옮긴 것 {nc}" if nc else "") + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())

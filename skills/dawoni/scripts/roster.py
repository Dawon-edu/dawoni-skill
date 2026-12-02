# /// script
# requires-python = ">=3.9"
# dependencies = ["openpyxl"]
# ///
"""반 명단(엑셀·CSV)을 읽어 반마다 `번호,이름` CSV로 정리한다. AI 없음. 전화번호 등 다른 열은 버린다.

사용: uv run roster.py <명단 파일 또는 폴더>… --classes 1반,2반 -o <시험 폴더>/dawoni/roster [--json 보고.json]
 - 이름 열: 머리글이 이름·성명·학생·name인 열, 없으면 한글 이름(2~5자)이 가장 많은 열. 번호 열: 번호·No·#, 없으면 줄 차례.
 - 반 정하기: ① 엑셀의 시트 이름 ② 파일 이름 ③ '반' 열의 값 — 알려 준 반 이름(--classes)과 맞추고, 못 맞추면
   남은 반이 하나뿐일 때만 짐작해 잇는다(`guess`로 표시). 명단 하나에 여러 반이 든 것과 반마다 파일이 따로인 것 모두.
 - 사진(jpg·png 등)은 읽지 않고 `photos`에 알린다 — AI가 그림을 읽어 같은 모양의 CSV를 쓴다.
출력: <-o>/<반>.csv (UTF-8) + 보고 JSON {"classes": {반: {"file","rows","source"}}, "photos": […], "unassigned": […], "notes": […]}

반 이름 잇기(2026-12-03 사용자 — 반 이름은 명단의 것, 스캔 파일 이름은 단서):
   uv run roster.py <명단 폴더> --suggest-scans "a1b.pdf,b2c.pdf" --json 결과.json
 - 명단의 반 이름 목록(`'반' 열의 값 · 시트 이름 · 반마다 따로인 파일의 이름`)을 내고, 스캔 파일마다 가장 그럴듯한 반을 제안한다:
   대소문자·띄어쓰기·하이픈 무시하고 같으면 `확실`, 파일 이름의 글자가 반 이름에 차례로 들어 있고(첫 글자 같음) 숫자가 같으면 `짐작`
   (예: `a1b` → `ABC1-B`), 반 이름이 파일 이름 안에 통째로 있으면 `짐작`, 후보가 둘 이상이거나 없으면 `모름`. 한 반에 두 파일이
   짐작으로 오면(나눠 스캔한 것일 수도, 잘못 맞춘 것일 수도) 둘 다 `모름` — 확실로 맞은 것끼리는 한 반에 여러 파일을 받는다.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
import sys
from pathlib import Path

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".bmp", ".tif", ".tiff", ".webp"}
TABLE_EXT = {".csv", ".xlsx", ".xlsm"}
NAME_HEAD = ("이름", "성명", "학생", "name")
NO_HEAD = ("번호", "no", "#", "넘버")
CLASS_HEAD = ("반", "class")
HANGUL_NAME = re.compile(r"^[가-힣]{2,5}[A-Za-z]?$")


def key(s):
    return re.sub(r"[^0-9a-z가-힣]", "", unicodedata.normalize("NFC", str(s)).lower())


def read_table(path):
    """파일 → {시트 이름: [[셀…]…]} (CSV는 이름 하나)."""
    path = Path(path)
    if path.suffix.lower() == ".csv":
        for enc in ("utf-8-sig", "cp949"):
            try:
                with open(path, encoding=enc, newline="") as f:
                    return {path.stem: [r for r in csv.reader(f)]}
            except UnicodeDecodeError:
                continue
        return {}
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out = {}
    for ws in wb.worksheets:
        out[ws.title] = [["" if c is None else str(c).strip() for c in row] for row in ws.iter_rows(values_only=True)]
    return out


def parse_rows(rows):
    """한 표 → [(반 또는 None, 번호, 이름)]. 표가 아니면 []."""
    rows = [[str(c).strip() for c in r] for r in rows if r and any(str(c).strip() for c in r)]
    if not rows:
        return []
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    name_col = no_col = cls_col = None
    start = 0
    for i, r in enumerate(rows[:6]):   # 머리글 줄 찾기
        heads = [c.lower().replace(" ", "") for c in r]
        nc = [j for j, h in enumerate(heads) if h in NAME_HEAD]
        if nc:
            name_col = nc[0]
            no_c = [j for j, h in enumerate(heads) if h in NO_HEAD]
            cl_c = [j for j, h in enumerate(heads) if h in CLASS_HEAD]
            no_col = no_c[0] if no_c else None
            cls_col = cl_c[0] if cl_c else None
            start = i + 1
            break
    body = rows[start:]
    if name_col is None:   # 머리글 없음: 한글 이름이 가장 많은 열
        best, bestn = None, 0
        for j in range(width):
            n = sum(1 for r in body if HANGUL_NAME.match(r[j]))
            if n > bestn:
                best, bestn = j, n
        if best is None or bestn < 2:
            return []
        name_col = best
        nos = [j for j in range(width) if j != name_col and sum(1 for r in body if re.fullmatch(r"\d{1,3}(\.0)?\s*번?", r[j])) >= max(2, len(body) // 2)]
        no_col = nos[0] if nos else None
    out = []
    for k, r in enumerate(body, 1):
        nm = r[name_col].strip()
        if not nm or nm in NAME_HEAD:
            continue
        no = k
        if no_col is not None:
            m = re.fullmatch(r"(\d{1,3})(\.0)?\s*번?", r[no_col].strip())   # "3" · "3.0" · "3번"
            if not m:
                continue
            no = int(m.group(1))
        out.append((r[cls_col].strip() if cls_col is not None and r[cls_col].strip() else None, no, nm))
    return out


DEFAULT_SHEET = re.compile(r"^(sheet|시트)\s*\d*$", re.I)
ROSTER_WORD = re.compile(r"(명단|출석부|roster|list|학생)", re.I)


def norm(s):
    """대소문자·띄어쓰기·기호 무시. 맥의 파일 이름은 한글이 자모로 풀려(NFD) 오므로 먼저 모은다."""
    return re.sub(r"[^0-9a-z가-힣]", "", unicodedata.normalize("NFC", str(s)).lower())


def class_names(paths):
    """명단 파일들 → 반 이름 목록(나온 차례). '반' 열의 값, 기본 이름이 아닌 시트 이름(여러 시트일 때), 반마다 파일이 따로면 파일 이름."""
    files = []
    for p in paths:
        p = Path(p)
        files += sorted(x for x in p.iterdir() if x.is_file()) if p.is_dir() else [p]
    tables = []
    for f in files:
        if f.suffix.lower() not in TABLE_EXT:
            continue
        try:
            sheets = read_table(f)
        except Exception:   # noqa: BLE001 — gather가 알린다
            continue
        for sheet, rows in sheets.items():
            parsed = parse_rows(rows)
            if parsed:
                tables.append((f, sheet, len(sheets), parsed))
    names = []
    per_file = sum(1 for t in tables if not any(cl for cl, _, _ in t[3])) > 1
    for f, sheet, nsheets, parsed in tables:
        cls = [cl for cl, _, _ in parsed if cl]
        if cls:
            got = list(dict.fromkeys(cls))
        elif nsheets > 1 and not DEFAULT_SHEET.match(sheet):
            got = [sheet]
        elif per_file or not DEFAULT_SHEET.match(f.stem):
            stem = ROSTER_WORD.sub("", f.stem).strip(" _-")
            got = [stem] if stem else []
        else:
            got = []
        for g in got:
            if g not in names:
                names.append(g)
    return names


def _subseq(a, b):
    it = iter(b)
    return all(ch in it for ch in a)


def suggest_scans(scans, names):
    """스캔 파일 이름들과 명단의 반 이름들 → {파일: {"class", "confidence": 확실|짐작|모름, "candidates": […]}}."""
    out = {}
    for f in scans:
        s = norm(Path(f).stem)
        exact = [n for n in names if norm(n) == s and s]
        if exact:
            out[f] = {"class": exact[0], "confidence": "확실", "candidates": exact}
            continue
        ds = "".join(re.findall(r"\d", s))
        cands = []
        for n in names:
            k = norm(n)
            if not k or not s:
                continue
            if (s[0] == k[0] and _subseq(s, k) and ds == "".join(re.findall(r"\d", k))) or (len(k) >= 2 and k in s):
                cands.append(n)
        if len(cands) == 1:
            out[f] = {"class": cands[0], "confidence": "짐작", "candidates": cands}
        else:
            out[f] = {"class": None, "confidence": "모름", "candidates": cands}
    taken = {}
    for f, v in out.items():
        if v["confidence"] == "짐작":
            taken.setdefault(v["class"], []).append(f)
    for c, fs in taken.items():
        if len(fs) > 1 or any(v["class"] == c and v["confidence"] == "확실" for v in out.values()):
            for f in fs:
                out[f] = {"class": None, "confidence": "모름", "candidates": out[f]["candidates"]}
    return out


def match_class(label, classes):
    k = key(label)
    if not k:
        return None
    for c in classes:
        if key(c) == k:
            return c
    hits = [c for c in classes if key(c) and (key(c) in k or k in key(c))]
    return hits[0] if len(hits) == 1 else None


def gather(paths, classes):
    files = []
    for p in paths:
        p = Path(p)
        files += sorted(x for x in p.iterdir() if x.is_file()) if p.is_dir() else [p]
    result = {c: None for c in classes}
    photos, unassigned, notes, pending = [], [], [], []
    for f in files:
        ext = f.suffix.lower()
        if ext in PHOTO_EXT:
            photos.append(f.name)
            continue
        if ext not in TABLE_EXT:
            continue
        try:
            sheets = read_table(f)
        except Exception as e:   # 깨진 파일 — 조용히 넘기지 않는다
            notes.append(f"{f.name}: 못 읽음 ({type(e).__name__})")
            continue
        got = 0
        for sheet, rows in sheets.items():
            parsed = parse_rows(rows)
            if not parsed:
                continue
            got += 1
            by_cls = {}
            for cl, no, nm in parsed:
                by_cls.setdefault(cl, []).append((no, nm))
            for cl, items in by_cls.items():
                label = cl or (sheet if len(sheets) > 1 else None) or f.stem
                c = (match_class(cl, classes) if cl else None) or match_class(sheet, classes) or match_class(f.stem, classes) or match_class(label, classes)
                if c and result.get(c) is None:
                    result[c] = {"file": f.name, "sheet": sheet if len(sheets) > 1 else "", "rows": items, "source": "이름 맞음"}
                else:
                    pending.append({"file": f.name, "sheet": sheet, "label": label, "rows": items, "named": bool(cl)})
        if not got:   # 표 파일인데 이름을 못 찾음 — 조용히 넘기지 않는다
            notes.append(f"{f.name}: 이름 열을 찾지 못함 — 열어 보고 AI가 번호·이름을 읽어 명단으로")
    free = [c for c in classes if result[c] is None]
    if len(free) == 1 and len(pending) == 1 and not pending[0]["named"]:   # 남은 것끼리 하나씩이면 짐작해 잇는다('반' 열에 다른 반 이름이 적힌 명단은 잇지 않는다)
        pd = pending.pop()
        result[free[0]] = {"file": pd["file"], "sheet": pd["sheet"], "rows": pd["rows"], "source": "짐작(남은 반 하나)"}
        notes.append(f"{pd['file']}를 {free[0]} 명단으로 짐작해 이었다 — 강사에게 확인")
    unassigned = [{"file": p["file"], "sheet": p["sheet"], "label": p["label"], "rows": len(p["rows"])} for p in pending]
    return result, photos, unassigned, notes


def write(result, outdir):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    rep = {}
    for c, v in result.items():
        if not v:
            continue
        path = outdir / f"{c}.csv"
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["번호", "이름"])
            for no, nm in v["rows"]:
                w.writerow([no, nm])
        rep[c] = {"file": v["file"], "sheet": v["sheet"], "rows": len(v["rows"]), "source": v["source"], "csv": str(path)}
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--classes", help="쉼표로 반 이름들")
    ap.add_argument("-o", "--out")
    ap.add_argument("--suggest-scans", help="쉼표로 스캔 파일 이름들 — 명단의 반 이름 목록과 파일마다 제안만 내고 끝")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a.suggest_scans is not None:
        names = class_names(a.paths)
        scans = [x.strip() for x in a.suggest_scans.split(",") if x.strip()]
        rep = {"names": names, "suggest": suggest_scans(scans, names)}
        if a.json:
            Path(a.json).parent.mkdir(parents=True, exist_ok=True)
            Path(a.json).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"명단의 반 이름 {len(names)}개 · " + ", ".join(f"{f}→{v['class'] or '?'}({v['confidence']})" for f, v in rep["suggest"].items()))
        return rep
    if not (a.classes and a.out):
        ap.error("--classes와 -o가 필요합니다")
    classes = [c.strip() for c in a.classes.split(",") if c.strip()]
    result, photos, unassigned, notes = gather(a.paths, classes)
    rep = {"classes": write(result, a.out), "photos": photos, "unassigned": unassigned, "notes": notes,
           "missing": [c for c in classes if not result[c]]}
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"명단: {len(rep['classes'])}개 반 읽음" + (f", 사진 {len(photos)}장(그림으로 읽어야 함)" if photos else "")
          + (f", 반을 못 정한 것 {len(unassigned)}개" if unassigned else "") + (f", 명단 없는 반 {len(rep['missing'])}개" if rep["missing"] else ""))
    return rep


if __name__ == "__main__":
    main()

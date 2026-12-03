# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""다워니의 큰 명령 — AI 판단이 끼지 않는 구간을 명령 하나로 묶는다. 낱개 스크립트는 이 명령이 대신 부른다.

사용: uv run dawoni.py <명령> <시험 폴더> [옵션]
  status      지금 어디까지 됐는지(학생 몇 명 중 판독·채점 몇 명, 물음 몇 개, 빠진 입력). 대화를 시작할 때 이것부터.
  prepare     폴더 분류 → 시험지 읽기 → 빈 답안지/양식 → 모든 반의 쪽 그림·칸·학생 나누기 → 명단 정리 → 이름 모음 그림
              (`--organize`: 폴더 밖에 있는 파일을 `1_시험지/`·`2_답안지/`로 옮긴다 — 옮기기만, `--set 파일=분류`로 분류를 정해 줄 수 있다)
              반 이름은 명단의 것: 스캔 파일 이름을 단서로 반에 잇고(`roster.py --suggest-scans`), `--map "파일=반 이름"`으로 정한다.
              한 반에 스캔이 여럿이면 dawoni/scans/<반>.pdf로 이어 쓴다. 결과는 dawoni/classes.json
  read-prep   (이름 결과가 있으면 학생 파일을 만들고) 판독할 학생의 그림과 묶음 목록. 판독이 끝난 학생은 건너뜀. `--class 반`이면 그 반만
  read-check  판독을 합치고 반마다 정상인지(학생·이름 확정·못 읽은 칸·빈 칸·명단과 학생 수) — 첫 반 뒤 나머지를 돌리기 전에
  grade-prep  판독문을 합치고, 채점할 학생을 묶음 글로 — 이미 채점한 학생은 건너뜀. 다시 채점할 칸이 있으면 따로 묶음. `--class 반`이면 그 반만
  finish      채점 합치기 → 단답 대조 → 검사 → 물음 → 확인할_것.pdf → 반별 채점 답안지 PDF → 엑셀 점수표 → 검토 필요 목록
  fix         강사가 고친 것: `--class 반 --teacher 번호,칸,점수,이유` · `--class 반 --rescore 번호,칸` · `--rescore-cell "칸;칸"`(규칙이 바뀐 칸 — 해당 학생 모두 표시)
모든 명령은 다시 돌려도 안전하다(있는 결과는 건너뜀, `--force`로 다시 만든다). 결과는 마지막에 사람이 읽을 몇 줄과 dawoni/*.json.
"""
from __future__ import annotations

import argparse
import json
import re
import os
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

SC = Path(__file__).resolve().parent
BATCH = 11   # 서브에이전트 한 묶음의 학생 수 (10~12)


def find_uv():
    cands = [os.environ.get("UV"), shutil.which("uv")]
    home = Path.home()
    xdg = os.environ.get("XDG_BIN_HOME")
    if xdg:
        cands += [str(Path(xdg) / "uv"), str(Path(xdg) / "uv.exe")]
    cands += [str(home / ".local" / "bin" / "uv"), str(home / ".local" / "bin" / "uv.exe"), str(home / ".cargo" / "bin" / "uv")]
    if os.environ.get("LOCALAPPDATA"):   # winget으로 깐 uv
        cands.append(str(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Links" / "uv.exe"))
    for c in cands:
        if c and Path(c).exists():
            return c
    sys.exit("uv를 찾지 못했습니다 — SKILL.md의 '준비 확인'대로 먼저 설치하세요.")


class Ctx:
    def __init__(self, exam, force=False):
        self.exam = Path(exam).resolve()
        if not self.exam.is_dir():
            sys.exit(f"시험 폴더가 없습니다: {exam}")
        self.d = self.exam / "dawoni"
        self.force = force
        self.uv = find_uv()
        self.n = 0
        self.tag = time.strftime("%m%d-%H%M%S")   # 명령마다 로그 이름을 달리 — 다음 명령이 앞 로그를 덮지 않게
        (self.d / "logs").mkdir(parents=True, exist_ok=True)

    def sh(self, script, *args, check=True):
        self.n += 1
        cmd = [self.uv, "run", "--quiet", str(SC / script), *[str(a) for a in args]]
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        r = subprocess.run(cmd, cwd=self.exam, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        out = (r.stdout or "") + (r.stderr or "")
        (self.d / "logs" / f"{self.tag}_{self.n:03d}_{Path(script).stem}.log").write_text(" ".join(map(str, args)) + "\n\n" + out, encoding="utf-8")
        if r.returncode and check:
            tail = "\n".join(out.strip().splitlines()[-12:])
            sys.exit(f"[{script} 실패]\n{tail}")
        return r.returncode, out.strip()

    def rj(self, rel, default=None):
        p = self.d / rel
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return default

    def wj(self, rel, data):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def rel(p, base):
    try:
        return str(Path(p).relative_to(base))
    except ValueError:
        return str(p)


def pick_classes(ctx, cls):
    """--class(쉼표로 여럿)가 있으면 그 반만, 없으면 모든 반."""
    allc = classes_of(ctx)
    if not cls:
        return allc
    want = [x.strip() for x in cls.split(",") if x.strip()]
    bad = [x for x in want if x not in allc]
    if bad:
        sys.exit(f"그런 반이 없습니다: {', '.join(bad)} (반: {', '.join(allc)})")
    return want


def classes_of(ctx):
    """반 id 목록(엑셀 시트 차례). prepare가 쓴 classes.json(반 id = 명단의 반 이름, 스캔 파일은 따로)을 먼저,
    없으면 2_답안지/의 PDF 이름(명단이 없을 때 — 파일 이름이 반 이름)."""
    cl = [c["id"] if isinstance(c, dict) else c for c in ctx.rj("classes.json", {}).get("classes", [])]
    if cl:
        return cl
    sd = ctx.exam / "2_답안지"
    return sorted(p.stem for p in sd.glob("*.pdf") if not p.name.startswith(".")) if sd.is_dir() else []


def scan_file(ctx, cls):
    for c in ctx.rj("classes.json", {}).get("classes", []):
        if isinstance(c, dict) and c.get("id") == cls and c.get("scan"):
            return c["scan"]
    return f"2_답안지/{cls}.pdf"


SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def sheet_id(name):
    """반 이름 → 반 id(엑셀 시트 이름으로 쓸 수 있게: 31자, 대괄호·콜론·별표·물음표·빗금 빼기)."""
    return SHEET_BAD.sub("_", unicodedata.normalize("NFC", str(name))).strip()[:31] or "반"


def map_classes(ctx, scans, maps):
    """스캔 파일 → 반(명단의 반 이름). 강사·AI가 정한 것(`--map`, 앞서 쓴 classes.json) > 확실·짐작 제안 > 파일 이름.
    → (classes: [{"id", "scans", "scan", "how"}], 보고)"""
    names_rep = {}
    if (ctx.exam / "2_답안지").is_dir():
        ctx.sh("roster.py", "2_답안지", "--suggest-scans", ",".join(scans), "--json", "dawoni/roster/class_map.json", check=False)
        names_rep = ctx.rj("roster/class_map.json", {})
    names = names_rep.get("names", [])
    sug = names_rep.get("suggest", {})
    before = {}
    for c in ctx.rj("classes.json", {}).get("classes", []):
        if isinstance(c, dict):
            for f in c.get("scans", []):
                if (c.get("how") or {}).get(f) == "정함":
                    before[f] = c["name"] if c.get("name") else c["id"]
    by_file = {}
    for f in scans:
        if f in maps:
            by_file[f] = (maps[f], "정함")
        elif f in before:
            by_file[f] = (before[f], "정함")
        elif sug.get(f, {}).get("class"):
            by_file[f] = (sug[f]["class"], sug[f]["confidence"])
        else:
            by_file[f] = (Path(f).stem, "파일 이름" if not names else "모름")
    order = {n: i for i, n in enumerate(names)}
    groups = {}
    for f in scans:
        cid, how = by_file[f]
        g = groups.setdefault(sheet_id(cid), {"id": sheet_id(cid), "name": cid, "scans": [], "how": {}})
        g["scans"].append(f)
        g["how"][f] = how
    classes = sorted(groups.values(), key=lambda g: (order.get(g["name"], len(order)), g["id"]))
    for g in classes:
        g["scans"].sort(key=lambda x: (Path(x).stem.lower(), x))   # "앞" 다음 "앞-2"
        if len(g["scans"]) == 1:
            g["scan"] = f"2_답안지/{g['scans'][0]}"
        else:
            g["scan"] = f"dawoni/scans/{g['id']}.pdf"
            if ctx.force or not (ctx.exam / g["scan"]).exists():
                ctx.sh("merge_scans.py", "-o", g["scan"], *[f"2_답안지/{x}" for x in g["scans"]])
    used = {g["name"] for g in classes}
    report = {"names": names, "suggest": sug, "no_scan": [n for n in names if n not in used],
              "not_in_roster": [g["id"] for g in classes if names and g["name"] not in names]}
    return classes, report


def students_of(ctx, cls):
    d = ctx.d / "students" / cls
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))] if d.exists() else []


# ───────────────────────── prepare ─────────────────────────

def cmd_prepare(a):
    ctx = Ctx(a.folder, a.force)
    t0 = time.time()
    exam = ctx.exam
    sets = []
    for s in a.set:
        sets += ["--set", s]
    _, _ = ctx.sh("classify.py", ".", "-o", "dawoni/classify.json", *(["--apply"] if a.organize else []), *sets)
    cl = ctx.rj("classify.json")
    loose = [f for f in cl["files"] if f["suggest"] in ("시험지", "빈 답안지", "답안지 스캔", "반 명단")
             and f["where"] != {"시험지": "1_시험지", "빈 답안지": "1_시험지", "답안지 스캔": "2_답안지", "반 명단": "2_답안지"}[f["suggest"]]]
    rep = {"moved": cl.get("moved", []), "notes": list(cl.get("notes", [])), "unknown": cl.get("unknown", []), "check": cl.get("check", [])}
    if loose and not a.organize:
        print("폴더 밖에 있거나 자리가 다른 파일이 있습니다 — 강사에게 알리고 `--organize`로 옮기세요(옮기기만 합니다):")
        for f in loose:
            print(f"  {f['name']} → {f['suggest']} ({f['why']})")
        print("(분류가 틀렸으면 `--set 파일이름=분류`)")
        ctx.wj("prepare.json", {"stopped": "organize", "loose": [f["name"] for f in loose], **rep})
        return 0
    cl = ctx.rj("classify.json")   # 옮긴 뒤 다시 (자리 갱신)
    if rep["moved"]:
        _, _ = ctx.sh("classify.py", ".", "-o", "dawoni/classify.json")
        cl = ctx.rj("classify.json")
    files = cl["files"]
    docs = [f for f in files if f["suggest"] == "시험지" and f["where"] == "1_시험지"]
    blanks = [f for f in files if f["suggest"] == "빈 답안지" and f["where"] == "1_시험지"]
    scans = [f for f in files if f["suggest"] == "답안지 스캔" and f["where"] == "2_답안지"]
    problems = []
    if not docs:
        problems.append("시험지(해설 포함)가 없습니다 — `1_시험지/`에 넣어 달라고 하세요")
    if not scans:
        problems.append("답안지 스캔이 없습니다 — `2_답안지/`에 반별 스캔 PDF가 필요합니다")
    # 1. 시험지 읽기 (한글 파일은 hwpx와 hwp가 같이 있으면 hwpx 하나만)
    docs.sort(key=lambda f: (Path(f["name"]).stem, f["ext"] != ".hwpx"))
    seen, picked = set(), []
    for f in docs:
        k = Path(f["name"]).stem.replace("_revision", "")
        if k in seen:
            continue
        seen.add(k)
        picked.append(f)
    doc_out = []
    for i, f in enumerate(picked):
        out = "dawoni/doc/시험지" + ("" if i == 0 else str(i + 1))
        if ctx.force or not (ctx.d / "doc" / Path(out).name / "text.md").exists():
            ctx.sh("read_doc.py", f"1_시험지/{f['name']}", "-o", out)
        meta = ctx.rj(f"doc/{Path(out).name}/meta.json", {})
        doc_out.append({"file": f["name"], "text": f"{out}/text.md", "images": f"{out}/images", "not_marked": meta.get("not_marked", 0), "meta": meta})
    if len(doc_out) > 1:
        problems.append(f"시험지로 보이는 파일이 {len(doc_out)}개({', '.join(d['file'] for d in doc_out)}) — 어느 것이 이 시험의 시험지(해설 포함)인지 강사에게 묻기(다른 시험·과목 파일일 수 있음)")
    # 2. 빈 답안지
    form_dir = None
    if blanks:
        b = blanks[0]
        form_dir = "dawoni/pages/빈답안지"
        if ctx.force or not (ctx.d / "pages" / "빈답안지" / "layout_pages.json").exists():
            ctx.sh("pages.py", f"1_시험지/{b['name']}", "-o", form_dir)
            ctx.sh("layout.py", form_dir)
    # 3. 반마다 쪽 그림·칸·학생
    maps = {}
    for m in a.map:
        if "=" not in m:
            sys.exit(f"--map은 '파일이름=반 이름' 꼴입니다: {m}")
        k, v = m.split("=", 1)
        maps[k.strip()] = v.strip()
    cmap, map_rep = map_classes(ctx, [f["name"] for f in scans], maps)
    ctx.wj("classes.json", {"classes": cmap})
    classes = [g["id"] for g in cmap]
    scan_of = {g["id"]: g["scan"] for g in cmap}
    for c in classes:
        pd = f"dawoni/pages/{c}"
        if ctx.force or not (ctx.d / "pages" / c / "pages.json").exists():
            ctx.sh("pages.py", scan_of[c], "-o", pd)
        if ctx.force or not (ctx.d / "pages" / c / "layout_pages.json").exists():
            ctx.sh("layout.py", pd)
        if ctx.force or not (ctx.d / "pages" / c / "students.json").exists():
            ctx.sh("students.py", f"{pd}/layout_pages.json")
    # 4. 양식 (시험에 한 번)
    lay = ctx.rj("layout.json")
    if classes and (ctx.force or not lay):
        if blanks:
            ctx.sh("template.py", f"{form_dir}/layout_pages.json", "--blank", "-o", "dawoni/layout.json")
        else:
            form_dir = "dawoni/pages/양식"
            ctx.sh("blank_form.py", *[f"dawoni/pages/{c}/layout_pages.json" for c in classes], "-o", form_dir)
            ctx.sh("layout.py", form_dir)
            ctx.sh("template.py", f"{form_dir}/layout_pages.json", "--blank", "-o", "dawoni/layout.json")
        ctx.sh("form_labels.py", form_dir)
        lay = ctx.rj("layout.json")
    elif not form_dir:
        form_dir = "dawoni/pages/빈답안지" if (ctx.d / "pages" / "빈답안지").exists() else "dawoni/pages/양식"
    # 5. 모든 반의 쪽을 양식에 맞춤
    done = set((lay or {}).get("check", {}).keys())
    todo = [c for c in classes if Path(scan_of[c]).name not in done]
    if classes and (ctx.force or todo):
        ctx.sh("template.py", "--form", "dawoni/layout.json", *[f"dawoni/pages/{c}/layout_pages.json" for c in classes], "-o", "dawoni/layout.json")
        lay = ctx.rj("layout.json")
    form_issues = {k: v for k, v in (lay or {}).get("check", {}).items() if v.get("unresolved") or v.get("pages")}
    # 6. 명단
    roster_rep = {}
    tabs = [f for f in files if f["suggest"] == "반 명단" and f["where"] == "2_답안지"]
    if classes and (tabs or (exam / "2_답안지").exists()):
        _, out = ctx.sh("roster.py", "2_답안지", "--classes", ",".join(classes), "-o", "dawoni/roster", "--json", "dawoni/roster/report.json")
        roster_rep = ctx.rj("roster/report.json", {})
    # 7. 이름 모음 그림
    res_classes = []
    for c in classes:
        nd = ctx.d / "ask" / c
        if ctx.force or not list(nd.glob("names_*.jpg")):
            ctx.sh("names_sheet.py", f"dawoni/pages/{c}", "-o", f"dawoni/ask/{c}")
        sj = ctx.rj(f"pages/{c}/students.json", {})
        res_classes.append({
            "id": c, "students": len(sj.get("students", [])),
            "student_issues": sum(1 for s in sj.get("students", []) if s.get("issues")),
            "names_sheets": sorted(rel(p, exam) for p in nd.glob("names_*.jpg")),
            "roster": f"dawoni/roster/{c}.csv" if (ctx.d / "roster" / f"{c}.csv").exists() else None})
    labels = None
    if form_dir and (exam / form_dir / "labels.png").exists():
        labels = f"{form_dir}/labels.png"
    result = {"class_map": cmap, "class_map_report": map_rep, "exam_docs": doc_out, "labels": labels, "form_dir": form_dir, "classes": res_classes, "form_issues": form_issues,
              "roster": roster_rep, "problems": problems, "blank_sheet": blanks[0]["name"] if blanks else None, **rep}
    ctx.wj("prepare.json", result)
    print(f"준비 끝 ({time.time() - t0:.0f}초): 시험지 {len(doc_out)}개, 반 {len(classes)}개·학생 {sum(c['students'] for c in res_classes)}명, "
          + ("빈 답안지로 양식" if blanks else "빈 답안지 없음 — 학생 답안지를 겹쳐 양식을 만듦"))
    print("반 잇기(스캔 파일 → 반 이름): " + ", ".join(f"{f} → {g['name']} ({g['how'][f]})" for g in cmap for f in g["scans"])
          + " — 강사에게 표로 한 번 보이고, `모름`·`짐작`이 틀렸으면 `--map \"파일=반 이름\"`으로 정해 prepare를 다시")
    if map_rep["no_scan"]:
        print("! 명단에는 있는데 스캔이 없는 반: " + ", ".join(map_rep["no_scan"]))
    if map_rep["not_in_roster"]:
        print("! 명단에 없는 반(스캔 파일 이름을 반 이름으로 씀): " + ", ".join(map_rep["not_in_roster"]))
    for p in problems:
        print("! " + p)
    if rep["moved"]:
        print("옮긴 파일: " + ", ".join(f"{m['name']}→{m['to']}" for m in rep["moved"]))
    if rep["unknown"]:
        print("무엇인지 모르는 파일: " + ", ".join(rep["unknown"]))
    if rep["check"]:
        print("그림 파일(명단 사진일 수 있음) — 열어 보고 명단이면 AI가 읽어 CSV로: " + ", ".join(rep["check"]))
    if form_issues:
        print(f"! 양식과 모양이 다른 쪽이 있는 반: {', '.join(form_issues)} — dawoni/prepare.json의 form_issues")
    for c in res_classes:
        if c["student_issues"]:
            print(f"! {c['id']}: 학생 {c['student_issues']}명의 쪽 구성에 문제(표지 없음·답안 쪽 수) — dawoni/pages/{c['id']}/students.json의 issues")
        if not c["roster"]:
            print(f"! {c['id']}: 명단 없음 — 이름 판독이 많이 틀립니다(강사에게 알리기)")
    for x in roster_rep.get("unassigned", []):
        print(f"! 명단: {x['file']} {x.get('sheet') or ''} '{x.get('label') or ''}' {x['rows']}명 — 어느 반(스캔 파일)인지 모름. "
              f"강사에게 묻고 그 반의 dawoni/roster/<반>.csv(번호,이름)로 옮겨 적기")
    for x in roster_rep.get("notes", []):
        print(f"! 명단: {x}")
    if roster_rep.get("photos"):
        print("! 명단 사진은 AI가 읽어야 합니다: " + ", ".join(roster_rep["photos"]))
    print("AI가 볼 것: 시험지 글 " + ", ".join(d["text"] for d in doc_out) + (f" · 칸 머리 그림 {labels}" if labels else "")
          + " · 이름 그림 " + ", ".join(s for c in res_classes for s in c["names_sheets"][:1]) + (" …" if len(res_classes) > 1 else ""))
    return 0


# ───────────────────────── read-prep ─────────────────────────

def cmd_read_prep(a):
    ctx = Ctx(a.folder, a.force)
    lay_form = ctx.rj("prepare.json", {}).get("form_dir") or "dawoni/pages/양식"
    labels = f"{lay_form}/labels.json"
    batches, lines, need_names = [], [], []
    for c in pick_classes(ctx, a.cls):
        pd = f"dawoni/pages/{c}"
        sj = ctx.rj(f"pages/{c}/students.json")
        if not sj:
            lines.append(f"! {c}: 먼저 prepare")
            continue
        names_json = ctx.d / "ask" / c / "names_result.json"
        if not students_of(ctx, c):
            if names_json.exists():
                args = ["init_students.py", ".", "--class", c, "--names", f"dawoni/ask/{c}/names_result.json", "--pages-dir", pd, "--scan-file", scan_file(ctx, c)]
                if (ctx.d / "roster" / f"{c}.csv").exists():
                    args += ["--roster", f"dawoni/roster/{c}.csv"]
                ctx.sh(*args)
            else:
                need_names.append(c)
        todo = []
        for s in sj["students"]:
            n = s["index"]
            tf = ctx.d / "transcripts" / c / f"{n:03d}.json"
            if tf.exists():
                continue
            if not (ctx.d / "views" / c / f"{n:03d}_cells.jpg").exists() or a.force:
                ctx.sh("answer_views.py", pd, "--student", n, "-o", f"dawoni/views/{c}", *(["--labels", labels] if (ctx.exam / labels).exists() else []))
            todo.append(n)
        total = len(sj["students"])
        for i in range(0, len(todo), BATCH):
            batches.append({"class": c, "students": todo[i:i + BATCH], "views": f"dawoni/views/{c}", "out": f"dawoni/transcripts/{c}"})
        lines.append(f"{c}: 학생 {total}명 중 판독 끝 {total - len(todo)}명, 남은 {len(todo)}명")
    ctx.wj("batches/read.json", {"batches": batches})
    print("판독 준비:")
    for l in lines:
        print("  " + l)
    if need_names:
        print(f"! 이름 읽기가 먼저: {', '.join(need_names)} — 이름 그림(dawoni/ask/<반>/names_*.jpg)과 명단으로 names_result.json을 쓰세요")
    print(f"서브에이전트 묶음 {len(batches)}개 (한 묶음 학생 {BATCH}명 이하) → dawoni/batches/read.json")
    return 0


# ───────────────────────── read-check ─────────────────────────

# "정상"의 기준(4·6·7단계 실측 7개 반: 못 읽은 칸 = 글씨가 있는 칸의 1~9%, 빈 칸 = 모든 칸의 7~34%, 이름 미확정 반마다 0~1명,
# 스캔 학생 수 = 명단 ± 몇 명(결시·다른 반 섞임)). 넘으면 나머지 반을 돌리기 전에 강사에게 까닭과 할 일을 말한다.
UNREAD_WARN = 0.15     # 못 읽은 칸 / 글씨가 있는 칸
BLANK_WARN = 0.50      # 빈 칸 / 모든 답안 칸
NAME_OK_MIN = 0.80     # 이름이 확정된 학생 / 학생


def read_check_class(ctx, c):
    if (ctx.d / "transcripts" / c).exists():
        ctx.sh("merge_transcripts.py", ".", "--class", c, "--pages-dir", f"dawoni/pages/{c}", check=False)
    studs = students_of(ctx, c)
    if not studs:
        return None
    n = len(studs)
    done = sum(1 for s in studs if s.get("transcript"))
    conf = sum(1 for s in studs if s.get("name_confirmed"))
    written = unread = blank = 0
    for s in studs:
        for v in (s.get("transcript") or {}).values():
            t = (v.get("text") or "").strip()
            if not t:
                blank += 1
            else:
                written += 1
                unread += "[판독불가]" in t
    roster = ctx.d / "roster" / f"{c}.csv"
    rn = max(0, len(roster.read_text(encoding="utf-8-sig").strip().splitlines()) - 1) if roster.exists() else None
    warn = []
    if done < n:
        warn.append(f"판독이 아직 {n - done}명 남음")
    if written and unread / written > UNREAD_WARN:
        warn.append(f"못 읽은 칸이 {unread / written:.0%} — 스캔이 옅을 수 있음(진하게 다시 스캔)")
    if blank + written and blank / (blank + written) > BLANK_WARN:
        warn.append(f"빈 칸이 {blank / (blank + written):.0%} — 칸이 어긋났거나 스캔이 옅을 수 있음(그림 한두 장을 열어 볼 것)")
    if n and conf / n < NAME_OK_MIN:
        warn.append(f"이름이 {n}명 중 {conf}명만 맞음 — 스캔 파일을 다른 반 명단에 이었을 수 있음")
    if rn is not None and (n < rn * 0.7 or n > rn + 3):
        warn.append(f"스캔 학생 {n}명 · 명단 {rn}명 — 차이가 큼(쪽이 빠졌거나 다른 반 파일일 수 있음)")
    pi = ctx.rj("prepare.json", {}).get("form_issues", {})
    scans = next((x.get("scans", []) for x in ctx.rj("classes.json", {}).get("classes", []) if isinstance(x, dict) and x.get("id") == c), [])
    if any(k == c or k in scans or Path(k).stem == c for k in pi):
        warn.append("양식과 모양이 다른 쪽이 있음(prepare.json의 form_issues)")
    return {"class": c, "students": n, "read": done, "names_confirmed": conf, "roster": rn, "written": written, "unread": unread,
            "blank": blank, "warn": warn}


def cmd_read_check(a):
    ctx = Ctx(a.folder, a.force)
    out = []
    for c in pick_classes(ctx, a.cls):
        r = read_check_class(ctx, c)
        if r is None:
            print(f"{c}: 학생 파일이 없습니다(이름 읽기·read-prep이 먼저)")
            continue
        out.append(r)
        print(f"{c}: 학생 {r['students']}명(명단 {r['roster'] if r['roster'] is not None else '없음'}) · 판독 {r['read']}명 · 이름 확정 {r['names_confirmed']}명 · "
              f"못 읽은 칸 {r['unread']}/{r['written']}({r['unread'] / max(r['written'], 1):.0%}) · 빈 칸 {r['blank']}")
        print("  " + ("정상" if not r["warn"] else "주의: " + " / ".join(r["warn"])))
    ctx.wj("read_check.json", {"classes": out})
    return 0


# ───────────────────────── grade-prep ─────────────────────────

def cmd_grade_prep(a):
    ctx = Ctx(a.folder, a.force)
    batches, lines = [], []
    for c in pick_classes(ctx, a.cls):
        if (ctx.d / "transcripts" / c).exists():
            ctx.sh("merge_transcripts.py", ".", "--class", c, "--pages-dir", f"dawoni/pages/{c}")
        studs = students_of(ctx, c)
        if not studs:
            lines.append(f"! {c}: 학생 파일이 없습니다(이름 읽기·판독이 먼저)")
            continue
        exam = ctx.rj("exam.json", {})
        cells = [x["id"] for it in exam.get("items", []) for x in it.get("cells", [])]
        todo, resc = [], []
        for s in studs:
            if s.get("status") == "absent":
                continue
            cs = s.get("cells") or {}
            if any(cs.get(k, {}).get("rescore") for k in cs):
                resc.append(s["no"])
            if s.get("status") != "graded" or not all(k in cs for k in cells):
                if s.get("transcript"):
                    todo.append(s["no"])
        gd = ctx.d / "grade_in" / c
        for i in range(0, len(todo), BATCH):
            ids = todo[i:i + BATCH]
            name = f"b{i // BATCH + 1:02d}"
            ctx.sh("grade_pack.py", ".", "--class", c, "--students", ",".join(map(str, ids)), "-o", f"dawoni/grade_in/{c}/{name}.md")
            batches.append({"class": c, "students": ids, "pack": f"dawoni/grade_in/{c}/{name}.md", "out": f"dawoni/grades/{c}/{name}.json"})
        if resc:
            stamp = f"r{int(time.time()) % 100000}"
            ctx.sh("grade_pack.py", ".", "--class", c, "--students", ",".join(map(str, resc)), "--only-needed", "-o", f"dawoni/grade_in/{c}/{stamp}.md")
            batches.append({"class": c, "students": resc, "pack": f"dawoni/grade_in/{c}/{stamp}.md", "out": f"dawoni/grades/{c}/{stamp}.json", "rescore": True})
        lines.append(f"{c}: 학생 {len(studs)}명 중 채점 끝 {sum(1 for s in studs if s.get('status') == 'graded')}명, 이번에 맡길 {len(todo)}명" + (f" + 다시 채점 {len(resc)}명" if resc else ""))
    ctx.wj("batches/grade.json", {"batches": batches})
    print("채점 준비:")
    for l in lines:
        print("  " + l)
    print(f"서브에이전트 묶음 {len(batches)}개 → dawoni/batches/grade.json")
    return 0


# ───────────────────────── finish ─────────────────────────

def review_list(ctx):
    from_names = {}
    exam = ctx.rj("exam.json", {})
    for it in exam.get("items", []):
        for c in it.get("cells", []):
            label = str(c.get("label") or c["id"]).replace("\n", " ").strip()
            if label.startswith(str(it.get("id")) + "-"):
                label = label[len(str(it.get("id"))) + 1:]
            from_names[c["id"]] = f"{it.get('name') or str(it.get('id')) + '번'} {label}".strip()
    items = []
    for c in classes_of(ctx):
        for s in students_of(ctx, c):
            who = s.get("name") or f"{s.get('no')}번"
            nm = "" if s.get("name_confirmed", True) else " (이름 확인 필요)"
            for cid, v in (s.get("cells") or {}).items():
                if v.get("review"):
                    items.append({"class": c, "no": s.get("no"), "name": who, "cell": cid, "cell_name": from_names.get(cid, cid),
                                  "score": v.get("score"), "reason": v.get("review_reason", ""), "line": f"{c} {who}{nm} {from_names.get(cid, cid)}: {v.get('review_reason', '')} (지금 {v.get('score')}점)"})
    return items


def cmd_finish(a):
    ctx = Ctx(a.folder, a.force)
    t0 = time.time()
    exam = ctx.exam
    classes = classes_of(ctx)
    for c in classes:
        if (ctx.d / "grades" / c).exists():
            ctx.sh("merge_grades.py", ".", "--class", c)
    if (ctx.d / "cases.json").exists():
        ctx.sh("cases.py", ".", "--apply")
    ctx.sh("answer_check.py", ".")
    rc, out = ctx.sh("check.py", ".", check=False)
    # 첫 반 뒤의 중간 초안(SKILL.md 4단계): 다른 반이 아직 판독만 끝났으면 채점이 끝난 반만 만든다.
    errs = [l for l in out.splitlines() if l.startswith("오류")]
    waiting = [c for c in classes if any(s.get("status") == "read" for s in students_of(ctx, c))]
    ready = [c for c in classes if c not in waiting]
    partial = bool(rc and errs and ready and all("채점 전" in l for l in errs))
    if rc and not partial:
        print("검사에서 막혔습니다 — 아직 채점이 끝나지 않은 학생이 있거나 점수에 문제가 있습니다:")
        print("\n".join(out.splitlines()[:14]))
        return 1
    if partial:
        classes = ready
    ctx.sh("make_asks.py", ".")
    ask = ctx.rj("ask.json", {"items": []})
    open_asks = [i for i in ask.get("items", []) if i.get("answer") in (None, "")]
    sheet = exam / "확인할_것.pdf"
    if open_asks:
        ctx.sh("ask_sheet.py", "dawoni/ask.json", "-o", "확인할_것.pdf")
    elif sheet.exists():
        sheet.unlink()   # 물을 것이 다 풀렸다 — 옛 장을 남기지 않는다
    outdir = exam / "채점 답안지"
    outdir.mkdir(exist_ok=True)
    for c in classes:
        ctx.sh("marked_pdf.py", ".", "--class", c, "-o", f"채점 답안지/{c}_채점답안지.pdf")
    if not partial:
        ctx.sh("scores_xlsx.py", ".", "-o", f"{exam.name}.xlsx")
    items = [x for x in review_list(ctx) if x["class"] in classes]
    ctx.wj("review.json", {"items": items})
    lines = ["# 검토 필요 (강사가 읽을 말)", ""] + [f"{i}. {x['line']}" for i, x in enumerate(items, 1)]
    (ctx.d / "검토필요.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    nstud = sum(len(students_of(ctx, c)) for c in classes)
    unnamed = [f"{c} {s.get('name') or s.get('no')}" for c in classes for s in students_of(ctx, c) if s.get("name_confirmed") is False]
    faint = []   # 읽기 문제가 학생의 절반 넘게 — 스캔이 옅을 수 있다(2026-12-03 사용자)
    for c in classes:
        studs = [s for s in students_of(ctx, c) if s.get("status") != "absent"]
        bad = sum(1 for s in studs if any("[판독불가]" in str(v.get("text", "")) for v in (s.get("transcript") or {}).values())
                  or any(v.get("review") and any(k in str(v.get("review_reason", "")) for k in ("판독", "읽기에 따라", "그림과 판독문"))
                         for v in (s.get("cells") or {}).values()))
        if len(studs) >= 4 and bad * 2 > len(studs):
            faint.append(f"{c}({len(studs)}명 중 {bad}명)")
    print(f"마무리 끝 ({time.time() - t0:.0f}초): 반 {len(classes)}개·학생 {nstud}명")
    if faint:
        print("  ! 못 읽은 글씨가 학생의 절반 넘게 있는 반: " + ", ".join(faint)
              + " — 강사에게 '스캔이 옅은 것 같습니다. 진하게 다시 스캔하면 나아집니다'라고 알리기")
    if partial:
        print(f"  채점이 끝난 반만 만들었습니다: {', '.join(classes)} · 아직 채점 전: {', '.join(waiting)} — 점수표는 모든 반이 끝난 뒤")
    print(f"  채점 답안지 PDF: 채점 답안지/ ({len(classes)}개)" + ("" if partial else f" · 점수표: {exam.name}.xlsx") + (" · 확인할_것.pdf" if open_asks else ""))
    if items or open_asks or unnamed or partial:
        print(f"  ! 초안입니다 — 검토 필요 칸 {len(items)}개, 강사에게 물을 것 {len(open_asks)}개, 이름 확인이 안 된 학생 {len(unnamed)}명. "
              "점수 뒤 `?`·표지의 `(이름 확인)`이 찍혀 있어 학생에게 그대로 주면 안 됩니다.")
        if unnamed:
            print("  이름 확인 안 됨: " + ", ".join(unnamed) + " — 강사의 답으로 학생 파일의 name·no·name_confirmed를 고치고 다시 finish")
        print("  목록: dawoni/검토필요.md")
    else:
        print("  검토 필요 없음 — 최종본입니다.")
    return 0


# ───────────────────────── status ─────────────────────────

def cmd_status(a):
    ctx = Ctx(a.folder)
    exam = ctx.exam
    st = {"exam": exam.name}
    inp = {"시험지": [], "빈 답안지": None, "답안지 스캔": [], "명단": []}
    t = exam / "1_시험지"
    s2 = exam / "2_답안지"
    if t.is_dir():
        inp["시험지"] = sorted(p.name for p in t.iterdir() if p.suffix.lower() in (".hwp", ".hwpx", ".docx", ".doc", ".pdf") and p.name not in ())
    if s2.is_dir():
        inp["답안지 스캔"] = sorted(p.name for p in s2.glob("*.pdf"))
        inp["명단"] = sorted(p.name for p in s2.iterdir() if p.suffix.lower() in (".xlsx", ".csv", ".xlsm", ".jpg", ".jpeg", ".png"))
    loose = [p.name for p in exam.iterdir() if p.is_file() and p.suffix.lower() in (".hwp", ".hwpx", ".docx", ".pdf", ".xlsx", ".csv", ".jpg", ".png") and p.name not in ("확인할_것.pdf", f"{exam.name}.xlsx")]
    st["inputs"] = {**inp, "folder_ok": t.is_dir() and s2.is_dir(), "loose": loose}
    prep = ctx.rj("prepare.json", {})
    stages = {"준비": bool(prep) and not prep.get("stopped"),
              "시험지 읽음": (ctx.d / "doc" / "시험지" / "text.md").exists(),
              "exam.json": (ctx.d / "exam.json").exists(), "루브릭": (ctx.d / "rubric.json").exists(), "양식": (ctx.d / "layout.json").exists()}
    st["stages"] = stages
    cls = []
    for c in classes_of(ctx):
        sj = ctx.rj(f"pages/{c}/students.json", {}).get("students", [])
        studs = students_of(ctx, c)
        tr = list((ctx.d / "transcripts" / c).glob("*.json")) if (ctx.d / "transcripts" / c).exists() else []
        read = sum(1 for s in studs if s.get("transcript")) if studs else len(tr)
        graded = sum(1 for s in studs if s.get("status") == "graded")
        revs = sum(1 for s in studs for v in (s.get("cells") or {}).values() if v.get("review"))
        unconf = sum(1 for s in studs if not s.get("name_confirmed", True))
        cls.append({"id": c, "scan_students": len(sj), "names_read": (ctx.d / "ask" / c / "names_result.json").exists(), "student_files": len(studs),
                    "read": max(read, len(tr)), "graded": graded, "review_cells": revs, "name_unconfirmed": unconf,
                    "roster": (ctx.d / "roster" / f"{c}.csv").exists()})
    st["classes"] = cls
    ask = ctx.rj("ask.json", {"items": []}).get("items", [])
    st["asks_open"] = sum(1 for i in ask if i.get("answer") in (None, ""))
    st["outputs"] = {"xlsx": (exam / f"{exam.name}.xlsx").exists(), "pdfs": sorted(p.name for p in (exam / "채점 답안지").glob("*.pdf")) if (exam / "채점 답안지").is_dir() else [],
                     "ask_sheet": (exam / "확인할_것.pdf").exists()}
    # 다음에 할 일
    nxt = None
    if not st["inputs"]["folder_ok"] or loose:
        nxt = "폴더 정리: prepare(필요하면 --organize)"
    elif not stages["준비"]:
        nxt = "prepare"
    elif not stages["루브릭"]:
        nxt = "루브릭 만들기(rubric.md)"
    elif any(not c["names_read"] for c in cls):
        nxt = "이름 읽기(transcribe.md 2절)"
    elif any(c["read"] < c["scan_students"] for c in cls):
        nxt = "read-prep → 판독 서브에이전트"
    elif any(c["graded"] < c["student_files"] or c["student_files"] < c["scan_students"] for c in cls):
        nxt = "grade-prep → 채점 서브에이전트"
    elif not st["outputs"]["xlsx"] or not st["outputs"]["pdfs"]:
        nxt = "finish"
    elif st["asks_open"]:
        nxt = f"확인할_것의 물음 {st['asks_open']}개를 강사에게 묻고 답을 ask.json에 적은 뒤 finish"
    elif any(c["review_cells"] or c["name_unconfirmed"] for c in cls):
        nxt = "초안 — 검토 필요 칸·이름 확인을 강사에게 묻고(dawoni/검토필요.md) 답대로 fix → finish"
    else:
        nxt = "끝 — 최종본. 고칠 것이 있으면 fix"
    st["next"] = nxt
    # 나머지 반을 한꺼번에 시작하기 전 사용량 안내(8단계): 반이 셋 이상이면 첫 반(채점이 끝난 반 중 첫째, 없으면 첫째)의 몇 배인지
    if len(cls) >= 3:
        first = next((c for c in cls if c["graded"]), cls[0])
        rest = [c for c in cls if c is not first and c["graded"] < c["scan_students"]]
        base = first["graded"] or first["scan_students"] or 1
        rest_n = sum(c["scan_students"] for c in rest)
        if rest:
            st["usage"] = {"first_class": first["id"], "first_students": base, "rest_classes": len(rest), "rest_students": rest_n, "times": round(rest_n / base, 1)}
    ctx.wj("status.json", st)
    print(f"시험 '{exam.name}': 입력 — 시험지 {len(inp['시험지'])}개, 답안지 스캔 {len(inp['답안지 스캔'])}개, 명단 {len(inp['명단'])}개"
          + (f", 폴더 밖 파일 {len(loose)}개" if loose else ""))
    print("  단계: " + " · ".join(f"{k} {'O' if v else 'X'}" for k, v in stages.items()))
    for c in cls:
        print(f"  {c['id']}: 스캔 {c['scan_students']}명 · 판독 {c['read']} · 채점 {c['graded']} · 검토 칸 {c['review_cells']}"
              + (f" · 이름 미확정 {c['name_unconfirmed']}" if c["name_unconfirmed"] else "") + ("" if c["roster"] else " · 명단 없음"))
    print(f"  물을 것 {st['asks_open']}개 · 결과: 점수표 {'있음' if st['outputs']['xlsx'] else '없음'}, 채점 답안지 PDF {len(st['outputs']['pdfs'])}개")
    print(f"  다음: {nxt}")
    if st.get("usage"):
        u = st["usage"]
        print(f"  사용량 안내: 첫 반({u['first_class']}) 학생 {u['first_students']}명, 남은 {u['rest_classes']}개 반 학생 {u['rest_students']}명 → 나머지를 한꺼번에 하면 첫 반의 약 {u['times']:g}배가 듭니다(SKILL.md 4절의 말을 시작 전에 한 번)")
    return 0


# ───────────────────────── fix ─────────────────────────

def preview(ctx, full):
    """다시 채점한 점수(grades/<반>/*.json 중 아직 합치지 않은 것)를 지금 점수와 대어 바뀔 것만 센다. 합치지 않는다."""
    total, lines = 0, []
    for cls in classes_of(ctx):
        gdir = ctx.d / "grades" / cls
        if not gdir.exists():
            continue
        studs = {s.get("no"): s for s in students_of(ctx, cls)}
        files = {s.get("no"): ctx.d / "students" / cls / f"{s.get('no'):02d}.json" for s in studs.values()}
        def newest_of(d):
            out = {}
            for g in sorted(d.glob("*.json"), key=lambda q: q.stat().st_mtime) if d.exists() else []:
                for it in json.loads(g.read_text(encoding="utf-8")).get("items", []):
                    out[(it.get("student"), it.get("cell"))] = (it, g.stat().st_mtime)
            return out
        newest = newest_of(gdir)
        moves = {}
        for (no, cid), (it, mt) in newest.items():
            s = studs.get(no)
            c = ((s or {}).get("cells") or {}).get(cid) or {}
            if not c.get("rescore") or no not in files or mt <= files[no].stat().st_mtime:
                continue
            new = it.get("score")
            if new == c.get("score"):
                continue
            key = (cid, c.get("score"), new)
            moves.setdefault(key, []).append(s.get("name") or f"{no}번")
            total += 1
        for (cid, old, new), who in sorted(moves.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), str(kv[0][2]))):
            lines.append(f"  {cls} {cid}: {old}점 → {new}점 {len(who)}명 ({', '.join(map(str, who[:6]))}{' …' if len(who) > 6 else ''})")
    print(f"다시 채점으로 바뀔 점수 {total}칸 (아직 합치지 않음):")
    print("\n".join(lines) if lines else "  없음")
    print("강사에게 '이 기준이면 ○명이 ○점에서 ○점으로 바뀝니다 — 맞습니까?'로 보이고, 맞으면 finish. 아니면 규칙을 좁히고 그 묶음의 결과 파일을 지운 뒤 grade-prep부터")
    return 0


def cmd_cases(a):
    """유형 목록(dawoni/cases.json)을 모으고 같은 유형의 점수를 맞춘다. 강사에게 알릴 표를 출력한다. 첫 반 채점·합치기 뒤에."""
    ctx = Ctx(a.folder)
    for c in classes_of(ctx):
        if (ctx.d / "grades" / c).exists():
            ctx.sh("merge_grades.py", ".", "--class", c)
    _, out = ctx.sh("cases.py", ".")
    print(out)
    print("강사에게 묻지 않고 알린다: 문항별 표 '유형 · 준 점수/배점 · 몇 칸'. 뒤집을 것이 있다고 하면 `fix . --case \"칸;유형;점수\"`")
    return 0


RESERVE = 10.0   # 한도의 10%는 남겨 둔다(결과물 만들기·고치기·어림 오차)


def usage_plan(cost_per_student, left, rest, reserve=RESERVE):
    """나머지 반(순서대로 [(반, 학생 수)])을 한도 안에서 몇 개 할 수 있나. 계산은 여기서 — AI가 하지 않는다.
    → {"fit": 한도 안에 드는 반 수, "fit_classes": [...], "fit_cost": 그 합(%), "all_cost": 전부(%), "one_cost": 첫 나머지 반 하나(%)}"""
    budget = max(left - reserve, 0.0)
    fit, used = [], 0.0
    for c, n in rest:
        cost = cost_per_student * n
        if used + cost > budget + 1e-9:
            break
        fit.append(c)
        used += cost
    return {"fit": len(fit), "fit_classes": fit, "fit_cost": round(used, 1), "budget": round(budget, 1),
            "all_cost": round(sum(cost_per_student * n for _, n in rest), 1),
            "one_cost": round(cost_per_student * rest[0][1], 1) if rest else 0.0}


def cmd_usage(a):
    """나머지 반을 한꺼번에 시작하기 전에: 5시간 사용량으로 한 번에 몇 반까지 할 수 있나(SKILL.md 4절).
    --used-now 지금 5시간 사용량 %(강사가 읽어 준 값) · --first-used 첫 반이 쓴 %p(첫 반 시작 전·후 차이). 없으면 학생 수 비례 어림만."""
    ctx = Ctx(a.folder)
    cls = []
    for c in classes_of(ctx):
        studs = students_of(ctx, c)
        sj = ctx.rj(f"pages/{c}/students.json", {}).get("students", [])
        cls.append({"id": c, "n": len(sj) or len(studs), "graded": sum(1 for s in studs if s.get("status") == "graded")})
    first = next((c for c in cls if c["graded"]), None)
    if first is None:
        print("아직 채점이 끝난 반이 없습니다 — 첫 반을 마친 뒤에 돌립니다")
        return 0
    rest = [(c["id"], c["n"]) for c in cls if c is not first and c["graded"] < c["n"]]
    if not rest:
        print("남은 반이 없습니다 — 사용량을 물을 필요가 없습니다")
        return 0
    base = first["graded"] or first["n"] or 1
    out = {"first_class": first["id"], "first_students": base, "rest": [{"class": c, "students": n} for c, n in rest],
           "times": round(sum(n for _, n in rest) / base, 1)}
    print(f"첫 반 {base}명, 남은 {len(rest)}개 반 {sum(n for _, n in rest)}명 → 첫 반의 약 {out['times']:g}배")
    if a.first_used is None:
        print("  첫 반이 쓴 사용량(%p)을 모르면 배수 어림만 말한다 — 강사가 시작 전·후의 5시간 사용량을 알려 주면 `--first-used <쓴 %p> --used-now <지금 %>`로 다시 돌린다(되풀이해 묻지 않는다)")
    elif a.used_now is None:
        print("  --used-now(지금 5시간 사용량 %)가 필요합니다")
    else:
        per = a.first_used / base
        left = 100.0 - a.used_now
        out.update(usage_plan(per, left, rest))
        out.update({"first_used": a.first_used, "used_now": a.used_now, "left": round(left, 1)})
        print(f"  첫 반이 쓴 약 {a.first_used:g}%p(한 명 약 {per:.2f}%p), 지금 남은 약 {left:g}% (한도의 {RESERVE:g}%는 남겨 둠)")
        print(f"  권장: {out['fit']}개 반 먼저 {out['fit_classes']} — 남은 사용량의 약 {out['fit_cost']}%p")
        print(f"  전부: 약 {out['all_cost']}%p{' — 모자라면 중간에 끊길 수 있음(이어서 해 줘로 이어 하기)' if out['all_cost'] > out['budget'] else ''} · 한 반만: 약 {out['one_cost']}%p")
    ctx.wj("usage.json", out)
    return 0


def cmd_fix(a):
    ctx = Ctx(a.folder)
    if a.case:
        _, out = ctx.sh("cases.py", ".", "--set", a.case, *(["--dry"] if a.preview else []))
        print(out)
        return 0
    if (a.teacher or a.rescore) and not a.cls:
        sys.exit("--class 반 이 필요합니다")
    exam = ctx.rj("exam.json", {})
    full = {c["id"]: c["points"] for it in exam.get("items", []) for c in it.get("cells", [])}
    for spec in [x for x in (a.teacher, a.rescore) if x]:
        p = [x.strip() for x in spec.split(",", 4)]
        if len(p) < 2 or not p[0].isdigit():
            sys.exit(f"모양이 틀렸습니다: '{spec}' — 번호,칸 id(,점수,이유)")
        if p[1] not in full:
            sys.exit(f"그런 칸이 없습니다: {p[1]} (칸 id는 dawoni/exam.json)")
        if not (ctx.d / "students" / a.cls / f"{int(p[0]):02d}.json").exists():
            sys.exit(f"{a.cls}에 {p[0]}번 학생 파일이 없습니다 (dawoni/students/{a.cls}/ — 학생 파일의 이름으로 번호를 찾으세요)")
    if a.accept_rest:
        for cls in ([a.cls] if a.cls else classes_of(ctx)):
            _, out = ctx.sh("merge_grades.py", ".", "--class", cls, "--accept-rest")
            print(out.splitlines()[-1] if out else f"{cls}: 확정")
    if a.teacher:
        _, out = ctx.sh("merge_grades.py", ".", "--class", a.cls, "--teacher", a.teacher)
        print(out.splitlines()[-1] if out else "고침")
    if a.rescore:
        _, out = ctx.sh("merge_grades.py", ".", "--class", a.cls, "--rescore", a.rescore)
        print(out.splitlines()[-1] if out else "표시")
    if a.rescore_cell:
        # 규칙이 바뀐 칸: 만점이 아닌 학생(강사가 정한 칸·빈 칸은 빼고)의 그 칸만 다시 채점하도록 표시한다
        sys.path.insert(0, str(SC))
        from grade_pack import answer_ids, classify, layout_answer_ids, student_views
        lids = layout_answer_ids(ctx.exam)
        cmap = {c["id"]: c for it in exam.get("items", []) for c in it.get("cells", [])}
        n, studs, skipped = 0, set(), 0
        for cid in [x.strip() for x in a.rescore_cell.split(";") if x.strip()]:
          if cid not in full:
            sys.exit(f"그런 칸이 없습니다: {cid} (칸 id는 dawoni/exam.json)")
          for cls in ([a.cls] if a.cls else classes_of(ctx)):
            for p in sorted((ctx.d / "students" / cls).glob("*.json")):
                st = json.loads(p.read_text(encoding="utf-8"))
                c = (st.get("cells") or {}).get(cid)
                if not c or c.get("by") == "강사" or c.get("score") is None or c["score"] >= full[cid]:
                    continue
                if classify(ctx.exam, cls, st, cid, answer_ids(cmap[cid], lids), student_views(ctx.exam, cls, st)) == "blank":
                    skipped += 1   # 빈 칸은 어떤 규칙에도 0점 — 다시 채점하지 않는다
                    continue
                c["rescore"] = True
                p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
                n += 1
                studs.add((cls, st.get("no")))
        print(f"{a.rescore_cell}: 다시 채점할 칸 {n}개(학생 {len(studs)}명) 표시 — 만점·강사가 정한 칸·빈 칸({skipped}개)은 뺌")
        print("다시 채점한 뒤 finish 전에 `fix . --preview`로 바뀔 점수를 세어 강사에게 확인받는다")
    if a.preview:
        return preview(ctx, full)
    print("그 뒤: 다시 채점이 필요하면 grade-prep → 서브에이전트, 마지막에 finish")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["status", "prepare", "read-prep", "read-check", "grade-prep", "cases", "usage", "finish", "fix"])
    ap.add_argument("folder", help="시험 폴더(<시험명>/ — 안에 1_시험지·2_답안지가 있다)")
    ap.add_argument("--force", action="store_true", help="있는 결과도 다시 만든다")
    ap.add_argument("--organize", action="store_true", help="prepare: 폴더 밖의 파일을 옮긴다")
    ap.add_argument("--set", action="append", default=[], help="prepare: 파일이름=분류")
    ap.add_argument("--map", action="append", default=[], help="prepare: 스캔 파일이름=반 이름 (명단의 반 이름으로 잇기를 정함)")
    ap.add_argument("--used-now", type=float, help="usage: 지금 5시간 사용량 퍼센트(강사가 읽어 준 값)")
    ap.add_argument("--first-used", type=float, help="usage: 첫 반이 쓴 사용량 퍼센트포인트")
    ap.add_argument("--class", dest="cls")
    ap.add_argument("--teacher")
    ap.add_argument("--rescore")
    ap.add_argument("--accept-rest", action="store_true", help="fix: 검토 필요로 남은 칸을 모두 지금 점수 그대로 확정(--class 없으면 모든 반)")
    ap.add_argument("--case", help='fix: 유형의 점수를 강사가 정한다 — "칸;유형;점수" (그 유형의 모든 칸이 바뀐다. --preview를 같이 주면 세기만)')
    ap.add_argument("--preview", action="store_true", help="fix: 다시 채점한 점수를 합치기 전에 바뀔 것만 센다")
    ap.add_argument("--rescore-cell", help="fix: 규칙이 바뀐 칸 — 그 칸이 만점이 아닌 학생(강사가 정한 칸 제외)을 다시 채점하도록 표시")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    fn = {"status": cmd_status, "prepare": cmd_prepare, "read-prep": cmd_read_prep, "read-check": cmd_read_check, "grade-prep": cmd_grade_prep, "cases": cmd_cases, "usage": cmd_usage, "finish": cmd_finish, "fix": cmd_fix}[a.command]
    sys.exit(fn(a))


if __name__ == "__main__":
    main()

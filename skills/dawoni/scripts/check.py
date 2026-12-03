# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""작업 폴더의 상태 파일 검사. AI 없음. 모양은 references/state.md.

사용: uv run check.py <작업 폴더> [--rubric | --transcript] [-o 결과.json]
 - --transcript: 판독 단계 — layout.json의 칸 id, 학생 파일의 transcript·이름(no ≥ 1 정수), ask.json 모양. 점수·exam.json은 보지 않는다.
 - --rubric: exam.json과 rubric.json만 본다(학생·반이 아직 없는 3단계). 없이 돌리면 학생까지 모두.
 - 오류(error)가 있으면 사람이 읽을 말로 내고 종료 코드 1. 경고(warning)는 알리기만 한다.
 - marked_pdf.py·scores_xlsx.py가 시작할 때 이것을 돌린다.
검사: 모르는 칸 ID, 배점 초과·음수, 점수 누락, 같은 반 같은 번호, 문항·칸 ID 중복, exam.json 배점 합, 시트 이름.
 rubric.json이 있으면: 칸 ID(없는 칸·루브릭 없는 칸), 빈 기준, 기준 점수 합 = 칸 배점, 기준 ID 중복, 답 없음, 강사 답 없는 물음.
"""
from __future__ import annotations

import argparse
import re
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from state_lib import (SHEET_BAD, dawoni_dir, is_absent, load_classes, load_exam, load_students, num,  # noqa: E402
                       read_json, write_json)

MAX_REASON = 30   # 빨간 글씨 이유는 짧은 말(20자 안팎). 이보다 길면 경고


def check_exam(work, errors, warnings):
    p = dawoni_dir(work) / "exam.json"
    if not p.exists():
        errors.append(f"exam.json이 없습니다: {p}")
        return None
    try:
        exam = load_exam(work)
    except Exception as e:  # noqa: BLE001 — 사람이 메모장으로 고치다 깨진 JSON
        errors.append(f"exam.json을 읽지 못했습니다: {e}")
        return None
    if not exam.get("items"):
        errors.append("exam.json에 문항(items)이 없습니다.")
        return None
    seen_item, seen_cell, seen_band = set(), set(), set()
    for it in exam["items"]:
        if it.get("id") in seen_item:
            errors.append(f"exam.json: 문항 ID '{it.get('id')}'가 두 번 나옵니다.")
        seen_item.add(it.get("id"))
        if not it.get("cells"):
            errors.append(f"exam.json: 문항 '{it.get('id')}'에 채점 칸이 없습니다.")
        for c in it.get("cells", []):
            cid = c.get("id")
            if not cid:
                errors.append(f"exam.json: 문항 '{it.get('id')}'에 ID 없는 칸이 있습니다.")
                continue
            if cid in seen_cell:
                errors.append(f"exam.json: 칸 ID '{cid}'가 두 번 나옵니다.")
            seen_cell.add(cid)
            pts = num(c.get("points"))
            if pts is None or pts <= 0:
                errors.append(f"exam.json: 칸 '{cid}'의 배점(points)이 0보다 큰 숫자가 아닙니다.")
            band = c.get("band")
            if band:
                if band in seen_band:
                    errors.append(f"exam.json: 점수 칸 band '{band}'가 두 칸에 걸려 있습니다.")
                seen_band.add(band)
            else:
                warnings.append(f"exam.json: 칸 '{cid}'에 band가 없어 채점 답안지 PDF에 점수를 쓰지 못합니다.")
    s = sum(num(c.get("points")) or 0 for c in exam["cells"])
    if num(exam.get("total")) is not None and exam["total"] != s:
        errors.append(f"exam.json: total({exam['total']})이 칸 배점의 합({s})과 다릅니다.")
    if not exam.get("title"):
        warnings.append("exam.json에 title(시험 제목)이 없습니다. 엑셀 첫 줄에 쓸 말입니다.")
    return exam


def check_rubric(work, exam, errors, warnings):
    """rubric.json 검사 — 파일이 있을 때만. 모양은 references/state.md. → (칸 수, 물음 수, 답 없는 물음 수) 또는 None."""
    p = dawoni_dir(work) / "rubric.json"
    if not p.exists():
        return None
    try:
        rub = read_json(p)
    except Exception as e:  # noqa: BLE001
        errors.append(f"rubric.json을 읽지 못했습니다: {e}")
        return None
    cells = rub.get("cells")
    if not isinstance(cells, dict) or not cells:
        errors.append("rubric.json에 cells(칸별 기준)가 없습니다.")
        return None
    exam_cells = {c["id"]: c for c in exam["cells"]} if exam else {}
    for cid in cells:
        if exam and cid not in exam_cells:
            errors.append(f"rubric.json: 모르는 칸 ID '{cid}' (exam.json에 없음).")
    for cid, cdef in exam_cells.items():
        if cid not in cells:
            errors.append(f"rubric.json: 칸 '{cid}'의 기준이 없습니다.")
    for cid, r in cells.items():
        if not isinstance(r, dict):
            errors.append(f"rubric.json: 칸 '{cid}'의 내용이 {{…}} 모양이 아닙니다.")
            continue
        crit = r.get("criteria")
        if not isinstance(crit, list) or not crit:
            errors.append(f"rubric.json: 칸 '{cid}'에 기준(criteria)이 없습니다.")
            continue
        if not all(isinstance(k, dict) for k in crit):
            errors.append(f"rubric.json: 칸 '{cid}'의 기준(criteria)은 {{…}}의 목록이어야 합니다.")
            continue
        seen, tot = set(), 0
        for k in crit:
            kid = k.get("id")
            where = f"rubric.json: 칸 '{cid}' 기준 '{kid}'"
            if not kid:
                errors.append(f"rubric.json: 칸 '{cid}'에 ID 없는 기준이 있습니다.")
            elif kid in seen:
                errors.append(f"{where}가 두 번 나옵니다.")
            seen.add(kid)
            pts = num(k.get("points"))
            if pts is None or pts <= 0:
                errors.append(f"{where}의 점수(points)가 0보다 큰 숫자가 아닙니다.")
            else:
                tot += pts
                if pts * 2 != int(pts * 2):
                    warnings.append(f"{where}의 점수 {pts}가 0.5 단위가 아닙니다.")
            for lv in k.get("levels") or []:
                lp = num(lv.get("points"))
                if lp is None or lp < 0 or (pts is not None and lp > pts) or not str(lv.get("desc") or "").strip():
                    errors.append(f"{where}의 단계(levels)가 잘못됐습니다 — 점수는 0~{pts}, 설명이 있어야 합니다.")
            if not str(k.get("desc") or "").strip():
                errors.append(f"{where}에 설명(desc)이 없습니다(빈 기준).")
            if len(str(k.get("desc") or "")) >= 20 and not r.get("no_partial") and not k.get("accept"):
                warnings.append(f"{where}는 서술 기준인데 인정 표현(accept)이 비어 있습니다 — 같은 뜻으로 학생이 쓸 만한 표현을 서너 개 이상 넓혀 채우세요(rubric.md 4절).")
            lr = str(k.get("lost_reason") or "")
            if len(lr) > MAX_REASON:
                warnings.append(f"{where}의 감점 문구가 {MAX_REASON}자보다 깁니다(빨간 글씨는 짧은 말).")
        want = num(exam_cells.get(cid, {}).get("points"))
        if want is not None and tot != want:
            errors.append(f"rubric.json: 칸 '{cid}'의 기준 점수 합({tot:g})이 배점({want:g})과 다릅니다.")
        if r.get("no_partial") and len(crit) != 1:
            errors.append(f"rubric.json: 칸 '{cid}'는 부분점수 없음인데 기준이 {len(crit)}개입니다(1개여야 함).")
        if not str(r.get("answer") or "").strip():
            warnings.append(f"rubric.json: 칸 '{cid}'에 정답(answer)이 비어 있습니다.")
        from answer_check import exp_signs
        if not r.get("count_by_sign") and exp_signs(str(r.get("answer") or "")) is not None and len(crit) > 1 and not r.get("no_partial"):
            warnings.append(f"rubric.json: 칸 '{cid}'의 정답이 '기호 (부호)' 목록인데 count_by_sign이 없습니다 — 맞은 개수를 스크립트가 세게 하려면 true로(rubric.md 4절).")
        if r.get("count_by_sign"):
            if exp_signs(str(r.get("answer") or "")) is None:
                warnings.append(f"rubric.json: 칸 '{cid}'에 count_by_sign이 있는데 정답이 '기호 (부호)' 목록이 아니라 스크립트가 셀 수 없습니다.")
            elif len({k.get("points") for k in crit}) != 1 or r.get("no_partial"):
                warnings.append(f"rubric.json: 칸 '{cid}'의 count_by_sign은 기준이 같은 배점 여러 개일 때만 부분점수를 셉니다(아니면 모두 맞을 때만 만점).")
        if r.get("source") == "AI 풀이" and not r.get("confirmed"):
            warnings.append(f"rubric.json: 칸 '{cid}'는 해설지가 없어 AI가 푼 것인데 강사 확인 전입니다.")
        for w in r.get("common_wrong") or []:
            if not isinstance(w, dict):
                continue
            wp = num(w.get("points"))
            if wp is not None and want is not None and not 0 <= wp <= want:
                errors.append(f"rubric.json: 칸 '{cid}'의 흔한 오답 점수 {wp:g}가 0~{want:g} 밖입니다.")
            if len(str(w.get("reason") or "")) > MAX_REASON:
                warnings.append(f"rubric.json: 칸 '{cid}'의 흔한 오답 문구가 {MAX_REASON}자보다 깁니다.")
    asked = rub.get("asked") or []
    unanswered = 0
    for q in asked:
        if not isinstance(q, dict):
            continue
        if q.get("cell") and exam and q["cell"] not in exam_cells and q["cell"] != "all":
            errors.append(f"rubric.json: 물음 '{q.get('id')}'의 칸 '{q['cell']}'이 exam.json에 없습니다.")
        if not str(q.get("answer") or "").strip():
            unanswered += 1
            warnings.append(f"rubric.json: 물음 '{q.get('id')}'에 강사 답이 아직 없습니다.")
    return len(cells), len(asked), unanswered


def check_class_id(cid, errors):
    if len(cid) > 31 or SHEET_BAD.search(cid) or not cid.strip():
        errors.append(f"반 이름 '{cid}'을 엑셀 시트 이름으로 쓸 수 없습니다(31자 이하, []:*?/\\ 금지).")


def check_students(work, exam, classes, errors, warnings):
    stats = {"classes": 0, "students": 0, "absent": 0, "review": 0, "name_unconfirmed": 0, "no_scan": 0}
    cell_ids = {c["id"]: c for c in exam["cells"]} if exam else {}
    sd = dawoni_dir(work) / "students"
    if sd.exists():
        for d in sorted(x.name for x in sd.iterdir() if x.is_dir()):
            if d not in classes:
                warnings.append(f"students/{d} 폴더의 반이 classes.json에 없습니다(엑셀·PDF에서 빠집니다).")
    seen_class = set()
    for cls in classes:
        check_class_id(cls, errors)
        if cls in seen_class:
            errors.append(f"classes.json: 반 '{cls}'가 두 번 나옵니다.")
        seen_class.add(cls)
        stats["classes"] += 1
        nos = {}
        for s in load_students(work, cls):
            where = f"{cls}/{Path(s['_file']).name}"
            stats["students"] += 1
            if s.get("class") != cls:
                errors.append(f"{where}: class가 '{s.get('class')}'인데 폴더는 '{cls}'입니다.")
            no = s.get("no")
            if not isinstance(no, int) or isinstance(no, bool) or no < 1:
                errors.append(f"{where}: 번호(no)가 1 이상의 정수가 아닙니다.")
            else:
                if no in nos:
                    errors.append(f"{cls}: 번호 {no}가 두 학생({nos[no]}, {Path(s['_file']).name})에게 있습니다.")
                nos[no] = Path(s["_file"]).name
                if Path(s["_file"]).stem != f"{no:02d}":
                    warnings.append(f"{where}: 파일 이름이 번호({no:02d})와 다릅니다.")
            if not str(s.get("name") or "").strip():
                warnings.append(f"{where}: 이름이 비어 있습니다.")
            if s.get("name_confirmed") is False:
                stats["name_unconfirmed"] += 1
            status = s.get("status", "graded")
            if status == "read":
                errors.append(f"{where}: 아직 채점 전입니다(status read — 판독만 끝남). 채점한 뒤 graded로 바뀝니다.")
                continue
            if status not in ("graded", "absent"):
                errors.append(f"{where}: status는 graded·absent·read여야 합니다('{status}').")
            sc = s.get("scan")
            if sc:
                pg = sc.get("pages")
                if not (isinstance(pg, list) and pg and all(isinstance(x, int) and not isinstance(x, bool) and x >= 1
                                                            for x in pg)):
                    errors.append(f"{where}: scan.pages는 쪽 번호(1 이상 정수) 목록이어야 합니다 — [표지, 답안 쪽, …].")
                if not sc.get("file") or not sc.get("pages_dir"):
                    errors.append(f"{where}: scan에 file·pages_dir이 있어야 합니다.")
            else:
                stats["no_scan"] += 1
            cells = s.get("cells") or {}
            if status == "absent":
                stats["absent"] += 1
                if any(num((c or {}).get("score")) is not None for c in cells.values()):
                    errors.append(f"{where}: 미응시(absent)인데 점수가 있습니다.")
                continue
            for cid, c in cells.items():
                if cid not in cell_ids:
                    errors.append(f"{where}: 모르는 칸 ID '{cid}' (exam.json에 없음).")
            for cid, cdef in cell_ids.items():
                c = cells.get(cid)
                v = num((c or {}).get("score"))
                if v is None:
                    errors.append(f"{where}: 칸 '{cid}'의 점수가 없습니다.")
                    continue
                pts = num(cdef.get("points")) or 0
                if v < 0:
                    errors.append(f"{where}: 칸 '{cid}'의 점수가 음수입니다({v}).")
                elif v > pts:
                    errors.append(f"{where}: 칸 '{cid}'의 점수 {v}가 배점 {pts}보다 큽니다.")
                if v * 2 != int(v * 2):
                    warnings.append(f"{where}: 칸 '{cid}'의 점수 {v}가 0.5 단위가 아닙니다.")
                if c.get("review"):
                    stats["review"] += 1
                    if not c.get("review_reason"):
                        warnings.append(f"{where}: 칸 '{cid}'가 검토 필요인데 까닭(review_reason)이 없습니다.")
                    elif "형식만 틀림" in c["review_reason"]:
                        m = re.search(r"봐주면\s*(\d+(?:\.\d+)?)\s*점", c["review_reason"])
                        if not m:
                            warnings.append(f"{where}: 칸 '{cid}'의 '형식만 틀림'에 봐줬을 때의 점수('봐주면 n점')가 없습니다.")
                        elif not (v < float(m.group(1)) <= pts):
                            warnings.append(f"{where}: 칸 '{cid}'의 '형식만 틀림' 봐주면 {m.group(1)}점이 지금 점수 {v}보다 크고 배점 {pts} 이하가 아닙니다.")
                if c.get("by") not in (None, "AI", "강사"):
                    warnings.append(f"{where}: 칸 '{cid}'의 by는 AI 또는 강사여야 합니다({c.get('by')!r}).")
                if c.get("by") == "강사" and c.get("ai_score") is None:
                    warnings.append(f"{where}: 강사가 고친 칸 '{cid}'에 AI 점수(ai_score)가 남아 있지 않습니다.")
                if c.get("rescore"):
                    warnings.append(f"{where}: 칸 '{cid}'는 다시 채점할 칸으로 표시돼 있습니다(rescore) — 채점 뒤 결과물을 만드세요.")
                if len(str(c.get("reason") or "")) > MAX_REASON:
                    warnings.append(f"{where}: 칸 '{cid}'의 이유가 {MAX_REASON}자보다 깁니다(빨간 글씨는 짧은 말).")
    return stats


def check_transcripts(work):
    """4단계(판독) 검사: layout.json의 칸 id, 학생 파일의 transcript·이름, ask.json. 점수는 보지 않는다. → (errors, warnings, stats)"""
    errors, warnings = [], []
    stats = {"students": 0, "read": 0, "name_unconfirmed": 0, "unreadable_cells": 0, "uncertain_cells": 0, "asked": 0, "unanswered": 0}
    lp = dawoni_dir(work) / "layout.json"
    ids = None
    if lp.exists():
        lay = read_json(lp)
        ids = [a["id"] for b in lay["answer"]["bands"] for a in b["answers"]]
    else:
        errors.append("layout.json이 없습니다(양식을 아직 정하지 않았습니다).")
    for cls in load_classes(work):
        nos = {}
        for s in load_students(work, cls):
            where = f"{cls}/{Path(s['_file']).name}"
            stats["students"] += 1
            no = s.get("no")
            if not isinstance(no, int) or isinstance(no, bool) or no < 1:
                errors.append(f"{where}: 번호(no)가 1 이상의 정수가 아닙니다.")
            elif no in nos:
                errors.append(f"{cls}: 번호 {no}가 두 학생({nos[no]}, {Path(s['_file']).name})에게 있습니다.")
            else:
                nos[no] = Path(s["_file"]).name
            if s.get("name_confirmed") is False:
                stats["name_unconfirmed"] += 1
                if not str(s.get("name_read") or s.get("name") or "").strip():
                    warnings.append(f"{where}: 이름을 확정하지 못했는데 읽은 이름(name_read)도 없습니다.")
            elif not str(s.get("name") or "").strip():
                errors.append(f"{where}: 이름이 확정(name_confirmed)인데 name이 비어 있습니다.")
            if is_absent(s):
                continue
            t = s.get("transcript") or {}
            if not t:
                warnings.append(f"{where}: 판독문(transcript)이 아직 없습니다.")
                continue
            stats["read"] += 1
            for cid, c in t.items():
                if ids is not None and cid not in ids:
                    errors.append(f"{where}: 모르는 칸 ID '{cid}' (layout.json에 없음).")
                if not isinstance(c, dict) or not isinstance(c.get("text"), str):
                    errors.append(f"{where}: 칸 '{cid}'의 판독문은 {{\"text\": 글, …}} 모양이어야 합니다.")
                    continue
                if c.get("by") not in ("AI", "강사"):
                    errors.append(f"{where}: 칸 '{cid}'의 by는 AI 또는 강사여야 합니다.")
                if "[판독불가]" in c["text"] and c.get("by") != "강사":
                    stats["unreadable_cells"] += 1
                if c.get("uncertain"):
                    stats["uncertain_cells"] += 1
            if ids is not None:
                miss = [c for c in ids if c not in t]
                if miss:
                    errors.append(f"{where}: 판독문에 빠진 칸 {', '.join(miss)} (빈 칸이면 text \"\").")
    ap = dawoni_dir(work) / "ask.json"
    if ap.exists():
        try:
            ask = read_json(ap)
        except Exception as e:  # noqa: BLE001
            errors.append(f"ask.json을 읽지 못했습니다: {e}")
            ask = {"items": []}
        seen = set()
        for it in ask.get("items", []):
            n = it.get("no")
            if n in seen:
                errors.append(f"ask.json: 물음 번호 {n}가 두 번 나옵니다.")
            seen.add(n)
            stats["asked"] += 1
            if not str(it.get("question") or "").strip() or not str(it.get("where") or "").strip():
                errors.append(f"ask.json: 물음 {n}에 where·question이 있어야 합니다.")
            if it.get("answer") in (None, ""):
                stats["unanswered"] += 1
    return errors, warnings, stats


def check(work, only=None):
    """→ (errors, warnings, stats). 다른 스크립트가 불러 쓴다. `only`: 이 반들만 학생을 본다(한 반의 PDF — 다른 반이 채점 전이어도)."""
    errors, warnings = [], []
    exam = check_exam(work, errors, warnings)
    try:
        classes = load_classes(work)
    except Exception as e:  # noqa: BLE001
        errors.append(f"classes.json을 읽지 못했습니다: {e}")
        classes = []
    if not classes:
        errors.append("반이 없습니다(classes.json 또는 students/<반>/ 폴더).")
    if only:
        classes = [c for c in classes if c in only]
    stats = check_students(work, exam, classes, errors, warnings)
    rub = check_rubric(work, exam, errors, warnings) if exam else None
    if exam:
        check_cases(work, exam, errors, warnings)
        check_elements(work, exam, classes, warnings)
    if rub:
        stats["rubric_cells"], stats["rubric_asked"], stats["rubric_unanswered"] = rub
    return errors, warnings, stats


def check_cases(work, exam, errors, warnings):
    """cases.json(애매한 판단의 줄 목록) 검사 — 있을 때만: 모르는 칸 ID. 학생 칸의 elements도(점수와 맞는지)."""
    p = dawoni_dir(work) / "cases.json"
    pts = {c["id"]: c.get("points") for it in exam.get("items", []) for c in it.get("cells", [])}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            errors.append(f"cases.json을 읽지 못했습니다: {e}")
            data = {}
        for l in data.get("lines", []):
            if l.get("cell") not in pts:
                errors.append(f"cases.json: 모르는 칸 ID '{l.get('cell')}'")


def check_elements(work, exam, classes, warnings):
    """학생 칸의 elements(기준 요소별 판단) 검사 — 모르는 기준 id·판단, 점수와 안 맞는 것. 알림만(점수는 바꾸지 않는다)."""
    p = dawoni_dir(work) / "rubric.json"
    if not p.exists():
        return
    try:
        rub = json.loads(p.read_text(encoding="utf-8-sig")).get("cells", {})
    except Exception:  # noqa: BLE001
        return
    from state_lib import JUDGES, element_points
    bad = unknown = 0
    for cls in classes:
        for s in load_students(work, cls):
            for cid, c in (s.get("cells") or {}).items():
                els = c.get("elements")
                if not els or cid not in rub or c.get("by") == "강사":
                    continue
                ks = {k["id"]: k for k in rub[cid].get("criteria", [])}
                if any(e.get("id") not in ks or e.get("judge") not in JUDGES for e in els):
                    unknown += 1
                    continue
                if {e["id"] for e in els} == set(ks) and isinstance(c.get("score"), (int, float)):
                    got = [element_points(ks[e["id"]], e)[0] for e in els]
                    if all(g is not None for g in got) and abs(sum(got) - c["score"]) > 1e-9:
                        bad += 1
    if unknown:
        warnings.append(f"요소 판단(elements)에 모르는 기준 id·판단이 든 칸 {unknown}개 — 채점 결과 파일을 확인하세요.")
    if bad:
        warnings.append(f"요소 판단의 점수 합이 칸 점수와 안 맞는 칸 {bad}개(표에는 안 든다).")


def check_rubric_only(work):
    """학생·반이 아직 없을 때(루브릭 만드는 중): exam.json + rubric.json만."""
    errors, warnings = [], []
    exam = check_exam(work, errors, warnings)
    stats = {"classes": 0, "students": 0, "absent": 0, "review": 0, "name_unconfirmed": 0, "no_scan": 0}
    if exam:
        if not (dawoni_dir(work) / "rubric.json").exists():
            errors.append("rubric.json이 없습니다.")
        else:
            rub = check_rubric(work, exam, errors, warnings)
            if rub:
                stats["rubric_cells"], stats["rubric_asked"], stats["rubric_unanswered"] = rub
    return errors, warnings, stats


def report(errors, warnings, stats, quiet=False):
    for e in errors:
        print("오류:", e)
    if not quiet:
        for w in warnings:
            print("경고:", w)
    tail = f"오류 {len(errors)}, 경고 {len(warnings)}"
    if stats["classes"] or stats["students"] or "rubric_cells" not in stats:
        print(f"검사: 반 {stats['classes']}개 · 학생 {stats['students']}명(미응시 {stats['absent']}, 이름 미확인 "
              f"{stats['name_unconfirmed']}, 검토 필요 칸 {stats['review']}, 스캔 없음 {stats['no_scan']}) — {tail}")
        tail = ""
    if "rubric_cells" in stats:
        print(f"루브릭: 칸 {stats['rubric_cells']}개 · 강사에게 한 물음 {stats['rubric_asked']}개"
              f"(답 없는 것 {stats['rubric_unanswered']})" + (f" — {tail}" if tail else ""))


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("work", help="작업 폴더(dawoni/ 가 들어 있는 곳)")
    ap.add_argument("-o", "--out", help="결과 JSON 경로")
    ap.add_argument("--rubric", action="store_true", help="exam.json과 rubric.json만 검사 (학생·반 없이)")
    ap.add_argument("--transcript", action="store_true", help="판독 단계 검사: 판독문·이름·ask.json (점수는 보지 않음)")
    a = ap.parse_args(argv)
    if a.transcript:
        errors, warnings, stats = check_transcripts(Path(a.work))
        for e in errors:
            print("오류:", e)
        for w in warnings:
            print("경고:", w)
        print(f"판독 검사: 학생 {stats['students']}명(판독문 있음 {stats['read']}, 이름 미확인 {stats['name_unconfirmed']}) · [판독불가] 칸 "
              f"{stats['unreadable_cells']} · 짐작 표시 칸 {stats['uncertain_cells']} · 물음 {stats['asked']}(답 없음 {stats['unanswered']})"
              f" — 오류 {len(errors)}, 경고 {len(warnings)}")
        if a.out:
            write_json(a.out, {"errors": errors, "warnings": warnings, "stats": stats})
        return 1 if errors else 0
    errors, warnings, stats = (check_rubric_only if a.rubric else check)(Path(a.work))
    report(errors, warnings, stats)
    if a.out:
        write_json(a.out, {"errors": errors, "warnings": warnings, "stats": stats})
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

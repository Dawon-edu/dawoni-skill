# 작업 폴더의 상태 파일

읽는 때: 판독·채점 결과를 파일로 남기거나 읽을 때. 검사는 `scripts/check.py`, 쓰는 스크립트는 `marked_pdf.py`·`scores_xlsx.py`.
키 이름은 영어 소문자, 사람이 메모장으로 고칠 수 있게 단순하다. 이 단계의 스크립트는 **이 파일들만** 읽는다.

```
<강사가 고른 폴더>/<시험명>/       ← 이것이 "시험 폴더" = 작업 폴더 (시험 하나 = 폴더 하나)
  1_시험지/                   시험지(해설 포함) · 빈 답안지 — 강사가 넣는다 (그대로 둔다)
  2_답안지/                   반별 손글씨 스캔 PDF(파일 이름은 반의 단서, 한 반이 여러 파일이어도 됨) + 반 명단(엑셀·CSV·사진) — 강사가 넣는다 (그대로 둔다)
  채점 답안지/                반별 빨간 글씨 PDF <반>_채점답안지.pdf — 만든다
  <시험명>.xlsx               점수표 — 만든다
  확인할_것.pdf               강사에게 물을 것이 있을 때만 — 만든다
  dawoni/                     상태 파일 (강사가 열 필요 없음)
    status.json · prepare.json  `dawoni.py status`·`prepare`가 쓰는 요약 (다음에 할 일, 준비 결과)
    classify.json             폴더 분류 결과 (파일마다 사실과 제안)
    exam.json                 시험 제목, 문항 → 채점 칸(배점, 점수 칸 band)
    rubric.json               3단계: 칸마다 정답·부분 점수 기준 + 강사에게 물은 것과 답
    doc/시험지/               3단계: read_doc.py가 읽은 것 (text.md · images/ · meta.json · converted.hwpx)
    roster/<반>.csv           roster.py가 정리한 반 명단 (번호,이름) + report.json
    classes.json              반 목록과 순서 (= 엑셀 시트 순서) · 반마다 스캔 파일
    scans/<반>.pdf            한 반을 여러 파일로 나눠 스캔했을 때 이어 붙인 것
    students/<반>/<번호:02d>.json   학생 한 명
    pages/<반>/               1단계: 쪽 그림 + pages.json + layout_pages.json + students.json (scripts/README.md)
    pages/양식/ 또는 빈답안지/  4단계: 빈 양식 그림 + labels.json·labels.png(칸 머리 글)
    layout.json              1단계·4단계: 시험 양식 (양식 우선 — 빈 양식으로 한 번 정하고 모든 반의 쪽을 그 틀에 맞춘다)
    views/<반>/NNN_cells.jpg  4단계: 학생 한 명의 판독용 그림 + NNN_views.json (NNN = 스캔에서 몇 번째 학생)
    transcripts/<반>/NNN.json 4단계: 서브에이전트가 쓴 판독문 → merge_transcripts.py가 학생 파일의 transcript로 합친다
    batches/read.json · grade.json   서브에이전트에게 맡길 묶음 목록 (read-prep·grade-prep가 씀)
    grade_in/<반>/ · grades/<반>/    채점 묶음 글(서브에이전트가 읽음) · 채점 결과(서브에이전트가 씀)
    cases.json                       애매한 판단의 줄 목록(cases.py — 9단계, 안내용 — 점수는 안 바꿈)
    ask.json · ask/            물을 것 목록과 그림 조각 (아래)
    review.json · 검토필요.md  finish가 만드는 검토 필요 목록
    logs/                     명령마다 출력 기록
```

## exam.json

```json
{"version": 1, "title": "시험 제목(엑셀 첫 줄)", "total": 30,
 "items": [
  {"id": "1", "name": "1번",
   "cells": [{"id": "1-(1)", "label": "1-(1)", "points": 4, "band": "1-1"},
             {"id": "3-(2)결과1", "label": "3-(2)\n결과1", "points": 3, "band": "3-2"}]}]}
```
- `items[].id`: 문항 번호(문자열). 표지 점수 칸(`score_rows[].item`)과 같아야 한다. `name`은 엑셀의 "○번 계" 머리글(없으면 `<id>번`).
- `cells[].id`: 채점 칸의 이름 = 학생 파일의 `cells` 키. 엑셀 열 제목은 `label`(없으면 id, 줄바꿈 `\n` 가능).
- `cells[].band`: 답안지의 **점수 칸 한 줄**(layout.md의 band, `1-1`…). 소문항이 칸 여럿이어도 점수 칸은 하나. 없으면 PDF에 그 칸 점수를 못 쓴다.
- 문항 계·총점은 넣지 않는다(계산한다). `total`은 있으면 배점 합과 맞는지만 본다.

## rubric.json

```json
{"version": 1,
 "cells": {
  "2-A": {"answer": "정답을 글로 (그림 답도 글로)", "source": "해설지", "confirmed": true,
          "no_partial": false, "teacher_edited": false,
          "criteria": [
            {"id": "R1", "points": 2, "desc": "학생 답에 무엇이 보이면 이 점수인지",
             "accept": ["같은 뜻의 다른 표현"], "lost_reason": "식 세우기 안 됨",
             "levels": [{"points": 2, "desc": "…"}, {"points": 1, "desc": "…"}]}],
          "common_wrong": [{"case": "흔한 오답", "reason": "식 틀림", "points": 0}],
          "rules": ["엄격함·인정·감점 기준 한 줄씩"]}},
 "asked": [{"id": "Q1", "cell": "2-A", "question": "…", "recommend": "…", "answer": "강사의 답(없으면 비움)"}]}
```
- `cells`의 키 = exam.json의 칸 id(모든 칸에 있어야 한다). `source`: `해설지` 또는 `AI 풀이`(후자는 강사가 확인하면 `confirmed: true`).
- `criteria`: 비면 안 된다. `points` 합 = 그 칸의 배점(0.5 단위). `no_partial`이면 기준 하나. `count_by_sign: true`는 정답이 `㉠ (-), ㉡ (+)`처럼 기호·부호 쌍 목록인 칸 — 점수를 스크립트(`answer_check.py`)가 부호를 하나씩 세어 정한다(기준은 같은 배점 여러 개). `levels`는 "셋 중 하나" 식 단계(점수 ≤ `points`).
  `lost_reason`은 이 기준을 못 얻었을 때의 빨간 글씨 문구(학생이 읽는 말, 30자 이하 — 기준 ID를 쓰지 않는다).
- `asked`: 강사에게 한 물음과 답. `cell`은 칸 id 또는 `all`. 5단계 채점이 `criteria`·`common_wrong`·`rules`를 읽는다.
- 모르는 키는 무시한다. 검사: `scripts/check.py <작업 폴더> --rubric`.

## classes.json

`{"classes": [{"id": "ABC1-B", "name": "ABC1-B", "scans": ["a1b.pdf"], "scan": "2_답안지/a1b.pdf", "how": {"a1b.pdf": "짐작"}}, …]}` — `id`는 엑셀 시트 이름(31자 이하, `[]:*?/\` 금지). 이 차례가 시트 차례(명단에 나온 차례).
- **반 이름은 명단의 반 이름**(2026-12-03 사용자). 스캔 파일 이름은 단서다: `dawoni.py prepare`가 `roster.py --suggest-scans`의 제안으로 잇고(`dawoni/roster/class_map.json` — 명단의 반 이름 목록과 파일마다 `확실`·`짐작`·`모름`), AI가 정한 것은 `--map "파일=반 이름"`(`how`: `정함` — 다음 `prepare`에서도 지킨다). 명단이 없거나 맞는 반이 없으면 파일 이름이 `id`(`how`: `파일 이름`·`모름`).
- `scans`: 그 반의 스캔 파일(`2_답안지/` 안 이름). 둘 이상이면 이어 붙인 `dawoni/scans/<반>.pdf`가 `scan`이고(원본은 그대로), 쪽 그림·학생 파일의 `scan.file`·채점 답안지는 `scan`을 쓴다.
- `init_students.py`는 없는 반만 `{"id"}`로 더한다(옛 모양 — `id`만 있어도 읽는다).

## students/<반>/<번호:02d>.json

```json
{"class": "1반", "no": 3, "name": "홍길동", "name_confirmed": true,
 "status": "graded",
 "scan": {"file": "2_답안지/1반.pdf", "pages_dir": "dawoni/pages/1반", "pages": [5, 6]},
 "note": "비고에 쓸 말",
 "cells": {"1-(1)": {"score": 4, "reason": "정답", "memo": "", "review": false, "review_reason": ""}},
 "transcript": {}}
```
- `no`: 반 명단의 번호. 파일 이름과 같다. 이름을 확정하지 못한 학생은 **900 + 스캔의 학생 번호**(번호 미정 — 강사가 이름을 알려 주면 AI가 `no`·파일 이름을 명단 번호로 바꾼다). 같은 반에서 겹치면 오류. 엑셀은 번호 순.
- `status`: `read`(판독만 끝남 — 4단계가 만든다, 점수 없음) · `graded`(채점 끝, 5단계) · `absent`(미응시: `cells`는 비운다. 엑셀은 점수·석차를 비우고 비고에 `note`(없으면 "미응시 (답안지 없음)")). `read`인 학생이 있으면 `check.py`(채점용)는 막는다.
- `name_confirmed`: false면 표지에 `(이름 확인)`, 엑셀 이름 옆에도.
- `scan`: 스캔이 있는 학생만. `pages`는 스캔 PDF에서 이 학생의 쪽들(1부터, 표지 먼저 — `[표지, 답안 쪽, …]`; 쪽 종류는 layout_pages.json이 정한다). **스캔이 없는 학생**(추가 응시·사진 제출처럼 점수만 불러 준 학생)은 `scan`을 두지 않는다 → 점수표에는 있고 PDF에서는 빠진다. 다른 반 스캔에 섞여 있던 학생은 `scan.file`·`pages_dir`만 그 파일로 달면 된다.
- `cells[<칸 id>]`: `score`(숫자, 0~배점, 0.5 단위), `reason`(빨간 글씨 이유 — 짧은 말, 20자 안팎, 항목 ID 쓰지 않음), `memo`(엑셀 근거에 쓸 더 긴 말; 있으면 근거 시트에는 memo가, 없으면 reason이), `review`(true면 노랑·점수 뒤 `?`)와 `review_reason`(까닭 → 엑셀 비고).
  `graded`면 exam.json의 모든 칸에 점수가 있어야 한다. 만점이고 `reason`이 없으면 PDF에 이유를 쓰지 않는다.
- `note`: 엑셀 비고(이름 문제·판독 불확실·"추가 응시" 같은 말).
- `name_read`·`name_candidates`: 이름을 확정하지 못한 학생만. AI가 읽은 이름과 명단의 후보.
- `transcript`: 4단계 판독문. **칸 id는 답안 칸**(`1-1#1`, `3-1#2` — layout.json의 칸, exam.json의 채점 칸이 아니다. 채점 칸은 `band`(`3-1`)로 이어지고 한 채점 칸에 답안 칸이 여럿일 수 있다).
  `{"1-1#1": {"text": "…", "uncertain": ["짐작으로 읽은 구절"], "by": "AI"}}` — `by`는 `AI` 또는 `강사`(강사가 고친 칸은 다시 판독해도 덮어쓰지 않는다).
  채점(5단계)이 `[판독불가]`·`uncertain` 자리를 어떻게 읽느냐에 따라 점수가 달라진다고 보면 그 칸에 `"ask": "까닭 한마디"`를 단다 → `make_asks.py`가 그 칸만 묻는다.
  `text`는 학생이 쓴 그대로(transcribe.md): `$수식$` · `[판독불가]` · `[지움]` · `~~지운 글~~` · `[그래프] …` · `[그림] …` · 빈 칸은 `""`.
  2단계 스크립트(PDF·엑셀)는 읽지 않는다.

**채점이 더하는 키 (5단계 — 2단계 스크립트는 읽지 않으므로 더해도 안 깨진다)**:
- `cells[칸 id].by`: `AI`(`merge_grades.py`가 씀) 또는 `강사`. 강사가 고친 칸은 `merge_grades.py --teacher`로 쓰고 AI 점수를 `ai_score`에 남긴다(`memo`에 왜). **`by: 강사`인 칸은 다시 채점해도 덮어쓰지 않는다.**
- `cells[칸 id].rescore`: `true`면 다시 채점할 칸(판독문을 고친 뒤 `--rescore`로 단다). `grade_pack.py --only-needed`가 이 칸과 점수 없는 칸만 묶고, 새 점수가 들어오면 지워진다. `check.py`가 남아 있으면 경고.
- `cells[칸 id].review_reason`(검토 필요의 까닭): `단계 사이` · `엄격함을 가르는 답` · `위치로만 맞은 값` · `판독불가`/`읽기에 따라 점수가 달라짐`(채점이 `ask`를 달았을 때) · `그림과 판독문이 다르게 읽힘` · `루브릭에 없는 점수`(`merge_grades.py`가 붙임) ·
  `형식만 틀림: <무엇> — 내용은 맞음, 봐주면 <n>점`(해설지의 기호·표기 규칙 때문에 내용이 맞는 답이 깎임 — `n`은 봐줬을 때의 점수, `check.py`가 이 모양과 `점수 < n ≤ 배점`을 본다. 엑셀 비고에 이 글 그대로, 강사에게는 엄격함 본보기에서 가장 먼저 묻는다 — `확인할_것`에는 넣지 않는다: 그것은 읽기 물음만).
- `transcript[답안 칸].ask`: 채점이 단 물음(위 "transcript").
- 채점 결과는 서브에이전트가 `dawoni/grades/<반>/<이름>.json`(`{"items": [{"student": 번호, "cell": 칸 id, "score", "reason", "review", "review_reason", "ask"}]}`)에 쓰고 `merge_grades.py`가 학생 파일에 합친다. 묶음 글은 `dawoni/grade_in/<반>/`.

## ask.json (4단계)

```json
{"version": 1, "items": [
  {"no": 1, "kind": "name|cell|layout|other", "class": "1반", "cell": "name 또는 3-1#2", "key": "(스크립트가 같은 물음을 다시 만들지 않게 붙임)",
   "where": "강사가 알아볼 말: 1반 · 3번째 학생 · 3-(2) 결과1", "image": "ask/q001.png", "ai_read": "AI가 읽은 것", "question": "짧은 물음",
   "answer": null, "answered_by": null}]}
```
- `make_asks.py`가 이름 미확정 학생(`kind: name`)과 채점이 `ask`를 단 칸(`kind: cell`, 까닭은 `why`)을 모은다 — 판독 직후에 돌리면 이름만 나온다(2026-12-03 사용자: 못 읽은 글씨는 채점 뒤에 점수가 갈리는 곳만). 번호는 한 번 붙으면 바뀌지 않고, 답이 있는 물음은 `확인할_것.pdf`에서 빠진다.
- 강사의 답은 AI가 `answer`(와 `answered_by: "강사"`)에 적고, 이름이면 학생 파일의 `name`·`no`·`name_confirmed`를, 판독이면 `transcript`의 그 칸을(`by: "강사"`) 고친다.
- 검사: `check.py <작업 폴더> --transcript`.

## 순서 규칙

- 엑셀: 반은 classes.json 순, 학생은 번호 순. 학생 파일이 없는 번호는 줄이 없다(미응시도 파일을 만든다).
- PDF: 스캔 순서(스캔 파일, 쪽). 반의 학생 중 대부분이 든 스캔 파일의 학생이 먼저, 다른 파일에서 온 학생은 뒤.

## 검사 (`check.py`)

(판독 단계는 `check.py --transcript`: layout.json의 칸 id · 판독문 모양·빠진 칸 · 이름·번호 · ask.json 모양.) 모르는 칸 ID · 배점 초과·음수 · 점수 누락 · 같은 반 같은 번호 · 문항·칸·band ID 중복 · `total` ≠ 배점 합 · 미응시인데 점수 · 시트 이름 · `scan.pages` 모양 · (rubric.json이 있으면) 루브릭 없는 칸·모르는 칸·빈 기준·기준 점수 합 ≠ 배점·기준 ID 중복. 오류면 PDF·엑셀을 만들지 않는다(종료 코드 1).

## 8·9단계 — 기준 요소 판단·줄 목록·기호 개수 (서술 칸 두 번 채점은 실측 뒤 뺐다. 8단계의 자유 유형 말 `type`은 9단계에서 걷어냈다)
- 학생 파일의 `cells[칸]`에 채점이 붙인 `elements`(서술 칸만, grade.md 2절): `[{"id": 기준 id, "judge": "충족|애매-인정|애매-불인정|없음", "phrase": 애매할 때 판독문의 구절, "points": 받은 점수, "other": 반대로 판단하면 받을 점수}]`.
  `merge_grades.py`가 정리해 담는다(모르는 기준·판단은 버림, `points`·`other`는 단계 없는 기준이면 판단으로 채움). 칸 점수 ≠ 기준 점수 합이면(모든 기준을 판단한 칸만 따진다) `elements_bad`(까닭)와 검토 필요 — 표에서 빠진다.
  `amb: true`는 스크립트가 "애매: …" 검토 표시를 달았다는 뜻(강사가 그 칸을 정하면 풀린다).
- `answer_check.py`(`count_by_sign` 칸): `counted`(예 `부호 2/3`), 점수를 덮었으면 `reason`도.
- `cases.json`(9단계): `{"min", "max_rows", "lines": [{"cell", "crit", "word", "total", "rows": [{"side": "인정|불인정", "count", "delta", "examples", "who"}], "lean", "new", "changed", "shown"}], "small": {"pairs", "cells"}, "hidden"}`
  — `cases.py`/`dawoni cases`가 (칸, 기준) 짝으로 모은다(점수는 안 바꾼다). 표에는 짝의 칸 수가 `min`(3) 이상인 것을 많은 순서로 `max_rows`(10)줄까지, 같은 짝의 인정·불인정 줄은 나란히. 표는 AI가 애매하게 본 곳을 알리는 안내일 뿐
    줄을 뒤집어 점수를 바꾸지 않는다(실측 뒤 뺐다). 애매한 요소가 있는 칸은 표에 들었든 아니든 "애매: …" 검토 필요. `finish`가 합치기 뒤 `cases.py --apply`로 표시만 다시 맞춘다. `check.py`는 모르는 칸·요소 판단과 점수의 어긋남을 알린다.

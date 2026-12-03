# scripts

결정적인 일만 여기서 한다 — AI에게 좌표와 합계를 맡기지 않는다. Python, `uv run <스크립트> …`로 실행(의존성은 각
스크립트 머리의 인라인 메타데이터). 모두 AI 없이 돌고, 결과는 JSON + 사람이 읽을 한두 줄. 공통 함수는 `scan_lib.py`.
Windows 경로·한글 파일 이름에서 돌도록 그림은 `cv2.imread` 대신 바이트로 읽고 쓴다.

## 큰 명령 `dawoni.py` (SKILL.md는 이것만 가르친다)

시험 폴더(`<시험명>/`)를 인자로. 모두 다시 돌려도 안전하다(있는 결과는 건너뜀, `--force`).

```
uv run dawoni.py status     <시험 폴더>   # 지금 어디까지: 입력·반마다 스캔/판독/채점 학생 수·검토 칸·물을 것·결과물·다음에 할 일 → dawoni/status.json
uv run dawoni.py prepare    <시험 폴더> [--organize] [--set 파일=분류]
                                           # classify → read_doc → (빈 답안지|blank_form) → 양식 → 반마다 pages·layout·students → template --form → roster → names_sheet → dawoni/prepare.json
uv run dawoni.py read-prep  <시험 폴더>   # 이름 결과가 있으면 init_students, 판독 안 된 학생마다 answer_views, 묶음 목록 → dawoni/batches/read.json
uv run dawoni.py grade-prep <시험 폴더>   # merge_transcripts, 채점 안 된 학생을 묶음 글로(grade_pack), 다시 채점할 칸은 따로 → dawoni/batches/grade.json
uv run dawoni.py cases      <시험 폴더>   # 애매한 판단 줄 목록(cases.py): 채점이 기준 요소마다 적은 판단 중 애매한 것을 (칸, 기준) 줄로 묶음 → dawoni/cases.json, 애매하게 본 곳을 알리는 표(10줄까지) 출력(점수는 안 바꿈 — 줄 단위로 뒤집지 않는다)
uv run dawoni.py usage      <시험 폴더> [--first-used 첫 반이 쓴 퍼센트포인트 --used-now 지금 5시간 사용량 퍼센트]   # 나머지 반을 한 번에 몇 개까지: 한도의 10%는 남기고 학생 수 비례로 계산 → dawoni/usage.json (숫자 없으면 배수 어림만)
uv run dawoni.py finish     <시험 폴더>   # merge_grades → answer_check → check → make_asks → ask_sheet → marked_pdf(반마다) → scores_xlsx → 검토 필요 목록(dawoni/검토필요.md). 채점 전인 반이 있으면 끝난 반만 만들고 점수표는 미룸. 못 읽은 글씨가 학생의 절반 넘게 있는 반을 알림(스캔이 옅을 수 있음)
uv run dawoni.py fix        <시험 폴더> --class 반 --teacher 번호,칸,점수,이유 | --rescore 번호,칸 | --rescore-cell 칸
```
AI가 하는 일은 그 사이: 시험지를 읽고 루브릭을 쓰고, 이름을 읽고, 서브에이전트에게 판독·채점 묶음을 맡기고, 강사에게 묻는 것. 명령마다 출력은 `dawoni/logs/`.
`classify.py`(폴더 분류 — 파일마다 사실과 제안, `--apply`는 옮기기만)·`roster.py`(엑셀·CSV 명단 → 반마다 `번호,이름` CSV, 전화번호 등 버림, 사진은 알림만. `--suggest-scans`: 명단의 반 이름 목록과 스캔 파일마다 잇기 제안)·`merge_scans.py`(한 반을 나눠 스캔한 파일을 이어 붙임)·`answer_check.py`(값·부호만 쓰는 단답 칸을 정답과 대어 어긋나면 검토 필요)는 큰 명령이 부른다.

## 낱개 스크립트

한 반(스캔 PDF 하나)을 처리하는 순서 (작업 폴더의 `dawoni/pages/<반>/`에 둔다고 하자):

```
uv run pages.py   <스캔.pdf> -o dawoni/pages/<반>        # 바로 선 쪽 그림 pNNN.png (+ 작은 그림 pNNN_s.png) + pages.json
uv run layout.py  dawoni/pages/<반> [--overlay 폴더]     # 쪽마다 종류와 칸 좌표 → layout_pages.json (--overlay: 찾은 칸을 그린 확인용 그림)
uv run students.py dawoni/pages/<반>/layout_pages.json   # 표지에서 학생을 나눔 → students.json
uv run template.py dawoni/pages/*/layout_pages.json -o dawoni/layout.json   # 시험 양식 + 못 찾은 칸 채움 (--blank: 빈 답안지로 만든 것)
uv run crop.py    dawoni/pages/<반> --page 2 --cell 3-1#2 --scale 1.5 -o 칸.png   # 칸 확대 그림
```

| 스크립트 | 하는 일 |
|---|---|
| `pages.py` | PDF → 쪽 그림. 방향(90° 단위 + 위아래)을 내용으로 판단하고 ±3° 기울기를 바로잡는다. 기본 200dpi. `--pages 1-4`로 일부만 |
| `layout.py` | 바로 선 쪽에서 표의 줄로 칸을 찾는다. 쪽 종류 cover / answer / other(못 찾음 — 지어내지 않는다) |
| `students.py` | 표지 쪽에서 새 학생. 표지 없음·답안 쪽 0장·2장 이상이면 `issues`에 적는다 |
| `template.py` | (`--form 양식.json`이면 양식 우선) 여러 학생의 칸 구조에서 시험 양식(`layout.json`)을 정하고, 구조가 다르거나 일부만 찾은 쪽은 그 쪽의 표 틀에 양식을 맞춰 채운다. 결과는 쪽마다 `resolved`(source: found / template) |
| `crop.py` | 칸 ID(`3-1#2`·`3-1`·`score:3-1`·`name`·`total` …)로 확대 그림(대비 보정, `--no-enhance`로 끔). 소문항 하나에 답안 칸이 여럿이면 `3-1`로 이어 붙여 한 장 |
| `state_lib.py` | 상태 파일(exam.json·classes.json·students/…) 읽기 공통 함수. 모양은 [state.md](../references/state.md) |
| `check.py` | 상태 파일 검사: 모르는 칸 ID·배점 초과·점수 누락·같은 번호·배점 합. 오류면 종료 코드 1 |
| `marked_pdf.py` | 반 하나의 빨간 글씨 채점 답안지 PDF (`--class`, `--font auto|builtin|파일`, `--no-marks`, `--students`, `--report`). 원본 스캔 쪽 위에 글씨만 얹는다. 글꼴은 PC에 깔린 한글 글꼴(저장소에 파일 없음) |
| `scores_xlsx.py` | 엑셀 점수표(전체 요약·반 시트·채점 근거). 합계·평균·석차는 수식 |
| `read_doc.py` | 시험지·해설지(HWP·HWPX·DOCX·PDF) → `text.md`(미주 해설은 달린 문항 뒤에) + `images/` + `meta.json` |
| `bands.py` | 양식의 점수 칸 목록(루브릭 칸 잇기용) |
| `scan_lib.py` | 공통: 그림 읽기/쓰기, 줄 찾기, 기울기, `img_to_pdf()`(쪽 그림 픽셀 → 원래 PDF 포인트. 2단계에서 글씨를 PDF에 얹을 때) |

2단계(출력) — 상태 파일만 읽는다 (AI 없음):

```
uv run check.py       <작업 폴더>
uv run scores_xlsx.py <작업 폴더> -o <시험명>.xlsx
uv run marked_pdf.py  <작업 폴더> --class <반> -o "채점 답안지/<반>_채점답안지.pdf"
```

3단계(시험지·루브릭):

```
uv run read_doc.py <시험지.hwp|hwpx|docx|pdf> -o dawoni/doc/시험지    # text.md + images/ + meta.json (HWP는 converted.hwpx로 바꿔 읽음)
uv run read_doc.py <문서> --probe                                    # meta만 빨리: 형식·쪽 수·글자 층 유무 (파일 분류용)
uv run bands.py   <시험 폴더>                                         # 양식의 점수 칸(band) 목록 — 시험지 소문항과 잇는 데
uv run check.py   <시험 폴더> --rubric                                # exam.json + rubric.json만 검사
```
`read_doc.py`는 python-hwpx(HWP→HWPX·읽기에 필요한 것만 씀)와 pymupdf를 쓴다(Python 3.10 이상). 표·수식·미주·그림은 글 안에 자리를
표시하고, 못 옮긴 것은 조용히 버리지 않고 `[못 옮김: …]`으로 표시해 `meta.json`의 `not_marked`에 센다.

4단계(양식 우선 · 판독 · 확인할 것):

```
uv run blank_form.py  dawoni/pages/*/layout_pages.json -o dawoni/pages/양식     # 빈 답안지가 없을 때: 학생 답안지를 겹쳐 빈 양식 그림 (그 뒤 layout.py로 칸을 읽고 template.py --blank)
uv run form_labels.py dawoni/pages/양식                                         # 칸 머리 글 조각 한 장 labels.png + labels.json
uv run template.py --form dawoni/layout.json dawoni/pages/*/layout_pages.json -o dawoni/layout.json   # 양식 우선: 학생 쪽은 표 바깥 틀만 찾아 양식을 맞춤
uv run names_sheet.py dawoni/pages/<반> -o dawoni/ask/<반>                      # 표지 성명 칸을 번호 붙여 한 장에 (AI가 명단과 대조)
uv run init_students.py <작업 폴더> --class <반> --names …/names_result.json --roster 명단.csv --pages-dir dawoni/pages/<반>   # 이름 결과 → 학생 상태 파일
uv run answer_views.py dawoni/pages/<반> --student N -o dawoni/views/<반> --labels dawoni/pages/양식/labels.json   # 학생 한 명의 판독용 그림(칸 모음) + 빈 칸 목록
uv run merge_transcripts.py <작업 폴더> --class <반>                            # transcripts/<반>/NNN.json → 학생 파일의 transcript
uv run grade_pack.py <작업 폴더> --class <반> [--students 1,3] [--cells 2-A] [--only-needed] -o 묶음.md   # 채점 서브에이전트에게 줄 묶음 글(루브릭 + 판독문)
uv run merge_grades.py <작업 폴더> --class <반> [--teacher 번호,칸,점수,이유] [--rescore 번호,칸]        # grades/<반>/*.json → 학생 파일의 cells(검사 포함)
uv run make_asks.py   <작업 폴더>                                               # 물을 것(이름 미확정·[판독불가]) → dawoni/ask.json + 그림 조각
uv run ask_sheet.py   dawoni/ask.json -o 확인할_것.pdf                          # 번호 붙은 확대 그림 한 장(PDF)
uv run check.py       <작업 폴더> --transcript                                  # 판독 단계 검사
```
| 스크립트 | 하는 일 |
|---|---|
| `blank_form.py` | 답안 쪽은 표의 바깥 틀로, 표지는 점수 칸으로 맞춰 겹쳐 손글씨를 지운 빈 양식 그림(중앙값). 15장보다 적으면 "주의"(손글씨가 옅게 남음) |
| `form_labels.py` | 양식 그림에서 칸마다 인쇄된 머리 글의 자리와 조각 모음 |
| `names_sheet.py` | 표지 성명 칸(+`--with-class` 반명 칸)을 번호 붙여 한두 장에 모은 그림(`--width`·`--per-sheet`·`--cols`) |
| `grade_pack.py` | 채점 묶음 글: 칸마다 정답·기준·인정·흔한 오답·규칙·강사의 답 + 학생마다 판독문·짐작으로 읽은 자리·그림 쪽 번호. 빈 칸은 "자동 0점"으로 따로, 판독문이 빈데 빈 칸 판정에 없는 칸은 "그림 확인". `--only-needed`는 점수 없는 칸·`rescore` 칸만. `cases.json`이 있으면 '앞선 판단(참고)'(첫 반의 줄)으로 붙이고, 서술 칸에는 `elements`(기준 요소별 판단)를 쓰라는 줄을 붙임 |
| `merge_grades.py` | 채점 결과 합치기·검사(점수 범위·0.5 단위, 루브릭에 없는 점수는 검토 필요로, 만점 이유 지움, 빈 칸 자동 0점, 점수 칸 이름(band)도 받음, 다시 채점하면 앞 `ask` 지움). `by: 강사` 칸은 안 덮음. `--teacher`(AI 점수는 `ai_score`에 남김), `--rescore`. |
| `answer_views.py` | 학생 한 명의 판독용 그림: `--mode cells`(기본, 칸을 칸 id와 함께 모음·빈 칸은 뺌) / `page`(답안 쪽 전체 축소). `--width`. 그림은 대비 보정(옅은 글씨를 진하게, `--no-enhance`로 끔) — 빈 칸 판정은 원본으로. 답안 쪽이 둘 이상이면 첫 쪽만 그리고 "주의"(`extra_answer_pages`) |
| `init_students.py` | 이름 판독 결과 + 명단 → 학생 파일. 명단에 하나뿐인 이름만 확정, 아니면 번호 900+학생 번호·`name_confirmed false` |
| `merge_transcripts.py` | 서브에이전트가 쓴 판독문을 학생 파일에 합치고 검사(강사가 고친 칸은 덮어쓰지 않음) |
| `make_asks.py` | 물을 것 목록 `ask.json`과 그림 조각(칸 둘레 3% — 넘친 끝까지, 대비 보정). 이름 미확정 학생 + 채점이 `ask`를 단 칸만(판독 직후엔 이름만). 긴 서술은 `[판독불가]` 자리만 묻는다. 이미 있는 물음은 번호·답을 그대로 둠 |
| `ask_sheet.py` | `ask.json` → 번호 붙은 확대 그림이 든 `확인할_것.pdf` 한 개(답이 있는 물음은 뺌, `--all`) |

시험: 저장소 맨 위에서 `uv run pytest` (가짜 답안지로 시험, `real_data/`가 있으면 실제 스캔 한 쪽 시험도).

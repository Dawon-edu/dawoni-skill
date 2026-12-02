# scripts

결정적인 일만 여기서 한다 — AI에게 좌표와 합계를 맡기지 않는다. Python, `uv run <스크립트> …`로 실행(의존성은 각
스크립트 머리의 인라인 메타데이터). 모두 AI 없이 돌고, 결과는 JSON + 사람이 읽을 한두 줄. 공통 함수는 `scan_lib.py`.
Windows 경로·한글 파일 이름에서 돌도록 그림은 `cv2.imread` 대신 바이트로 읽고 쓴다.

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
| `template.py` | 여러 학생의 칸 구조에서 시험 양식(`layout.json`)을 정하고, 구조가 다르거나 일부만 찾은 쪽은 그 쪽의 표 틀에 양식을 맞춰 채운다. 결과는 쪽마다 `resolved`(source: found / template) |
| `crop.py` | 칸 ID(`3-1#2`·`3-1`·`score:3-1`·`name`·`total` …)로 확대 그림. 소문항 하나에 답안 칸이 여럿이면 `3-1`로 이어 붙여 한 장 |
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
uv run scores_xlsx.py <작업 폴더> -o 결과/점수표.xlsx
uv run marked_pdf.py  <작업 폴더> --class <반> -o 결과/<반>_채점답안지.pdf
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

시험: 저장소 맨 위에서 `uv run pytest` (가짜 답안지로 시험, `real_data/`가 있으면 실제 스캔 한 쪽 시험도).

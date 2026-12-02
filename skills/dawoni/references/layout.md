# 답안지 양식과 칸

읽는 때: 4단계 앞 (답안지 스캔을 처음 받았을 때). 스크립트 쓰는 법은 [../scripts/README.md](../scripts/README.md).

## 순서

1. `pages.py`로 쪽 그림을 만든다 (스캔이 옆으로 누워 있어도 스크립트가 바로 세운다).
2. `layout.py`로 쪽마다 칸을 찾고, `students.py`로 학생을 나눈다(표지 쪽에서 새 학생).
3. `template.py`로 시험 양식(`layout.json`)을 정한다. 빈 답안지가 있으면 그 PDF를 1~2를 거쳐 `--blank`로 넣는다.
   없으면 모든 학생 쪽의 다수 구조가 양식이다. 못 찾은 칸은 양식으로 채우고 `check`에 까닭이 남는다.
4. AI는 칸 ID와 문항·소문항을 잇는다(소문항보다 칸이 많으면 `3-1#1`~`#4`가 한 소문항). 애매하면 강사에게 묻는다.
   좌표는 AI가 만들지 않는다.

## 쪽 종류

- **cover** 표지: 성명·반명·학교 값 칸(`name`·`class`·`school`), 문항 점수 칸(`score:1`…), 총점 자리(`total`).
- **answer** 답안 쪽: 번호 | (소문항 표시) | 답안 | 배점 | 점수 표.
- **other**: 표지도 답안도 아님 — 칸을 지어내지 않는다. `students.py`가 학생의 issues에 적는다.

## 좌표

모두 **바로 세운 쪽 그림의 픽셀**(`pages.json`의 dpi, 기본 200). `[x0, y0, x1, y1]`, 왼쪽 위가 원점.
PDF 위에 글씨를 쓸 때는 `scan_lib.img_to_pdf(쪽 항목, x, y)`로 원래 PDF 쪽의 포인트로 바꾼다.

## 칸 ID (답안 쪽)

문항 번호는 표에서 왼쪽 끝에서 시작하는 가로줄로, 소문항은 점수 칸을 가로지르는 줄로 센다.
- 소문항(band) `3-1` = 3번 문항의 첫 줄. **band는 점수 칸 한 줄**이다 — 답안지의 (1)·(2) 표시와 다를 수 있다
  (이 시험의 3-(2)는 점수 칸 3줄 → band `3-2`·`3-3`·`3-4`). band와 문제의 소문항을 잇는 것은 AI·강사의 몫. 점수 칸과 배점 칸이 하나 딸린다: `score:3-1`, `points:3-1`.
- 답안 칸 `3-1#2` = 그 소문항 안에서 답안 칸 줄로 나뉜 둘째 칸. 한 소문항이 칸 4개 + 점수 1칸이어도 된다.
  (이 시험: `1-1 1-2 2-1 2-2 3-1(칸 4) 3-2 3-3 3-4` — 점수 칸 8개, 엑셀 열 `1-(1) 1-(2) 2-A 2-B 3-(1) 3-(2)결과1~3`과 차례로 대응)

## 파일 모양

`pages.json` (쪽 그림 폴더): `{source, dpi, pages:[{page, file, dpi, size:[W,H], pdf_size:[pt,pt], pdf_rotation, rot_cw, skew, flipped, orient: ok|unsure, kind_hint}]}`
— `rot_cw`는 원본을 시계 방향으로 돌린 각도, `skew`는 이어서 바로잡은 기울기(도), `pdf_rotation`은 PDF 쪽의 /Rotate 값
(`img_to_pdf`가 걷어 내므로 결과 좌표는 pymupdf로 그대로 그릴 수 있다).

`layout_pages.json` (쪽 그림 폴더): `{source, pages:[{page, kind, …, resolved}]}`
- answer: `table:{x:[세로줄 x…], y:[윗변, 머리 밑, 아랫변], rows}`, `bands:[{id, item, points_box, score_box, answers:[{id, box}]}]`
- cover: `score_rows:[{item, box, inferred?}]`, `name_row:{name_box, class_box, school_box}`, `total_slot`
- `resolved`(template.py 뒤): 같은 모양 + `source` found|template (+ `reason` / `filled`). **쓰는 쪽은 resolved를 본다.**

`layout.json` (작업 폴더 `dawoni/`): `{from_blank, answer:{signature, bands:[… *_rel 좌표(표 틀 기준 0~1)], col_offsets}, cover:{score_rows, name_row, total_slot}, check:{<스캔 파일>:{found, template, unresolved, pages:{쪽: 까닭}}}}`

## 실측 (물리 월례평가, 12개 반 스캔 235명 470쪽)

방향 470/470, 학생 나누기 12개 반 모두 엑셀과 일치, 칸 찾기 실패 0 — 수치와 까닭은 [../../../docs/개발_계획.md](../../../docs/개발_계획.md)의 1단계 진행 기록.

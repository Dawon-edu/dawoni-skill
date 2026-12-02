# /// script
# requires-python = ">=3.10"
# dependencies = ["opencv-python-headless", "numpy", "pymupdf", "openpyxl"]
# ///
"""가짜 시험 폴더 만들기 — Windows 등 새 PC에서 다워니가 처음부터 끝까지 도는지 시험할 때 쓴다.

실제 학생·시험 자료가 아니라 코드로 그린 가짜(낙서 답안·'학생1' 같은 이름)다. 강사가 폴더에 파일을 한꺼번에 넣어 둔 것처럼
시험지 PDF 1개 + 가짜 스캔 PDF 2개 + 반 명단 엑셀 1개(시트 2개)를 한 폴더에 만든다.

    uv run tools/make_fake_exam.py <만들 폴더> [--name 가짜시험] [--students 5]

<만들 폴더>/<시험 이름>/ 에 파일이 생긴다. Code 탭에서 <만들 폴더>를 고르고 "가짜시험 채점해 줘"라고 하면 된다.
한글·공백이 든 경로에서도 돌아가야 하므로 이름은 일부러 한글·공백이 든 것이 기본이다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2  # noqa: E402
import fakesheet as fs  # noqa: E402
import openpyxl  # noqa: E402
import pymupdf  # noqa: E402

ROT = {90: cv2.ROTATE_90_CLOCKWISE}


def write_scan_pdf(path: Path, students: int, rot: int = 90) -> None:
    """표지 + 답안 쪽을 학생마다 한 쌍. 스캔처럼 옆으로 돌려 놓는다."""
    doc = pymupdf.open()
    for i in range(students):
        for img in (fs.cover(), fs.sheet(scribble=(i % 2 == 1), seed=i)):
            if rot:
                img = cv2.rotate(img, ROT[rot])
            h, w = img.shape[:2]
            page = doc.new_page(width=w * 72 / 150, height=h * 72 / 150)
            ok, buf = cv2.imencode(".png", img)
            page.insert_image(page.rect, stream=buf.tobytes())
    doc.save(str(path))
    doc.close()


def write_exam_pdf(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    text = ("가짜 시험지 (시험 자료가 아님)\n\n1번 (1) 가짜 문제 하나. 답: 5\n(2) 가짜 문제 둘. 답: 7\n\n2번 가짜 서술형 문제. "
            "해설: 이유를 한 줄로 쓰면 만점.\n\n3번 (1) 가짜 문제. (2) 가짜 문제.\n") * 3
    page.insert_textbox(pymupdf.Rect(50, 50, 550, 750), text, fontsize=10, fontname="helv")
    doc.save(str(path))
    doc.close()


def write_roster(path: Path, classes: dict[str, list[str]]) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for cls, names in classes.items():
        ws = wb.create_sheet(cls)
        ws.append(["번호", "이름"])
        for i, n in enumerate(names, 1):
            ws.append([i, n])
    wb.save(str(path))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", help="강사가 고를 폴더(이 안에 시험 폴더를 만든다)")
    ap.add_argument("--name", default="가짜 시험", help="시험 이름(= 폴더 이름)")
    ap.add_argument("--students", type=int, default=4, help="반마다 학생 수(3 이상 — 양식을 겹쳐 만들려면)")
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ex = Path(a.folder) / a.name
    ex.mkdir(parents=True, exist_ok=True)
    classes = {"가나 1반": [f"학생{i}" for i in range(1, a.students + 1)], "ABC2-B": [f"학생{i}" for i in range(11, 11 + a.students)]}
    write_exam_pdf(ex / "시험지.pdf")
    write_scan_pdf(ex / "g1.pdf", a.students)          # 파일 이름은 반 이름의 단서(약자)
    write_scan_pdf(ex / "abc2b.pdf", a.students)
    write_roster(ex / "반 명단.xlsx", classes)
    print(f"가짜 시험 폴더를 만들었습니다: {ex}")
    print(f"  파일: 시험지.pdf, g1.pdf, abc2b.pdf, 반 명단.xlsx (반 {len(classes)}개, 학생 반마다 {a.students}명)")
    print(f"  Code 탭에서 '{Path(a.folder)}' 폴더를 고르고 '{a.name} 채점해 줘'라고 말하세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

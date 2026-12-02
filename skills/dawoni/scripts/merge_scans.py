# /// script
# requires-python = ">=3.9"
# dependencies = ["pymupdf>=1.24.3"]
# ///
"""한 반을 여러 파일로 나눠 스캔했을 때 차례대로 이어 PDF 하나로 만든다. AI 없음. 원본은 그대로 둔다.

사용: uv run merge_scans.py -o dawoni/scans/<반>.pdf 2_답안지/앞.pdf 2_답안지/뒤.pdf
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    import pymupdf
    out = pymupdf.open()
    for f in a.inputs:
        with pymupdf.open(f) as d:
            out.insert_pdf(d)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    out.save(a.out)
    print(f"스캔 {len(a.inputs)}개를 이어 {out.page_count}쪽: {a.out}")


if __name__ == "__main__":
    main()

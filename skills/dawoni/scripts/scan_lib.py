"""스캔 쪽 그림과 표의 줄 찾기 — 여러 스크립트가 같이 쓰는 함수 (AI 없음).

좌표는 모두 '바로 세운 쪽 그림'의 픽셀이다. 쪽 그림 → PDF 좌표는 img_to_pdf()로 바꾼다.
"""
from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

# ---------- 파일 입출력 (Windows 한글 경로에서 cv2.imread가 실패하므로) ----------


def imread(path, flags=cv2.IMREAD_COLOR):
    data = np.fromfile(str(path), dtype=np.uint8)
    return cv2.imdecode(data, flags)


def imwrite(path, img):
    ext = Path(path).suffix or ".png"
    ok, buf = cv2.imencode(ext, img)
    if not ok:
        raise IOError(f"그림을 쓰지 못함: {path}")
    buf.tofile(str(path))


# ---------- PDF 쪽 → 그림 ----------


def render_page(page, dpi: int):
    """pymupdf 쪽 → BGR 그림 (회전 없이 PDF 그대로)."""
    pix = page.get_pixmap(dpi=dpi, colorspace="rgb", alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def rotate90(img, cw_deg: int):
    """시계 방향으로 90의 배수만큼 돌린다."""
    cw_deg %= 360
    if cw_deg == 0:
        return img
    code = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[cw_deg]
    return cv2.rotate(img, code)


ENHANCE_WHITE = 250   # 바탕을 고른 뒤 이보다 밝은 것은 흰색(잡티·뒷면 비침 지우기). 실측: 옅은 연필 획은 바탕을 고른 뒤 190~247
ENHANCE_GAMMA = 3.0   # 1보다 크면 옅은 획을 진하게 (250 → 흰색, 240 → 약 200, 220 → 약 150)


def enhance(img, white=ENHANCE_WHITE, gamma=ENHANCE_GAMMA):
    """판독·확인용 그림의 대비 보정 (옅은 연필 글씨 대책). 잘라 낸 그림에 건다 — 칸 찾기·빈 칸 판정·채점 답안지 PDF에는 쓰지 않는다.
    ① 종이 바탕을 고르게: 글씨보다 큰 팽창 + 흐림으로 바탕을 어림해 나눈다(그림자·누런 바탕 없애기).
    ② 가장 어두운 쪽(0.5%)을 검정, white 이상을 흰색으로 펴고 감마로 옅은 획을 진하게. 결과는 회색조(BGR 3채널)."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape
    if h < 8 or w < 8:
        return img
    k = max(7, (min(h, w) // 12) | 1)
    bg = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 2)
    flat = np.clip(g.astype(np.float32) / np.maximum(bg.astype(np.float32), 1) * 255, 0, 255)
    black = min(float(np.percentile(flat, 0.5)), white - 60)
    v = np.clip((flat - black) / (white - black), 0, 1) ** gamma * 255
    return cv2.cvtColor(v.astype(np.uint8), cv2.COLOR_GRAY2BGR)


def ink_mask(gray, c=12):
    """잉크(검은 것) = 255. 조명 얼룩에 강하게 적응형 문턱."""
    h, w = gray.shape
    block = max(15, (min(h, w) // 60) | 1)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, c)


def estimate_skew(gray, limit=3.0, step=0.1):
    """작은 기울기(도). 줄이 가장 또렷이 모이는 각도. 반시계 방향이 +."""
    h, w = gray.shape
    s = 900 / max(h, w)
    small = cv2.resize(gray, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    ink = ink_mask(small)
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, 15), np.uint8))  # 짧은 글씨 줄이고 가로줄 위주
    best, best_a = -1.0, 0.0
    sh, sw = ink.shape
    center = (sw / 2, sh / 2)
    angles = np.arange(-limit, limit + 1e-9, step)
    scores = []
    for a in angles:
        m = cv2.getRotationMatrix2D(center, float(a), 1.0)
        r = cv2.warpAffine(ink, m, (sw, sh), flags=cv2.INTER_NEAREST)
        prof = r.sum(axis=1, dtype=np.float64)
        scores.append(float((prof ** 2).sum()))
    scores = np.array(scores)
    if scores.max() <= 0:
        return 0.0
    i = int(scores.argmax())
    return float(angles[i])


def deskew(img, angle):
    if abs(angle) < 0.03:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))


def img_to_pdf(meta, x, y):
    """바로 세운 쪽 그림의 (x, y) 픽셀 → 원래 PDF 쪽의 (x, y) 포인트(왼쪽 위 기준, 1/72인치).

    meta: pages.json의 쪽 항목 (dpi, rot_cw, skew, size[W,H] = 바로 세운 그림, pdf_size[w,h], pdf_rotation).
    돌려주는 좌표는 PDF 쪽의 회전(/Rotate)을 걷어 낸 좌표 — pymupdf의 insert_text·draw_*에 그대로 넣는 좌표다.
    (pdf_size는 보이는 쪽 = page.rect. 원점이 0이 아닌 mediabox는 고려하지 않는다.)
    """
    W, H = meta["size"]
    # 1) 기울기 바로잡기의 역: warpAffine(angle)은 중심 기준 회전
    a = math.radians(meta["skew"])
    cx, cy = W / 2, H / 2
    dx, dy = x - cx, y - cy
    # getRotationMatrix2D(angle)는 반시계 방향 회전을 이미지에 적용 → 점은 이미지 좌표(y 아래)에서
    # [cos a, sin a; -sin a, cos a] 로 간다. 역변환:
    ux = cx + dx * math.cos(a) - dy * math.sin(a)
    uy = cy + dx * math.sin(a) + dy * math.cos(a)
    # 2) 90도 회전의 역 (rot_cw: 원본에 시계 방향으로 rot_cw도 돌려 바로 세웠다)
    rot = meta["rot_cw"] % 360
    pw, ph = meta["pdf_size"]
    k = meta["dpi"] / 72.0
    if rot == 0:
        ox, oy = ux, uy
    elif rot == 90:   # 원본(w0,h0) → 시계 90: 새(x,y) = (h0 - oy, ox), W = h0
        ox, oy = uy, W - ux
    elif rot == 180:
        ox, oy = W - ux, H - uy
    else:             # 270: 새(x,y) = (oy, w0 - ox), H = w0
        ox, oy = H - uy, ux
    vx, vy = ox / k, oy / k   # 보이는 쪽(page.rect) 기준 포인트
    # 3) PDF의 /Rotate를 걷어 낸다 (pymupdf의 그리기 함수는 회전 전 좌표를 받는다)
    prot = meta.get("pdf_rotation", 0) % 360
    if prot == 90:
        return vy, pw - vx
    if prot == 180:
        return pw - vx, ph - vy
    if prot == 270:
        return ph - vy, vx
    return vx, vy


# ---------- 줄 찾기 ----------


def _segments(mask, horizontal: bool, min_len):
    """열린 마스크에서 연결 성분 → 줄 조각 [(pos, a0, a1)] (가로줄: y, x0, x1)."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if horizontal:
            if w < min_len:
                continue
            ys, xs = np.nonzero(labels[y:y + h, x:x + w] == i)
            out.append((float(y + np.median(ys)), float(x), float(x + w)))
        else:
            if h < min_len:
                continue
            ys, xs = np.nonzero(labels[y:y + h, x:x + w] == i)
            out.append((float(x + np.median(xs)), float(y), float(y + h)))
    return out


def _merge(segs, pos_tol, gap_tol):
    """같은 줄 위의 끊어진 조각을 잇는다 (글씨가 줄을 덮은 곳)."""
    segs = sorted(segs)
    merged = []
    for p, a, b in segs:
        for m in merged:
            if abs(m[0] - p) <= pos_tol and a <= m[2] + gap_tol and b >= m[1] - gap_tol:
                n = m[3] + 1
                m[0] = (m[0] * m[3] + p) / n
                m[1], m[2], m[3] = min(m[1], a), max(m[2], b), n
                break
        else:
            merged.append([p, a, b, 1])
    # 연쇄 병합 (조각 순서 때문에 못 이은 것)
    changed = True
    while changed:
        changed = False
        for i in range(len(merged)):
            for j in range(i + 1, len(merged)):
                m, o = merged[i], merged[j]
                if abs(m[0] - o[0]) <= pos_tol and o[1] <= m[2] + gap_tol and o[2] >= m[1] - gap_tol:
                    n = m[3] + o[3]
                    m[0] = (m[0] * m[3] + o[0] * o[3]) / n
                    m[1], m[2], m[3] = min(m[1], o[1]), max(m[2], o[2]), n
                    del merged[j]
                    changed = True
                    break
            if changed:
                break
    return [(m[0], m[1], m[2]) for m in merged]


def find_lines(gray, c=12):
    """가로줄 [(y,x0,x1)], 세로줄 [(x,y0,y1)], 줄 마스크(닫힌 칸 찾기용)."""
    h, w = gray.shape
    ink = ink_mask(gray, c)
    kh = max(25, int(w * 0.02))
    kv = max(25, int(h * 0.02))
    # 아주 약한 기울기·두께를 견디게 수직 방향으로 살짝 부풀린 뒤 길게 열기
    hm = cv2.morphologyEx(cv2.dilate(ink, np.ones((3, 1), np.uint8)), cv2.MORPH_OPEN, np.ones((1, kh), np.uint8))
    vm = cv2.morphologyEx(cv2.dilate(ink, np.ones((1, 3), np.uint8)), cv2.MORPH_OPEN, np.ones((kv, 1), np.uint8))
    hs = _merge(_segments(hm, True, w * 0.04), pos_tol=max(4, h * 0.003), gap_tol=w * 0.03)
    vs = _merge(_segments(vm, False, h * 0.04), pos_tol=max(4, w * 0.003), gap_tol=h * 0.03)
    return hs, vs, hm | vm


def closed_cells(linemask, min_area_frac=0.0004, max_area_frac=0.5):
    """줄로 닫힌 칸(구멍)의 바깥 사각형 [(x0,y0,x1,y1)]. 사각형 꼴만."""
    h, w = linemask.shape
    m = cv2.dilate(linemask, np.ones((5, 5), np.uint8))
    contours, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    if hier is None:
        return out
    for i, c in enumerate(contours):
        if hier[0][i][3] < 0:   # 구멍(안쪽 윤곽)만
            continue
        x, y, cw, ch = cv2.boundingRect(c)
        a = cw * ch
        if a < min_area_frac * w * h or a > max_area_frac * w * h:
            continue
        if cv2.contourArea(c) / a < 0.9:
            continue
        out.append((x - 2, y - 2, x + cw + 2, y + ch + 2))   # 부풀린 만큼 되돌림(대략)
    return out

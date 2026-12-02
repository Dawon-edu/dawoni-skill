"""가짜 답안지 — 코드로 그린 표(번호 | 소문항 | 답안 | 배점 | 점수) + 손글씨 대신 낙서. 실제 자료 아님."""
import cv2
import numpy as np

W, H = 1240, 1754          # 150dpi A4 세로
X = [100, 190, 840, 940, 1060]  # 번호 | 답안 | 배점 | 점수 를 가르는 세로줄 5개
SUB_X = 280                # 3번의 소문항 표시 칸 오른쪽 줄
Y0, HEAD, Y1 = 150, 210, 1650
# 문항1: HEAD~630 (소문항 2), 문항2: 630~1050 (2), 문항3: 1050~1650 (2, 첫 소문항은 답안 4칸)


def sheet(scribble=False, seed=0, answer=True):
    img = np.full((H, W, 3), 255, np.uint8)
    col = (40, 40, 40)
    t = 3
    for x in X:
        cv2.line(img, (x, Y0), (x, Y1), col, t)
    for y in (Y0, HEAD, 630, 1050, Y1):          # 표 윗변·머리 밑·문항 경계: 왼쪽 끝에서 시작
        cv2.line(img, (X[0], y), (X[-1], y), col, t)
    for y in (420, 840, 1300):                   # 소문항 경계: 번호 칸 오른쪽에서 시작
        cv2.line(img, (X[1], y), (X[-1], y), col, t)
    cv2.line(img, (SUB_X, 1050), (SUB_X, Y1), col, t)   # 3번의 소문항 표시 칸 오른쪽 줄
    # 3-(1)의 안쪽 줄 2개 (답안 칸만 가름): 1050~1300 사이
    for y in (1112, 1175, 1237):
        cv2.line(img, (SUB_X, y), (X[2], y), col, 2)
    if scribble:
        rng = np.random.default_rng(seed)
        for _ in range(25):  # 줄을 덮는 짧은 낙서
            x, y = int(rng.integers(120, 1000)), int(rng.integers(160, 1640))
            cv2.line(img, (x, y), (x + int(rng.integers(-40, 40)), y + int(rng.integers(-30, 30))), (160, 0, 0), 3)
        cv2.line(img, (300, 520), (330, 900), (160, 0, 0), 3)      # 답안 칸 안의 세로 낙서 (소문항 표시 칸으로 착각하면 안 됨)
    return img


def cover(with_scores=True):
    img = np.full((H, W, 3), 255, np.uint8)
    col = (40, 40, 40)
    cv2.putText(img, "TITLE", (420, 320), cv2.FONT_HERSHEY_SIMPLEX, 3, (0, 0, 0), 6)
    # 성명·반명·학교: 라벨 + 값 칸 세 쌍 (y 400~480)
    xs = [100, 190, 420, 520, 750, 850, 1100]
    for a, b in zip(xs[::2], xs[1::2]):
        pass
    boxes = [(100, 190), (190, 400), (450, 540), (540, 750), (800, 890), (890, 1130)]
    for a, b in boxes:
        cv2.rectangle(img, (a, 400), (b, 480), col, 3)
    # 점수 칸 3줄 (라벨 + 값)
    for i in range(3):
        y = 700 + i * 70
        cv2.rectangle(img, (850, y), (950, y + 70), col, 3)
        cv2.rectangle(img, (950, y), (1150, y + 70), col, 3)
    cv2.rectangle(img, (100, 950), (1150, 1300), col, 3)   # 주의 사항 큰 칸
    return img

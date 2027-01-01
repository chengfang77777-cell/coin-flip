"""把头像插画变成硬币正面的浮雕。

插画放在 assets/source/claude.webp（不提交）；输出随仓库提交的两张灰度图：
assets/coin/portrait.png 是 16 位高度，assets/coin/portrait-tone.png 是刻线处的做旧深浅。
人物按头发、脸、眼睛、衣服、花、蝴蝶结分区给出高度并隆起，再由线稿刻线、由明暗压出发丝。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage as ndi

F = NDArray[np.float64]
Mask = NDArray[np.bool_]
Points = list[tuple[float, float]]
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "source" / "claude.webp"
OUT = ROOT / "assets" / "coin"
N = 2048
CX, CY, R = 935, 452, 520  # 硬币圆心和半径在插画里的位置（像素）
K = N / (2 * R)
RANGE = 64.0  # 高度图满量程对应的高度

FACE: Points = [(768, 322), (800, 290), (880, 240), (905, 230), (960, 270), (1000, 330), (1010, 380), (1090, 380), (1122, 405), (1095, 450), (1076, 462), (1070, 500), (1071, 590),
                (1000, 612), (930, 600), (920, 580), (880, 587), (868, 584), (850, 562), (830, 545), (805, 520), (792, 490), (784, 440), (774, 400), (766, 375)]
EYES: list[Points] = [[(765, 362), (800, 372), (822, 374), (828, 395), (802, 428), (782, 414), (766, 392)], [(884, 308), (945, 310), (998, 322), (978, 345), (935, 364), (905, 368), (884, 345)]]
EARRINGS: list[Points] = [[(1058, 438), (1084, 436), (1086, 455), (1072, 475), (1066, 510), (1052, 575), (1030, 572), (992, 542), (1040, 490), (1048, 470)],
                          [(804, 534), (832, 538), (830, 560), (804, 620), (785, 614), (758, 590), (800, 568)]]
BODY: Points = [(908, 590), (925, 585), (935, 592), (1000, 606), (1070, 580), (1090, 574), (1085, 610), (1108, 692), (1190, 738), (1290, 775), (1345, 870), (1400, 985), (1450, 1120), (300, 1120), (328, 1005), (400, 948),
                (530, 862), (600, 768), (680, 695), (880, 672), (905, 640)]
FLOWER: Points = [(1095, 110), (1130, 82), (1175, 88), (1205, 108), (1228, 150), (1232, 185), (1218, 235), (1170, 250), (1128, 228), (1098, 185)]
BROOCH: Points = [(960, 735), (1000, 716), (1055, 722), (1085, 760), (1078, 805), (1040, 838), (1000, 832), (955, 790)]
BOW: Points = [(845, 760), (960, 745), (1085, 760), (1165, 755), (1168, 845), (1092, 850), (1148, 965), (1052, 1012), (1022, 850), (950, 998), (862, 940), (940, 845), (880, 855)]
RIBBON: Points = [(1225, 180), (1288, 173), (1283, 232), (1311, 275), (1268, 330), (1262, 300), (1196, 250)]
TAIL: Points = [(1272, 312), (1330, 352), (1380, 445), (1334, 476), (1340, 400), (1322, 362), (1262, 318)]
HAIR: Points = [(640, 160), (690, 90), (800, 30), (930, 28), (925, 60), (1110, 80), (1340, 330), (1345, 480), (1395, 478), (1445, 490), (1445, 600), (1500, 600), (1500, 1088), (60, 1088), (60, 640), (110, 640),
                (210, 520), (230, 470), (290, 470), (330, 600), (600, 596), (580, 440), (590, 240)]


def warp(img: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """裁出硬币覆盖的方形并放大到工作分辨率，超出插画的部分沿边延伸"""
    m = np.float32([[K, 0, N / 2 - CX * K], [0, K, N / 2 - CY * K]])
    return cv2.warpAffine(img, m, (N, N), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def poly(*shapes: Points) -> Mask:
    m = np.zeros((N, N), np.uint8)
    for points in shapes:
        cv2.fillPoly(m, [np.array([[(x - CX) * K + N / 2, (y - CY) * K + N / 2] for x, y in points], np.int32)], 1)
    return m > 0


def morph(m: Mask, op: int, size: int) -> Mask:
    return cv2.morphologyEx(m.astype(np.uint8), op, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))) > 0


def drop_specks(m: Mask, area: int) -> Mask:
    _, label, stat, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    keep = stat[:, cv2.CC_STAT_AREA] >= area
    keep[0] = False
    return keep[label]


def snap(rgb: NDArray[np.uint8], rough: Mask, slack: int) -> Mask:
    """让手工轮廓贴到插画里真正的边缘上，只在轮廓两侧 slack 像素内移动"""
    ys, xs = np.where(rough)
    pad = slack * 3
    box = np.s_[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    part = rough[box]
    near = morph(part, cv2.MORPH_DILATE, slack * 2 + 1)
    core = morph(part, cv2.MORPH_ERODE, slack * 2 + 1)
    label = np.where(core, cv2.GC_FGD, np.where(near, np.where(part, cv2.GC_PR_FGD, cv2.GC_PR_BGD), cv2.GC_BGD)).astype(np.uint8)
    cv2.grabCut(rgb[box].copy(), label, None, np.zeros((1, 65)), np.zeros((1, 65)), 2, cv2.GC_INIT_WITH_MASK)
    got = (label == cv2.GC_FGD) | (label == cv2.GC_PR_FGD)
    out = np.zeros_like(rough)
    out[box] = drop_specks(morph(morph(got, cv2.MORPH_OPEN, 5), cv2.MORPH_CLOSE, 7), 400)
    return out


def regions(rgb: NDArray[np.uint8]) -> dict[str, Mask]:
    hsv = cv2.cvtColor(cv2.medianBlur(rgb, 5), cv2.COLOR_RGB2HSV)
    h, s, v = (hsv[..., i].astype(int) for i in range(3))
    warm = (h < 22) | (h > 172)
    rough = {"flower": poly(FLOWER), "brooch": poly(BROOCH), "bow": poly(BOW), "ribbon": poly(RIBBON, TAIL), "earring": poly(*EARRINGS)}
    with ThreadPoolExecutor(5) as pool:
        m = dict(zip(rough, pool.map(lambda r: snap(rgb, r, 9), rough.values())))
    m["eye"] = poly(*EYES)
    face, body = poly(FACE), poly(BODY)
    over_face = face & warm & (s > 142) & ~m["eye"]
    over_body = body & warm & (s > 150) & (v > 70) & poly([(1100, 690), (1500, 690), (1500, 1088), (1395, 1000), (1330, 850), (1290, 800), (1225, 830), (1165, 770)])
    around = poly(HAIR) & ~face & ~body & (((s > 34) & (h < 28)) | (v < 190))
    hair = drop_specks(morph(around | drop_specks(over_face, 260) | drop_specks(over_body, 500), cv2.MORPH_CLOSE, 5), 700)
    hair = ~drop_specks(~hair, 260)  # 补上发丝高光造成的小洞
    m["hair"] = hair
    m["face"] = face & ~hair
    m["body"] = body & ~hair
    return m


def dome(m: Mask, reach: float) -> F:
    """从轮廓向内隆起，0~1"""
    d = np.clip(ndi.distance_transform_edt(m) / reach, 0, 1)
    return np.sqrt(1 - (1 - d) ** 2)


def relief() -> tuple[F, F]:
    rgb = warp(np.asarray(Image.open(SRC).convert("RGB")))
    gray = cv2.bilateralFilter(cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0], 9, 28, 5)
    lum = gray.astype(float) / 255
    hat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))).astype(float) / 255
    ink = np.clip((hat - 0.045) / 0.20, 0, 1)
    fine = np.clip((ndi.gaussian_filter(lum, 2.5) - ndi.gaussian_filter(lum, 14)) / 0.12, -1, 1)
    wide = np.clip((ndi.gaussian_filter(lum, 8) - ndi.gaussian_filter(lum, 40)) / 0.16, -1, 1)
    dark = np.clip((0.60 - lum) / 0.30, 0, 1)
    sat = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)[..., 1], (0, 0), 3).astype(float)
    iris = np.maximum(dark, 0.62 * np.clip((sat - 125) / 40, 0, 1))  # 瞳孔颜色亮，按饱和度找出来压深
    m = regions(rgb)
    yy, xx = np.mgrid[0:N, 0:N]
    px, py = (xx - N / 2) / K + CX, (yy - N / 2) / K + CY
    head = np.sqrt(np.clip(1 - ((px - 950) / 420) ** 2 - ((py - 300) / 330) ** 2, 0, 1))
    h, tone = np.zeros((N, N)), np.zeros((N, N))

    def put(name: str, z: F, shade: F) -> None:
        a = np.clip(ndi.distance_transform_edt(m[name]) / 2.5, 0, 1)
        h[:] = h * (1 - a) + z * a
        tone[:] = tone * (1 - a) + shade * a

    face_line = ink * np.clip((0.62 - lum) / 0.12, 0, 1)
    cloth_line = ink * np.clip((0.66 - lum) / 0.14, 0, 1)  # 衣服上的光斑不算线条
    put("body", 5 + 7 * dome(m["body"], 130) - 6 * cloth_line, 0.75 * cloth_line)
    put("face", 8 + 11 * head + 4 * dome(m["face"], 60) - 7 * face_line, face_line)
    put("eye", 9 + 11 * head + 3 * dome(m["eye"], 26) - 7 * iris, iris)
    put("hair", 6 + 13 * head + 7 * dome(m["hair"], 30) + 5 * fine + 4 * wide - 5 * ink, np.clip(0.13 + 0.65 * ink + 0.28 * np.clip(-fine, 0, 1) + 0.20 * np.clip(-wide, 0, 1), 0, 1))
    put("earring", 21 + 6 * dome(m["earring"], 24) + 4 * fine - 6 * ink, 0.8 * ink)
    put("ribbon", 15 + 6 * dome(m["ribbon"], 26) + 3 * wide - 5 * ink, 0.3 * dark + 0.5 * ink)
    put("bow", 17 + 8 * dome(m["bow"], 36) + 4 * wide, 0.42 * dark)
    put("brooch", 24 + 7 * dome(m["brooch"], 50) + 5 * fine - 6 * ink, 0.8 * ink)
    put("flower", 27 + 9 * dome(m["flower"], 80) + 5 * fine - 7 * ink, 0.8 * ink)
    return ndi.gaussian_filter(np.maximum(h, 0), 1.3), ndi.gaussian_filter(tone, 1.0)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    height, patina = relief()
    Image.fromarray((np.clip(height / RANGE, 0, 1) * 65535).astype(np.uint16)).save(OUT / "portrait.png")
    Image.fromarray((np.clip(patina, 0, 1) * 255).astype(np.uint8)).save(OUT / "portrait-tone.png", optimize=True)

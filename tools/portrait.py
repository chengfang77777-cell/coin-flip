"""把头像插画变成硬币正面的浮雕：portrait.py [人物…]，不带参数时全部生成。

插画放在 assets/source/<人物>.webp（不提交）；输出随仓库提交。人物分区见 characters.py。
assets/coin/<人物>.png 是 16 位高度，<人物>-color.webp 是颜料颜色，<人物>-ink.png 的三个通道是做旧深浅、颜料浓度和点缀范围。
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage as ndi

from characters import CHARACTERS, Character, Layer, Mask, Points

F = NDArray[np.float64]
ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "source"
OUT = ROOT / "assets" / "coin"
N = 2048
RANGE = 64.0  # 高度图满量程对应的高度
PAINT = 0.94  # 人物上色的浓度，留一点金属底


def morph(m: Mask, op: int, size: int) -> Mask:
    return cv2.morphologyEx(m.astype(np.uint8), op, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))) > 0


def drop_specks(m: Mask, area: int) -> Mask:
    _, label, stat, _ = cv2.connectedComponentsWithStats(m.astype(np.uint8))
    keep = stat[:, cv2.CC_STAT_AREA] >= area
    keep[0] = False
    return keep[label]


def dome(m: Mask, reach: float) -> F:
    """从轮廓向内隆起，0~1"""
    d = np.clip(ndi.distance_transform_edt(m) / reach, 0, 1)
    return np.sqrt(1 - (1 - d) ** 2)


class Canvas:
    """裁出硬币覆盖的方形并放大到工作分辨率，超出插画的部分沿边延伸"""

    def __init__(self, name: str, who: Character) -> None:
        cx, cy = who.center
        self.k = N / (2 * who.radius)
        self.cx, self.cy = cx, cy
        img = np.asarray(Image.open(SRC / f"{name}.webp").convert("RGB"))
        m = np.float32([[self.k, 0, N / 2 - cx * self.k], [0, self.k, N / 2 - cy * self.k]])
        self.rgb = cv2.warpAffine(img, m, (N, N), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        hsv = cv2.cvtColor(cv2.medianBlur(self.rgb, 5), cv2.COLOR_RGB2HSV)
        self.h, self.s, self.v = (hsv[..., i].astype(int) for i in range(3))

    def poly(self, shapes: list[Points]) -> Mask:
        m = np.zeros((N, N), np.uint8)
        for points in shapes:
            cv2.fillPoly(m, [np.array([[(x - self.cx) * self.k + N / 2, (y - self.cy) * self.k + N / 2] for x, y in points], np.int32)], 1)
        return m > 0

    def snap(self, rough: Mask, slack: int) -> Mask:
        """让手工轮廓贴到插画里真正的边缘上，只在轮廓两侧 slack 像素内移动"""
        ys, xs = np.where(rough)
        pad = slack * 3
        box = np.s_[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
        part = rough[box]
        near = morph(part, cv2.MORPH_DILATE, slack * 2 + 1)
        core = morph(part, cv2.MORPH_ERODE, slack * 2 + 1)
        label = np.where(core, cv2.GC_FGD, np.where(near, np.where(part, cv2.GC_PR_FGD, cv2.GC_PR_BGD), cv2.GC_BGD)).astype(np.uint8)
        cv2.grabCut(self.rgb[box].copy(), label, None, np.zeros((1, 65)), np.zeros((1, 65)), 2, cv2.GC_INIT_WITH_MASK)
        got = (label == cv2.GC_FGD) | (label == cv2.GC_PR_FGD)
        out = np.zeros_like(rough)
        out[box] = drop_specks(morph(morph(got, cv2.MORPH_OPEN, 5), cv2.MORPH_CLOSE, 7), 400)
        return out

    def mask(self, layer: Layer) -> Mask:
        out = np.zeros((N, N), bool)
        for part in layer.parts:
            m = self.poly(part.shapes)
            if part.minus:
                m &= ~self.poly(part.minus)
            if part.snap or layer.snap:
                m = self.snap(m, part.snap or layer.snap)
            if part.pick:
                m &= part.pick(self.h, self.s, self.v)
            out |= drop_specks(m, part.specks) if part.specks else m
        if layer.close:
            out = morph(out, cv2.MORPH_CLOSE, layer.close)
        if layer.specks:
            out = drop_specks(out, layer.specks)
        return ~drop_specks(~out, layer.holes) if layer.holes else out


def relief(name: str) -> tuple[F, F, F, F, F]:
    """返回高度、做旧深浅、颜料颜色、颜料浓度、点缀范围"""
    who = CHARACTERS[name]()
    c = Canvas(name, who)
    gray = cv2.bilateralFilter(cv2.cvtColor(c.rgb, cv2.COLOR_RGB2LAB)[..., 0], 9, 28, 5)
    lum = gray.astype(float) / 255
    hat = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (19, 19))).astype(float) / 255
    ink = np.clip((hat - 0.045) / 0.20, 0, 1)
    fine = np.clip((ndi.gaussian_filter(lum, 2.5) - ndi.gaussian_filter(lum, 14)) / 0.12, -1, 1)
    wide = np.clip((ndi.gaussian_filter(lum, 8) - ndi.gaussian_filter(lum, 40)) / 0.16, -1, 1)
    dark = np.clip((0.60 - lum) / 0.30, 0, 1)
    sat = cv2.GaussianBlur(cv2.cvtColor(c.rgb, cv2.COLOR_RGB2HSV)[..., 1], (0, 0), 3).astype(float)
    yy, xx = np.mgrid[0:N, 0:N]
    px, py = (xx - N / 2) / c.k + c.cx, (yy - N / 2) / c.k + c.cy
    hx, hy, hw, hh = who.head
    head = np.sqrt(np.clip(1 - ((px - hx) / hw) ** 2 - ((py - hy) / hh) ** 2, 0, 1))
    height, tone, paint, key, lift = (np.zeros((N, N)) for _ in range(5))
    for layer in who.layers:
        m = c.mask(layer)
        line = ink * np.clip((layer.light_gate - lum) / 0.13, 0, 1) if layer.light_gate else ink
        shade = layer.tone + layer.shade * line + layer.dark * dark
        if layer.eye:
            iris = layer.iris(c.h, c.s, c.v) if layer.iris else m
            line = np.maximum(dark, 0.62 * iris)
            shade = np.where(iris, 0.5 * ink, np.clip((0.42 - lum) / 0.2, 0, 1))
        if layer.fine:
            shade = shade + 0.056 * layer.fine * np.clip(-fine, 0, 1) + 0.05 * layer.wide * np.clip(-wide, 0, 1)
        z = layer.base + layer.head * head + layer.rise * dome(m, layer.reach) + layer.fine * fine + layer.wide * wide - layer.line * line
        a = np.clip(ndi.distance_transform_edt(m) / 2.5, 0, 1)
        if layer.fade:
            a = a * np.clip((py - layer.fade[0]) / (layer.fade[1] - layer.fade[0]), 0, 1)
        height = np.maximum(height, z * a) if layer.merge else height * (1 - a) + z * a
        lift = lift * (1 - a) + layer.lift * a
        tone = tone * (1 - a) + np.clip(shade, 0, 1) * a
        paint = np.maximum(paint, PAINT * a)
        spot = np.zeros((N, N))
        if layer.accent:
            pick = layer.iris if layer.eye else layer.accent_if
            on = m & pick(c.h, c.s, c.v) if pick else m
            spot = np.clip(ndi.gaussian_filter(morph(on, cv2.MORPH_CLOSE, 5).astype(float), 1.5) * 1.3 - 0.15, 0, 1)
        key = key * (1 - a) + spot * a
    # 颜料取插画原色，提高饱和度和亮度，缩小后仍然醒目
    hsv = cv2.cvtColor(cv2.bilateralFilter(c.rgb, 9, 30, 5).astype(np.float32) / 255, cv2.COLOR_RGB2HSV)
    hsv[..., 1] = np.clip(hsv[..., 1] * who.vivid, 0, 1)
    hsv[..., 2] = np.clip(hsv[..., 2], 0, 1) ** who.gamma
    tint = np.ones((N, N, 3))
    for layer in who.layers:
        if layer.sheen:
            pale = np.clip((0.42 - hsv[..., 1]) / 0.25, 0, 1) * np.clip((hsv[..., 2] - 0.75) / 0.15, 0, 1) * c.mask(layer)
            tint = 1 - 0.6 * ndi.gaussian_filter(pale, 1.5)[..., None] * (1 - np.array(layer.sheen))
        if layer.eye:
            hsv[..., 2] = np.where(c.mask(layer), np.clip(hsv[..., 2] * 1.25, 0, 1), hsv[..., 2])
    color = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB).astype(float) * tint
    if lift.any():
        # 大块明暗压向亮处，细节的明暗略加强；越亮的地方颜色越淡
        # 背光的白色在插画里偏青，补回红色才是白的
        cyan = np.clip(np.minimum(color[..., 1], color[..., 2]) - color[..., 0], 0, None)
        color[..., 0] += 0.6 * cyan * (lift > 0)
        value = color.max(-1)
        base = ndi.gaussian_filter(value, 26)
        goal = np.clip(base + (1 - base) * lift + 2.0 * (value - base), 0.05, 1)
        fade = np.clip((goal - value) * 0.6, 0, 0.6)[..., None]
        bright = color * (goal / np.maximum(value, 0.05))[..., None]
        color = np.where(lift[..., None] > 0, bright * (1 - fade) + goal[..., None] * fade, color)
    return ndi.gaussian_filter(np.maximum(height, 0), 1.3), ndi.gaussian_filter(tone, 1.0), color, paint, key


def u8(a: F) -> NDArray[np.uint8]:
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def save(name: str) -> str:
    height, tone, color, paint, key = relief(name)
    OUT.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(height / RANGE, 0, 1) * 65535).astype(np.uint16)).save(OUT / f"{name}.png")
    # 只保留上色处的颜色，其余填黑，文件更小
    keep = ndi.maximum_filter(paint, 9)[..., None] > 0.02
    Image.fromarray(u8(color * keep)).save(OUT / f"{name}-color.webp", quality=92, method=4)
    Image.fromarray(np.dstack([u8(tone), u8(paint), u8(key)])).save(OUT / f"{name}-ink.png", optimize=True)
    return name


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        print(*pool.map(save, sys.argv[1:] or CHARACTERS))

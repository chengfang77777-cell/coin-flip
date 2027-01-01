"""硬币贴图：bake_coins.py [人物…]。正面是人物头像（见 portrait.py），反面是各自的标志图案，由代码造型。

claude 像素小螃蟹，deepseek 小鲸鱼与海浪，gemini 一对猫爪与星星，gpt 白龙戏珠。
画布以硬币圆心为原点、半径为 1，x 向右、y 向上。每款输出 2048×1088 的图集：
上方 1024 行左半正面、右半反面，底部 64 行是币边滚字；另有一张设置页用的缩略图。
"""
from __future__ import annotations

import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

F = NDArray[np.float32]
XY = tuple[float, float]
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "coin"
PORTRAIT = ROOT / "assets" / "coin"
PREVIEW = ROOT / "assets" / "preview"
FONTS = "C:/Windows/Fonts/"
FONT = "Futura Md BT Medium.ttf"
DEPTH = 0.55  # 纹路深浅，越大越深
RANGE = 64.0  # 与 portrait.py 的高度量程一致
N = 2048  # 工作分辨率，最后缩小一半
EDGE_ROWS = 64
YY, XX = np.mgrid[0:N, 0:N]
X: F = ((XX + 0.5) / N * 2 - 1).astype(np.float32)
Y: F = (1 - (YY + 0.5) / N * 2).astype(np.float32)
del XX, YY


def rgb(code: str) -> F:
    return np.array([int(code[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255


def mix(a: F, b: F, t: F) -> F:
    """按 0~1 的图在两种颜色之间过渡"""
    t = np.clip(t, 0, 1)[..., None]
    return a * (1 - t) + b * t


def bounds(mask: F) -> tuple[slice, slice]:
    """mask 非零部分的外框，四周多留几个像素"""
    rows, cols = np.flatnonzero(mask.any(1)), np.flatnonzero(mask.any(0))
    if not len(rows):
        return slice(0, 1), slice(0, 1)
    return slice(max(0, rows[0] - 3), rows[-1] + 4), slice(max(0, cols[0] - 3), cols[-1] + 4)


class Relief:
    """逐层叠放的浮雕：高度（单位：工作像素）、做旧深浅、颜料颜色和浓度。"""

    def __init__(self) -> None:
        self.h: F = np.zeros((N, N), np.float32)
        self.tone: F = np.zeros((N, N), np.float32)
        self.color: F = np.zeros((N, N, 3), np.float32)
        self.paint: F = np.zeros((N, N), np.float32)
        self.key: F = np.zeros((N, N), np.float32)  # “点缀”上色时也要保留颜色的部分

    def put(self, mask: F, z: F | float, color: F | None = None, paint: F | float = 1.0, tone: F | float = 0.0, key: float = 1.0) -> None:
        """在 mask（0~1）内换成新的高度和颜色。只处理图形所在的小块"""
        box = bounds(mask)

        def cut(v: F | float) -> F | float:
            return v[box] if isinstance(v, np.ndarray) and v.shape[:2] == (N, N) else v

        m = mask[box]
        self.h[box] = self.h[box] * (1 - m) + cut(z) * m
        self.tone[box] = self.tone[box] * (1 - m) + cut(tone) * m
        self.paint[box] = self.paint[box] * (1 - m) + (0 if color is None else cut(paint)) * m
        self.key[box] = self.key[box] * (1 - m) + (0 if color is None else key) * m
        if color is not None:
            self.color[box] = np.where((m > 0.02)[..., None], cut(color), self.color[box])

    def dye(self, mask: F, color: F, paint: float = 1.0) -> None:
        """只上色，不改高度"""
        self.color = np.where((mask > 0.02)[..., None], color, self.color)
        self.paint = np.maximum(self.paint * (1 - mask), mask * paint)

    def blade(self, pts: list[tuple[float, float]], width: float, base: float, rise: float, *, groove: float = 0.35,
              tip: float = 0.55, root: float = 0.45, veins: int = 0) -> None:
        """沿贝塞尔中线铺一片花瓣或叶片：两侧卷起、中间凹，靠近尖端收窄；后画的盖住先画的。"""
        p = np.array(pts, float)
        t = np.linspace(0, 1, 42)[:, None]
        if len(p) == 3:
            c = (1 - t) ** 2 * p[0] + 2 * t * (1 - t) * p[1] + t**2 * p[2]
        else:
            c = (1 - t) ** 3 * p[0] + 3 * t * (1 - t) ** 2 * p[1] + 3 * t**2 * (1 - t) * p[2] + t**3 * p[3]
        pad = width * 1.3
        x0, x1 = np.searchsorted(X[0], [c[:, 0].min() - pad, c[:, 0].max() + pad])
        y0, y1 = np.searchsorted(-Y[:, 0], [-(c[:, 1].max() + pad), -(c[:, 1].min() - pad)])
        gx, gy = X[y0:y1, x0:x1], Y[y0:y1, x0:x1]
        best = np.full(gx.shape, 9.0)
        bt = np.zeros(gx.shape)
        side = np.ones(gx.shape)
        for i in range(len(c) - 1):
            a, b = c[i], c[i + 1]
            d = b - a
            L2 = float(d @ d) + 1e-12
            s = np.clip(((gx - a[0]) * d[0] + (gy - a[1]) * d[1]) / L2, 0, 1)
            ex, ey = gx - (a[0] + s * d[0]), gy - (a[1] + s * d[1])
            dist = np.hypot(ex, ey)
            m = dist < best
            best[m] = dist[m]
            bt[m] = ((i + s) / (len(c) - 1))[m]
            side[m] = np.sign(d[0] * ey - d[1] * ex)[m]
        w = width * np.minimum(1, (bt / root + 0.25) ** 0.8) * np.sqrt(np.clip((1 - bt) / (1 - tip), 0, 1) + 1e-4)
        w = np.maximum(w, 1e-4)
        u = best / w
        inside = np.clip((1 - u) * w * N / 2 / 1.5, 0, 1)
        lip = 1 - groove * (1 - np.clip(u, 0, 1) ** 2)
        round_off = np.sqrt(np.clip(1 - np.clip(u, 0, 1) ** 6, 0, 1))
        z = base + rise * lip * round_off * (0.72 + 0.28 * np.sin(np.pi * np.clip(bt * 0.9 + 0.1, 0, 1)))
        if veins:
            z -= rise * 0.34 * np.exp(-((best / 0.0062) ** 2))
            phase = (bt * veins - u * 0.55) % 1.0
            z -= rise * 0.20 * np.exp(-(((phase - 0.5) / 0.085) ** 2)) * (u < 0.92) * (bt < 0.93)
        view = self.h[y0:y1, x0:x1]
        view[:] = np.where(inside > 0, view * (1 - inside) + z * inside, view)


def polar(radius: float, deg: float) -> tuple[float, float]:
    t = np.deg2rad(deg)
    return float(radius * np.sin(t)), float(radius * np.cos(t))


MAPLE = [(0.0, 1.0), (0.09, 0.80), (0.20, 0.85), (0.155, 0.57), (0.20, 0.53), (0.36, 0.72), (0.42, 0.62), (0.63, 0.67), (0.56, 0.50), (0.66, 0.42), (0.43, 0.25), (0.47, 0.13), (0.20, 0.12), (0.02, 0.07)]
VEINS = [((0.0, 0.05), (0.0, 0.93)), ((0.0, 0.14), (0.55, 0.60)), ((0.0, 0.14), (-0.55, 0.60)), ((0.0, 0.08), (0.42, 0.17)), ((0.0, 0.08), (-0.42, 0.17)), ((0.0, 0.48), (0.16, 0.78)), ((0.0, 0.48), (-0.16, 0.78)),
         ((0.27, 0.365), (0.55, 0.43)), ((-0.27, 0.365), (-0.55, 0.43))]


def maple(r: Relief, x: float, y: float, size: float, turn: float, base: float) -> None:
    """一片枫叶，(x, y) 是叶柄与叶片相接处，turn 是叶尖朝向"""
    t = np.deg2rad(turn)

    def at(u: float, v: float) -> tuple[float, float]:
        return float(x + size * (u * np.cos(t) + v * np.sin(t))), float(y + size * (-u * np.sin(t) + v * np.cos(t)))

    m = polygon([at(u, v) for u, v in MAPLE] + [at(-u, v) for u, v in reversed(MAPLE)])
    d = dist(m)
    z = base + 11 * np.sqrt(np.clip(1 - (1 - np.clip(d / 46, 0, 1)) ** 2, 0, 1))
    vein = Image.new("L", (N, N), 0)
    draw = ImageDraw.Draw(vein)
    for p, q in VEINS:
        draw.line([((c[0] + 1) / 2 * N, (1 - c[1]) / 2 * N) for c in (at(*p), at(*q))], fill=255, width=7)
    z -= ndi.gaussian_filter(np.asarray(vein, np.float32) / 255, 2.0) * 7
    r.put(np.clip(d / 2, 0, 1), z)


def polygon(points: list[tuple[float, float]]) -> F:
    im = Image.new("L", (N, N), 0)
    ImageDraw.Draw(im).polygon([((x + 1) / 2 * N, (1 - y) / 2 * N) for x, y in points], fill=255)
    return np.asarray(im, np.float32) / 255


def dist(mask: F) -> F:
    """到轮廓的内部距离（工作像素）"""
    box = bounds(mask)
    out = np.zeros((N, N), np.float32)
    out[box] = ndi.distance_transform_edt(mask[box] > 0.5)
    return out


def tube(points: list[XY], widths: list[float], open_steps: int = 40) -> tuple[F, F, F, F]:
    """沿开放曲线的一根管子，宽度随曲线变化。返回内部距离、沿线位置 0~1、横向位置 -1~1（左正右负）、沿线长度"""
    p = np.array([points[0], *points, points[-1]], float)
    w = np.array([widths[0], *widths, widths[-1]], float)
    t = np.linspace(0, 1, open_steps, endpoint=False)[:, None]
    rows, ws = [], []
    for i in range(1, len(p) - 2):
        a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
        rows.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3))
        ws.append(w[i] * (1 - t[:, 0]) + w[i + 1] * t[:, 0])
    line, width = np.concatenate(rows), np.concatenate(ws)
    pad = width.max() + 0.01
    hit = ((X > line[:, 0].min() - pad) & (X < line[:, 0].max() + pad) & (Y > line[:, 1].min() - pad) & (Y < line[:, 1].max() + pad)).astype(np.float32)
    box = bounds(hit)
    gx, gy = X[box], Y[box]
    near, idx = cKDTree(line).query(np.stack([gx.ravel(), gy.ravel()], 1), workers=2)
    near, idx = near.reshape(gx.shape), idx.reshape(gx.shape)
    tang = np.gradient(line, axis=0)
    tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-9
    side = np.sign(tang[idx, 0] * (gy - line[idx, 1]) - tang[idx, 1] * (gx - line[idx, 0]))
    step = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    out = [np.zeros((N, N), np.float32) for _ in range(4)]
    out[0][box] = np.clip(width[idx] - near, 0, None) * N / 2
    out[1][box] = idx / (len(line) - 1)
    out[2][box] = side * np.clip(near / np.maximum(width[idx], 1e-4), 0, 1)
    out[3][box] = step[idx]
    return out[0], out[1], out[2], out[3]


def soft(d: F) -> F:
    """由内部距离得到带抗锯齿的遮罩"""
    return np.clip(d / 2, 0, 1)


def round_up(d: F, reach: float) -> F:
    return np.sqrt(np.clip(1 - (1 - np.clip(d / reach, 0, 1)) ** 2, 0, 1))


def smooth(points: list[XY], steps: int = 24) -> list[XY]:
    """过所有点的闭合光滑曲线"""
    p = np.array(points, float)
    t = np.linspace(0, 1, steps, endpoint=False)[:, None]
    out = []
    for i in range(len(p)):
        a, b, c, d = p[i - 1], p[i], p[(i + 1) % len(p)], p[(i + 2) % len(p)]
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3))
    return [(float(x), float(y)) for x, y in np.concatenate(out)]


def move(points: list[XY], x: float, y: float, size: float = 1.0, turn: float = 0.0) -> list[XY]:
    """缩放、顺时针转 turn 度、再平移"""
    t = np.deg2rad(turn)
    return [(float(x + size * (u * np.cos(t) + v * np.sin(t))), float(y + size * (-u * np.sin(t) + v * np.cos(t)))) for u, v in points]


def stroke(points: list[XY], width: float) -> F:
    im = Image.new("L", (N, N), 0)
    ImageDraw.Draw(im).line([((x + 1) / 2 * N, (1 - y) / 2 * N) for x, y in points], fill=255, width=round(width * N / 2), joint="curve")
    return np.asarray(im, np.float32) / 255


def ellipse(x: float, y: float, a: float, b: float, turn: float = 0.0) -> list[XY]:
    return move([(a * np.cos(t), b * np.sin(t)) for t in np.linspace(0, 2 * np.pi, 120, endpoint=False)], x, y, 1, turn)


def star(r: Relief, x: float, y: float, size: float, base: float, color: F, turn: float = 0.0) -> None:
    """四角星，像切面宝石：中间高、四条棱"""
    pts = []
    for i in range(8):
        a = i * np.pi / 4
        k = (1.0 if i % 4 == 0 else 0.72) if i % 2 == 0 else 0.27
        pts.append((k * np.sin(a), k * np.cos(a)))
    d = dist(polygon(move(pts, x, y, size, turn)))
    r.put(soft(d), base + 17 * np.clip(d / (size * N * 0.085), 0, 1), color)


def border(radius: float = 0.925, count: int = 120) -> F:
    """贴着币缘的一圈珠点"""
    a = np.arctan2(X, Y) / (2 * np.pi) * count
    off = (a - np.round(a)) / count * 2 * np.pi * radius
    d = np.hypot(off, np.hypot(X, Y) - radius) / 0.0165
    return 11 * np.sqrt(np.clip(1 - d**2, 0, 1))


def inside(radius: float) -> F:
    return np.clip((radius - np.hypot(X, Y)) * N / 2 / 3, 0, 1)


def dahlia(r: Relief, cx: float, cy: float, size: float, base: float) -> None:
    """正面朝上的大丽花，花瓣按黄金角排布，由外向内一层层叠高"""
    count = 60
    for i in range(count):
        k = 1 - i / (count - 1)  # 外圈 1，花心 0
        a = i * 180 * (3 - 5**0.5)
        reach = 0.08 + 0.92 * (1 - (1 - k) ** 1.45)
        width = 0.05 + 0.12 * (1 - (1 - k) ** 1.5)
        d = dist(polygon(move(smooth([(-width, 0.45), (-width * 0.75, 0.75), (0.0, 1.0), (width * 0.75, 0.75), (width, 0.45), (0.0, 0.1)], 10), cx, cy, size * reach, a)))
        r.put(soft(d), base + 9 * (1 - k) + 6 * round_up(d, 12), mix(rgb("F7B92E"), rgb("E23F14"), np.full((N, N), k * 1.6 - 0.1, np.float32)))


def claude() -> Relief:
    """沙滩上的像素小螃蟹，头上别着她的大丽花"""
    r = Relief()
    clay, sand, deep = rgb("D97757"), rgb("F3CF8E"), rgb("E3AC5E")
    # 沙滩：像素台阶状的边缘，和螃蟹同一种画法
    cell = 0.0715
    level = -0.43 + cell * 0.5 * np.round(1.3 * np.sin(np.clip(X, -0.7, 0.7) * 7.0 + 0.6))
    depth = (level - Y) * N / 2
    dots = np.zeros((N, N), np.float32)
    rng = np.random.default_rng(3)
    for _ in range(46):
        x, y = rng.uniform(-0.75, 0.75), rng.uniform(-0.84, -0.53)
        k = cell * rng.choice([0.22, 0.30])
        dots = np.maximum(dots, polygon([(x - k, y - k), (x + k, y - k), (x + k, y + k), (x - k, y + k)]))
    r.put(np.clip(depth / 2, 0, 1), 4 + 6 * np.clip(depth / 10, 0, 1) - 3 * dots, mix(sand, deep, np.maximum(dots, (np.round((-0.46 - Y) / 0.10) * 0.22).astype(np.float32))), 0.94, key=0)
    # 螃蟹：宽 16 格、高 10 格，左右两只小钳、四条腿、两只竖条眼睛
    body = np.zeros((10, 16), bool)
    body[0:8, 2:14] = True
    body[4:6, :] = True
    for c in (3, 5, 10, 12):
        body[8:10, c] = True
    eyes = np.zeros_like(body)
    eyes[2:4, [4, 11]] = True
    col = np.floor((X + 8 * cell) / cell).astype(int)
    row = np.floor((0.235 - Y) / cell).astype(int)
    valid = (col >= 0) & (col < 16) & (row >= 0) & (row < 10)
    shape = (valid & body[np.clip(row, 0, 9), np.clip(col, 0, 15)]).astype(np.float32)
    hole = (valid & eyes[np.clip(row, 0, 9), np.clip(col, 0, 15)]).astype(np.float32)
    d = dist(shape)
    r.put(soft(d), 10 + 24 * np.clip(d / 24, 0, 1) + 3 * round_up(d, 220), mix(clay, rgb("C65F40"), (0.0 - Y) * 1.1))
    d = dist(hole)
    r.put(soft(d), 37 - 15 * np.clip(d / 9, 0, 1), rgb("1E1512"), tone=0.95)
    # 头花、两片枫叶和像素星光
    for x, y, size, turn in ((0.235, 0.215, 0.25, -42), (0.50, 0.20, 0.25, 48)):
        before = r.h.copy()
        maple(r, x, y, size, turn, 30)
        leaf = np.clip(np.abs(r.h - before), 0, 1)
        r.dye(leaf, rgb("EDA23A"), 0.94)
    dahlia(r, 0.365, 0.255, 0.170, 36)
    for x, y, k, c in ((-0.56, 0.33, 0.036, "F0B440"), (-0.71, 0.02, 0.024, "E8743B"), (0.70, -0.16, 0.030, "F0B440"), (-0.20, 0.43, 0.022, "E8743B"), (0.735, 0.05, 0.020, "E8743B")):
        plus = np.maximum(polygon([(x - k * 1.5, y - k / 2), (x + k * 1.5, y - k / 2), (x + k * 1.5, y + k / 2), (x - k * 1.5, y + k / 2)]), polygon([(x - k / 2, y - k * 1.5), (x + k / 2, y - k * 1.5), (x + k / 2, y + k * 1.5), (x - k / 2, y + k * 1.5)]))
        d = dist(plus)
        r.put(soft(d), 4 + 10 * np.clip(d / 8, 0, 1), rgb(c), key=0)
    return r


def deepseek() -> Relief:
    """跃出海面的小鲸鱼"""
    r = Relief()
    navy, blue, sky, foam = rgb("1D2F86"), rgb("2E55C8"), rgb("58B7E8"), rgb("BFE9F7")
    # 远处两层海浪
    def sea(level: float, swell: float, shift: float, base: float, color: F) -> None:
        line = level + swell * np.abs(np.sin((X * 5.2 + shift) * np.pi / 2)) ** 1.4 * -1 + swell
        depth = (line - Y) * N / 2
        a = np.clip(depth / 2, 0, 1)
        crest = np.exp(-(((depth - 9) / 7) ** 2))
        ripple = np.exp(-((((depth - 46) % 52) - 26) / 4.0) ** 2) * np.clip(1 - depth / 200, 0, 1)
        r.put(a, base + 7 * round_up(np.clip(depth, 0, None), 40) + 5 * crest - 3 * ripple, mix(color, foam, crest * 1.2), 0.95, key=0)

    sea(-0.30, 0.075, 0.0, 3, sky)
    # 尾鳍、身体、肚皮、胸鳍
    flukes = smooth([(0.455, 0.20), (0.36, 0.25), (0.25, 0.37), (0.235, 0.47), (0.35, 0.44), (0.455, 0.37), (0.50, 0.33), (0.56, 0.38), (0.67, 0.43), (0.765, 0.40), (0.71, 0.31), (0.60, 0.23), (0.53, 0.19)])
    d = dist(polygon(flukes))
    r.put(soft(d), 12 + 11 * round_up(d, 46), navy)
    body = smooth([(-0.62, -0.02), (-0.60, 0.15), (-0.47, 0.285), (-0.25, 0.335), (0.0, 0.29), (0.20, 0.17), (0.34, 0.08), (0.43, 0.12), (0.45, 0.24), (0.535, 0.235), (0.56, 0.08), (0.49, -0.10), (0.34, -0.26), (0.10, -0.38),
                   (-0.20, -0.41), (-0.46, -0.34), (-0.59, -0.19)])
    shape = polygon(body)
    d = dist(shape)
    r.put(soft(d), 10 + 26 * round_up(d, 250), mix(blue, navy, (Y + 0.05) / 0.30))
    belly = polygon(smooth([(-0.66, -0.07), (-0.45, -0.10), (-0.20, -0.135), (0.05, -0.15), (0.27, -0.13), (0.42, -0.06), (0.46, -0.30), (0.10, -0.50), (-0.30, -0.50), (-0.66, -0.36)])) * shape
    db = dist(belly)
    grooves = np.exp(-(((((Y + 0.10 - 0.16 * X**2) * 1.0) % 0.052 - 0.026) / 0.0065) ** 2)) * np.clip(db / 14, 0, 1)
    r.put(soft(db), 9 + 26 * round_up(d, 250) + 2 * round_up(db, 10) - 5 * grooves, None, tone=0.30 * grooves)
    fin = smooth([(-0.13, -0.10), (-0.02, -0.12), (0.05, -0.20), (0.13, -0.36), (0.15, -0.46), (0.05, -0.43), (-0.06, -0.34), (-0.14, -0.22)])
    d = dist(polygon(fin))
    r.put(soft(d), 33 + 9 * round_up(d, 44), blue)
    # 眼睛和嘴角
    d = dist(polygon(ellipse(-0.385, 0.030, 0.040, 0.050)))
    r.put(soft(d), 41, rgb("10183F"), tone=0.9)
    r.put(soft(dist(polygon(ellipse(-0.372, 0.050, 0.014, 0.016)))), 46)
    blush = ndi.gaussian_filter(polygon(ellipse(-0.30, -0.035, 0.050, 0.024)), 7)
    r.color = mix(r.color, rgb("F58FA8"), blush * 0.9)
    # 喷出的水柱：两股向外卷，加几滴水珠
    for s in (-1, 1):
        jet = smooth([(-0.25, 0.35), (-0.25 + s * 0.015, 0.45), (-0.25 + s * 0.065, 0.525), (-0.25 + s * 0.14, 0.53), (-0.25 + s * 0.185, 0.475), (-0.25 + s * 0.165, 0.43), (-0.25 + s * 0.145, 0.455), (-0.25 + s * 0.13, 0.485),
                      (-0.25 + s * 0.085, 0.475), (-0.25 + s * 0.05, 0.42), (-0.25 + s * 0.035, 0.35)])
        d = dist(polygon(jet))
        r.put(soft(d), 9 + 11 * round_up(d, 22), sky)
    for x, y, k in ((-0.25, 0.605, 0.026), (-0.475, 0.405, 0.020), (-0.025, 0.415, 0.020)):
        d = dist(polygon(ellipse(x, y, k, k * 1.25)))
        r.put(soft(d), 6 + 11 * round_up(d, 22), sky)
    sea(-0.47, 0.070, 0.55, 30, blue)
    sea(-0.64, 0.060, 0.15, 36, navy)
    return r


def paw(r: Relief, x: float, y: float, size: float, turn: float, base: float, color: F) -> None:
    pad = smooth([(0.0, 0.10), (0.20, 0.04), (0.36, -0.17), (0.43, -0.38), (0.33, -0.55), (0.15, -0.53), (0.0, -0.48), (-0.15, -0.53), (-0.33, -0.55), (-0.43, -0.38), (-0.36, -0.17), (-0.20, 0.04)])
    toes = [ellipse(-0.47, 0.10, 0.145, 0.205, -28), ellipse(-0.185, 0.40, 0.150, 0.225, -9), ellipse(0.185, 0.40, 0.150, 0.225, 9), ellipse(0.47, 0.10, 0.145, 0.205, 28)]
    shapes = [move(s, x, y, size, turn) for s in (pad, *toes)]
    # 爪印外圈一层毛边底座，把五块肉垫连成一体
    union = np.max([polygon(s) for s in shapes], axis=0)
    gap = ndi.distance_transform_edt(union < 0.5)
    plate = np.clip((size * 62 - gap) / 2, 0, 1)
    r.put(plate, base + 5 * round_up(np.clip(size * 62 - gap, 0, None), 16), None, tone=0.10)
    for s in shapes:
        d = dist(polygon(s))
        r.put(soft(d), base + 6 + 17 * round_up(d, 120 * size), color)


def gemini() -> Relief:
    """一对猫爪印，颜色取自她两只不同的眼睛，四周是四角星"""
    r = Relief()
    violet, cyan, rose, gold = rgb("8A5BE0"), rgb("4FC6DC"), rgb("EE3F5E"), rgb("F2C61F")
    for x, y, size, color, turn in ((0.0, -0.655, 0.175, violet, 0), (-0.60, -0.45, 0.095, cyan, 12), (0.655, -0.33, 0.105, violet, -10), (-0.70, 0.235, 0.120, violet, 8), (0.30, -0.66, 0.065, cyan, 0), (-0.28, -0.69, 0.060, rose, 0),
                                    (0.735, 0.175, 0.080, cyan, 0), (0.05, 0.435, 0.085, cyan, 0), (-0.43, 0.50, 0.055, rose, 0)):
        star(r, x, y, size, 4, color, turn)
    paw(r, 0.275, 0.115, 0.50, 15, 5, gold)
    paw(r, -0.260, -0.060, 0.62, -13, 11, rose)
    return r


def cloud(r: Relief, x: float, y: float, size: float, base: float, color: F) -> None:
    """祥云：几个带卷纹的圆叠成一朵"""
    for u, v, k in ((-0.95, -0.08, 0.36), (0.95, -0.10, 0.34), (-0.42, 0.10, 0.50), (0.48, 0.06, 0.46), (0.05, 0.26, 0.56)):
        cx, cy, radius = x + u * size, y + v * size, k * size
        d = dist(polygon(ellipse(cx, cy, radius, radius)))
        rr = np.hypot(X - cx, Y - cy) / radius
        curl = np.cos(2 * np.pi * (rr * 2.1) - np.arctan2(Y - cy, X - cx)) * np.clip(1.15 - rr, 0, 1)
        r.put(soft(d), base + 6 * round_up(d, 18) - 2.5 * curl, mix(color, rgb("FFFFFF"), 0.35 - 0.35 * curl), 0.94, key=0)


def gpt() -> Relief:
    """白龙戏珠：龙身绕成一圈，背后是靛蓝夜空"""
    r = Relief()
    white, shade, lilac, violet, night = rgb("FFFDFF"), rgb("B9B4E2"), rgb("CDB2F5"), rgb("8456D6"), rgb("2B2D72")
    d = dist(polygon(ellipse(0.0, -0.085, 0.680, 0.680)))
    far = np.hypot(X, Y + 0.085)
    r.put(soft(d), 2 + 2 * np.clip(d / 8, 0, 1), mix(rgb("4A49A8"), night, far / 0.62), 0.95, key=0)
    for x, y, k in ((-0.45, 0.20, 0.030), (0.42, 0.33, 0.024), (-0.52, 0.02, 0.018), (0.20, 0.44, 0.016), (-0.17, -0.02, 0.016), (0.20, -0.36, 0.018), (-0.28, -0.30, 0.020)):
        star(r, x, y, k * 1.7, 4, lilac)
        r.key *= 1 - polygon(ellipse(x, y, k * 2, k * 2))
    cloud(r, -0.47, -0.50, 0.145, 4, lilac)
    cloud(r, 0.49, -0.47, 0.135, 4, lilac)

    def part(shape: list[XY], base: float, rise: float, reach: float, color: F, tone: float = 0.0) -> F:
        d = dist(polygon(shape))
        r.put(soft(d), base + rise * round_up(d, reach), color, 0.95, tone)
        return d

    def tuft(points: list[XY], width: float, base: float, color: F, key: float = 1.0) -> None:
        """一缕鬃毛：根部粗、尖端细，中间有一道棱"""
        d, t, u, _ = tube(points, [width * 0.7, width, width * 0.62, 0.002][: len(points)] if len(points) == 4 else [width, width * 0.75, 0.002], 24)
        r.put(soft(d), base + 8 * np.sqrt(np.clip(1 - u**2, 0, 1)), mix(color, white, 0.55 * np.clip(u, 0, 1)), 0.95, key=key)

    # 龙身中线：从颈部绕一圈到尾尖
    spine = [(0.02, 0.17), (0.24, 0.235), (0.445, 0.12), (0.520, -0.12), (0.43, -0.39), (0.18, -0.565), (-0.13, -0.580), (-0.39, -0.42), (-0.505, -0.17), (-0.43, 0.03), (-0.30, 0.045)]
    widths = [0.118, 0.122, 0.118, 0.112, 0.104, 0.094, 0.082, 0.066, 0.046, 0.024, 0.004]
    line = np.array(smooth(spine, 30)[: 30 * (len(spine) - 1)])
    girth = np.interp(np.linspace(0, len(spine) - 1, len(line)), range(len(spine)), widths)
    # 背鬃：沿外侧一路向尾部倒伏
    i = 26
    while i < len(line) - 14:
        tang = line[i + 2] - line[i - 2]
        tang /= np.linalg.norm(tang)
        out = np.array([-tang[1], tang[0]])
        if out @ (line[i] - np.array([0.0, -0.17])) < 0:
            out = -out
        k = girth[i]
        root = line[i] + out * k * 0.62
        tip = root + out * (0.035 + k * 0.62) + tang * (0.05 + k * 0.95)
        mid = root + out * (0.030 + k * 0.58) + tang * k * 0.25
        tuft([tuple(root), tuple(mid), tuple(tip)], 0.012 + k * 0.20, 9, violet if (i // 9) % 2 else lilac)
        i += max(6, round(5 + k * 62))
    # 尾尖的毛
    for end in ((-0.19, 0.115), (-0.165, 0.045), (-0.20, -0.025)):
        tuft([(-0.345, 0.042), (-0.27, 0.05 + (end[1] - 0.045) * 0.7), end], 0.022, 10, violet)
    # 后爪
    for toe in ((-0.335, -0.215), (-0.27, -0.215), (-0.215, -0.255)):
        d, t, u, _ = tube([(-0.335, -0.40), (-0.285, -0.305), toe], [0.034, 0.024, 0.004], 24)
        r.put(soft(d), 9 + 11 * np.sqrt(np.clip(1 - u**2, 0, 1)), mix(white, violet, (t - 0.72) / 0.25), 0.95)
    d, t, u, along = tube(spine, widths)
    belly = u < -0.30  # 内侧是腹甲
    w = np.interp(t, np.linspace(0, 1, len(widths)), widths).astype(np.float32)
    pitch = 0.016 + w * 0.26
    lanes = (u + 0.30) * 4.2
    lane = np.floor(lanes)
    cell = along / pitch + 0.5 * (lane % 2)
    scale = np.clip(1 - np.hypot((cell - np.floor(cell) - 0.10) / 0.95, (lanes - lane - 0.5) * 1.5), 0, 1) ** 0.5
    plate = np.abs(((along / (pitch * 1.25)) % 1.0) - 0.5) * 2
    z = 11 + 26 * (w / 0.122) ** 0.8 * np.sqrt(np.clip(1 - u**2, 0, 1)) + np.where(belly, -4 * (plate > 0.80), 4.5 * scale)
    tint = np.where(belly, 0.20 + 0.55 * (plate > 0.80), 0.10 + 0.62 * (1 - scale)) + 0.30 * np.clip(np.abs(u) - 0.6, 0, 1)
    r.put(soft(d), z, mix(white, shade, tint), 0.95)
    # 前爪托着龙珠
    pearl = (0.095, -0.215)
    d = part(ellipse(*pearl, 0.108, 0.108), 12, 26, 108, mix(violet, rgb("F4E6FF"), np.exp(-(((X - 0.060) / 0.05) ** 2 + ((Y + 0.175) / 0.05) ** 2))))
    for s in ((0.02, -0.075, 0.018), (0.145, -0.065, 0.018), (0.085, -0.035, 0.022)):  # 珠上的火焰
        tuft([(pearl[0] + (s[0] - 0.085) * 0.7, -0.125), (s[0] + 0.012, -0.095), (s[0], s[1] + 0.02)], s[2], 11, lilac)
    d, t, u, _ = tube([(0.47, -0.03), (0.37, -0.075), (0.305, -0.165), (0.235, -0.200)], [0.060, 0.050, 0.036, 0.030], 30)
    r.put(soft(d), 20 + 15 * np.sqrt(np.clip(1 - u**2, 0, 1)), mix(white, shade, 0.10 + 0.5 * np.abs(u) ** 3), 0.95)
    for path in ([(0.245, -0.185), (0.190, -0.125), (0.135, -0.140)], [(0.240, -0.200), (0.175, -0.190), (0.120, -0.215)], [(0.245, -0.215), (0.195, -0.265), (0.140, -0.280)]):
        d, t, u, _ = tube(path, [0.026, 0.021, 0.003], 24)
        r.put(soft(d), 37 + 8 * np.sqrt(np.clip(1 - u**2, 0, 1)), mix(white, violet, (t - 0.66) / 0.25), 0.95)

    # 头部：侧脸朝左。坐标是以头为中心的局部坐标
    def at(points: list[XY]) -> list[XY]:
        return move(points, -0.135, 0.150, 0.335, 4)

    # 脑后的鬃毛，分三层
    for k, (root, mid, tip, width) in enumerate((((0.60, -0.30), (0.92, -0.62), (0.80, -1.02), 0.046), ((0.68, -0.10), (1.12, -0.38), (1.20, -0.82), 0.050), ((0.72, 0.12), (1.25, -0.02), (1.52, -0.36), 0.052), ((0.66, 0.30), (1.22, 0.34), (1.62, 0.06), 0.052),
                                                ((0.56, 0.46), (1.08, 0.66), (1.55, 0.50), 0.048), ((0.64, 0.00), (1.00, -0.14), (1.18, -0.46), 0.044), ((0.62, 0.22), (1.02, 0.20), (1.34, -0.04), 0.044), ((0.50, 0.40), (0.88, 0.50), (1.22, 0.36), 0.040))):
        tuft(at([root, mid, tip]), width, 34 + k * 0.8, violet if k % 3 == 0 else lilac)
    # 两只角，颜色和她头上的一样
    for dx, dy, base in ((0.30, -0.10, 33), (-0.04, 0.02, 42)):
        for path, ws in (([(0.40, 0.44), (0.62, 0.78), (0.98, 1.02), (1.30, 1.06)], [0.034, 0.030, 0.021, 0.004]), ([(0.68, 0.82), (0.70, 1.04), (0.84, 1.24)], [0.022, 0.017, 0.003])):
            d, t, u, along = tube(at([(x + dx, y + dy) for x, y in path]), ws, 30)
            bands = 0.5 + 0.5 * np.cos(along * 260)
            r.put(soft(d), base + 9 * np.sqrt(np.clip(1 - u**2, 0, 1)) - 2 * bands, mix(mix(rgb("F0A596"), rgb("6A64B8"), t * 1.5), rgb("3D3F86"), 0.5 * bands * np.clip(t * 2, 0, 1)), 0.95)
    # 下颌、口腔、舌头
    part(at(smooth([(0.45, -0.18), (0.10, -0.24), (-0.30, -0.30), (-0.66, -0.27), (-0.80, -0.34), (-0.74, -0.47), (-0.42, -0.52), (0.02, -0.50), (0.42, -0.42), (0.66, -0.30)])), 32, 11, 40, mix(white, shade, (0.045 - Y) * 9))
    part(at([(0.34, -0.06), (-0.20, -0.02), (-0.82, 0.02), (-0.74, -0.24), (-0.30, -0.33), (0.12, -0.28), (0.36, -0.20)]), 29, 2, 10, rgb("8E2B4A"), 0.45)
    part(at(smooth([(0.20, -0.17), (-0.20, -0.17), (-0.50, -0.14), (-0.66, -0.19), (-0.46, -0.25), (-0.10, -0.27)])), 32, 5, 16, rgb("F27E96"))
    # 上颌到头顶
    skull = at(smooth([(0.86, 0.10), (0.74, 0.40), (0.44, 0.54), (0.16, 0.48), (-0.04, 0.34), (-0.34, 0.25), (-0.58, 0.27), (-0.78, 0.36), (-0.97, 0.28), (-1.04, 0.10), (-0.94, -0.04), (-0.66, -0.06), (-0.34, -0.03), (0.00, -0.08), (0.26, -0.16),
                       (0.56, -0.30), (0.80, -0.18)]))
    d = dist(polygon(skull))
    r.put(soft(d), 36 + 17 * round_up(d, 95), mix(white, shade, 0.85 * np.clip(1 - d / 34, 0, 1) ** 2), 0.95)
    # 牙
    for x, y, size, flip in ((-0.86, -0.04, 0.17, 1), (-0.66, -0.06, 0.10, 1), (-0.48, -0.05, 0.09, 1), (-0.30, -0.03, 0.09, 1), (-0.68, -0.30, 0.13, -1), (-0.50, -0.32, 0.08, -1), (-0.32, -0.33, 0.08, -1)):
        part(at([(x - size * 0.36, y + 0.03 * flip), (x + size * 0.36, y + 0.03 * flip), (x + size * 0.05, y - size * flip)]), 46, 6, 9, white)
    # 唇线、鼻孔、眉骨、眼睛、耳朵
    ridge = ndi.gaussian_filter(stroke(at([(-0.98, 0.02), (-0.66, 0.00), (-0.34, 0.03), (0.00, -0.02), (0.30, -0.10)]), 0.007), 2.5)
    r.h -= 6 * ridge
    r.color = mix(r.color, shade, ridge)
    part(at(smooth([(-0.88, 0.17), (-0.80, 0.23), (-0.72, 0.19), (-0.78, 0.14)])), 44, 1, 8, rgb("5A3B86"), 0.7)
    part(at(smooth([(-0.10, 0.20), (0.06, 0.30), (0.24, 0.27), (0.30, 0.18), (0.10, 0.13)])), 49, 4, 14, rgb("F8F2FF"))
    part(at(ellipse(0.10, 0.215, 0.072, 0.072)), 53, 3, 14, violet)
    part(at(ellipse(0.10, 0.215, 0.022, 0.062)), 55, 2, 8, rgb("1D1440"), 0.95)
    part(at(ellipse(0.075, 0.245, 0.018, 0.018)), 58, 2, 6, white)
    tuft(at([(-0.16, 0.24), (0.08, 0.40), (0.36, 0.38), (0.58, 0.52)]), 0.024, 51, violet)
    part(at(smooth([(0.56, 0.16), (0.74, 0.36), (1.06, 0.48), (0.96, 0.24), (0.72, 0.06)])), 50, 6, 20, mix(lilac, white, (X - 0.06) * 6))
    # 腮边的须和两条长须
    for root, mid, tip in (((0.46, -0.34), (0.50, -0.58), (0.36, -0.78)), ((0.20, -0.46), (0.20, -0.66), (0.04, -0.82)), ((-0.40, -0.50), (-0.38, -0.66), (-0.52, -0.80))):
        tuft(at([root, mid, tip]), 0.024, 38, lilac)
    for path in ([(-0.86, 0.10), (-1.18, 0.02), (-1.22, -0.36), (-0.98, -0.66), (-1.12, -0.94)], [(-0.84, 0.30), (-1.12, 0.52), (-0.98, 0.84), (-0.62, 0.86), (-0.44, 1.06)]):
        d, t, u, _ = tube(at(path), [0.014, 0.013, 0.011, 0.008, 0.002], 30)
        r.put(soft(d), 40 + 7 * np.sqrt(np.clip(1 - u**2, 0, 1)), mix(white, lilac, t), 0.95)
    return r


REVERSES: dict[str, Callable[[], Relief]] = {"claude": claude, "deepseek": deepseek, "gemini": gemini, "gpt": gpt}
# 正面的名字：文字、起止角度（12 点方向为 0，顺时针）、字高
TITLES = {"claude": ("CLAUDE", -78, -33, 0.105), "deepseek": ("DEEPSEEK", 20, 69, 0.092), "gemini": ("GEMINI", -104, -62, 0.098), "gpt": ("GPT", 39, 62, 0.120)}


def lettering(text: str, start: float, end: float, size: float) -> tuple[F, F]:
    """弧形文字的高度，以及字周围需要让出的空地"""
    sheet = np.zeros((N, N), np.float32)
    arc_text(sheet, text, FONT, 0.80, start, end, size)
    clear = 1 - np.clip(ndi.gaussian_filter(ndi.grey_dilation(sheet, 25), 5) * 1.4, 0, 1)
    return ndi.gaussian_filter(sheet, 2.6) * 14, clear


Face = tuple[F, F, F, F, F]  # 高度、做旧深浅、颜料颜色、颜料浓度、点缀范围


def obverse(name: str) -> Face:
    h = np.asarray(Image.open(PORTRAIT / f"{name}.png"), np.float32) / 65535 * RANGE
    ink = np.asarray(Image.open(PORTRAIT / f"{name}-ink.png"), np.float32) / 255
    color = np.asarray(Image.open(PORTRAIT / f"{name}-color.webp").convert("RGB"), np.float32) / 255
    letters, clear = lettering(*TITLES[name])
    keep = inside(0.885) * clear
    return h * keep + letters + border(), ink[..., 0] * keep, color, ink[..., 1] * keep, ink[..., 2] * keep


def reverse(name: str) -> Face:
    r = REVERSES[name]()
    letters, clear = lettering("COIN FLIP", -38, 38, 0.112)
    keep = inside(0.885) * clear
    return ndi.gaussian_filter(r.h, 1.5) * keep + letters + border(), r.tone * keep, r.color, ndi.gaussian_filter(r.paint, 1.0) * keep, ndi.gaussian_filter(r.key, 1.0) * keep


def edge_strip(name: str) -> F:
    """币边滚字：三组名字，凹入。返回 64×2048 的高度。"""
    im = Image.new("L", (N, EDGE_ROWS), 0)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONTS + FONT, 40)
    text = TITLES[name][0]
    gap = min(84, 560 / len(text))
    for g in range(3):
        for i, c in enumerate(text):
            d.text(((g + 0.5) * N / 3 + (i - (len(text) - 1) / 2) * gap, EDGE_ROWS / 2), c, font=f, fill=255, anchor="mm")
    return -ndi.gaussian_filter(np.asarray(im, np.float32) / 255, 0.8) * 2.6


def glyph(sheet: F, ch: str, font: str, cx: float, cy: float, size: float, rot: float = 0.0, grow: int = 0, slim: float = 1.0) -> None:
    """放一个字。size 为字高（按该字外框高），rot 为顺时针角度。"""
    f = ImageFont.truetype(FONTS + font, 400)
    l, t, r, b = f.getbbox(ch)
    tile = Image.new("L", (1000, 1000), 0)
    ref = f.getbbox("國" if ord(ch) > 255 else "E")
    ImageDraw.Draw(tile).text((500 - (l + r) / 2, 500 - (ref[1] + ref[3]) / 2), ch, font=f, fill=255)
    if grow:
        tile = Image.fromarray(ndi.grey_dilation(np.asarray(tile), footprint=np.hypot(*np.mgrid[-grow:grow + 1, -grow:grow + 1]) <= grow))
    k = size * N / 2 / (ref[3] - ref[1])
    tile = tile.resize((int(1000 * k * slim), int(1000 * k)), Image.Resampling.LANCZOS).rotate(-rot, Image.Resampling.BICUBIC, expand=True)
    w, h = tile.size
    canvas = Image.new("L", (N, N), 0)
    canvas.paste(tile, (int((cx + 1) / 2 * N - w / 2), int((1 - cy) / 2 * N - h / 2)))
    np.maximum(sheet, np.asarray(canvas, np.float32) / 255, out=sheet)


def arc_text(sheet: F, text: str, font: str, radius: float, start: float, end: float, size: float, grow: int = 0) -> None:
    f = ImageFont.truetype(FONTS + font, 200)
    adv = np.array([f.getlength(c) * (0.8 if c == " " else 1) + 26 for c in text])
    pos = np.cumsum(adv) - adv / 2
    for c, k in zip(text, (pos - pos[0]) / (pos[-1] - pos[0])):
        if c == " ":
            continue
        a = start + (end - start) * k
        t = np.deg2rad(a)
        glyph(sheet, c, font, radius * np.sin(t), radius * np.cos(t), size, a, grow)


def maps(h: F, k: float, seed: int, tone: F | None = None, color: F | None = None, paint: F | None = None, key: F | None = None) -> tuple[F, F, F, F]:
    """返回彩色版的颜色、法线、环境光遮蔽/粗糙度/金属度，以及银色版的灰度/点缀范围/粗糙度"""
    rng = np.random.default_rng(seed)
    wear = ndi.gaussian_filter(rng.normal(size=h.shape).astype(np.float32), 2.2) * 2.2 * 1.77
    hw = h + wear * 0.16
    gy, gx = np.gradient(hw)
    n = np.stack([-gx * k, gy * k, np.ones_like(gx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    # 图案根部的沟影：窄而深的一圈，加一层较宽的过渡，缩小后仍能勾出轮廓
    cavity = np.clip(np.maximum((ndi.gaussian_filter(h, 7) - h) / 4.5, (ndi.gaussian_filter(h, 18) - h) / 13.0), 0, 1)
    ridge = np.clip((h - ndi.gaussian_filter(h, 11)) / 9.0, 0, 1)
    lift = np.clip(ndi.gaussian_filter((h > 2).astype(np.float32), 2), 0, 1)
    edge = np.clip(np.hypot(gx, gy) / 2.2, 0, 1)
    grey = 0.95 + 0.03 * lift - 0.44 * cavity + 0.02 * ridge - 0.06 * edge
    if tone is not None:
        grey = grey * (1 - 0.62 * tone)
    albedo = np.stack([grey, grey * 0.992, grey * 0.978], -1)
    relief = np.clip(ndi.gaussian_filter((h > 2).astype(np.float32), 3), 0, 1)
    rough = np.clip(0.215 + 0.13 * relief + 0.26 * cavity - 0.05 * ridge + 0.02 * np.abs(wear), 0.16, 0.8)
    if tone is not None:
        rough = np.clip(rough + 0.25 * tone, 0.16, 0.8)
    metal = np.ones_like(h)
    plain = np.stack([grey, np.zeros_like(h) if key is None else key, rough], -1)
    if color is not None and paint is not None:
        # 颜料像珐琅：不透金属、表面光滑，沟里略深
        enamel = color * (1 - 0.45 * cavity)[..., None]
        albedo = albedo * (1 - paint[..., None]) + enamel * paint[..., None]
        rough = rough * (1 - paint) + 0.30 * paint
        metal = 1 - 0.92 * paint
    orm = np.stack([np.clip(1 - 0.8 * cavity, 0.15, 1), rough, metal], -1)
    return albedo, n, orm, plain


def half(a: F) -> F:
    return (a[::2, ::2] + a[1::2, ::2] + a[::2, 1::2] + a[1::2, 1::2]) / 4


def u8(a: F) -> NDArray[np.uint8]:
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def light(n: F, albedo: F, ang: float) -> F:
    a = np.deg2rad(ang)
    l = np.array([np.cos(a) * 0.75, np.sin(a) * 0.75, 0.66])
    hv = l / np.linalg.norm(l) + np.array([0, 0, 1.0])
    hv /= np.linalg.norm(hv)
    return albedo * (0.10 + 0.62 * np.clip(n @ l, 0, 1))[..., None] + 0.5 * (np.clip(n @ hv, 0, 1) ** 40)[..., None]


def face(name: str, i: int) -> list[F]:
    h, tone, color, paint, key = obverse(name) if i == 0 else reverse(name)
    return [half(m) for m in maps(h, DEPTH, i, tone, color, paint, key)]


def bake(name: str) -> str:
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    faces = [face(name, 0), face(name, 1)]
    rim = maps(edge_strip(name), 0.9, 9)
    for i, kind in enumerate(("albedo", "normal", "orm", "plain")):
        atlas = np.concatenate([np.concatenate([faces[0][i], faces[1][i]], 1), rim[i]], 0)
        if i == 1:
            atlas = atlas / np.linalg.norm(atlas, axis=-1, keepdims=True) * 0.5 + 0.5
        Image.fromarray(u8(atlas)).save(out / f"{kind}.webp", quality=95 if i == 1 else 88, method=4)
    shots = []
    for albedo, n, _, _ in faces:
        m = n / np.linalg.norm(n, axis=-1, keepdims=True)
        shots.append(light(m, albedo, 130))
    disc = u8(np.clip((1 - np.hypot(half(X), half(Y))) * 512, 0, 1))
    thumb = Image.fromarray(np.dstack([u8(shots[0] * 1.35), disc]), "RGBA")
    thumb.resize((132, 132), Image.Resampling.LANCZOS).save(out / "thumb.webp", quality=90)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    pair = u8(np.concatenate([s * (disc / 255)[..., None] for s in shots], 1) * 1.25)
    Image.fromarray(pair).resize((1600, 800), Image.Resampling.LANCZOS).save(PREVIEW / f"coin-{name}.png")
    return name


def sketch(name: str) -> str:
    """只看反面，用来调整造型"""
    h, tone, color, paint, _ = reverse(name)
    albedo, n, _, _ = maps(h, DEPTH, 1, tone, color, paint)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    m = half(n)
    Image.fromarray(u8(light(m / np.linalg.norm(m, axis=-1, keepdims=True), half(albedo), 130) * 1.25)).save(PREVIEW / f"back-{name}.png")
    return name


if __name__ == "__main__":
    if sys.argv[1:2] == ["sketch"]:
        print(*map(sketch, sys.argv[2:] or REVERSES))
        sys.exit()
    with ProcessPoolExecutor(2) as pool:
        print(*pool.map(bake, sys.argv[1:] or REVERSES))

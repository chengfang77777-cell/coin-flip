"""硬币贴图：bake_coins.py [人物…]。正面是人物头像（见 portrait.py），反面是各自的标志图案。

claude 像素小螃蟹和 gemini 一对猫爪由代码造型；deepseek 小鲸鱼来自三维模型（见 whale.py）；gpt 白龙来自插画（见 portrait.py）。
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


def artwork(name: str) -> Relief:
    """读取由插画或三维模型做好的浮雕"""
    r = Relief()
    r.h = np.asarray(Image.open(PORTRAIT / f"{name}.png"), np.float32) / 65535 * RANGE
    ink = np.asarray(Image.open(PORTRAIT / f"{name}-ink.png"), np.float32) / 255
    r.tone, r.paint, r.key = ink[..., 0], ink[..., 1], ink[..., 2]
    r.color = np.asarray(Image.open(PORTRAIT / f"{name}-color.webp").convert("RGB"), np.float32) / 255
    return r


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
    """浮在海面喷水的小鲸鱼，由三维模型渲染而来，见 whale.py"""
    return artwork("whale")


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


def gpt() -> Relief:
    """涉水的白龙，由插画转成浮雕，做法和人物相同"""
    return artwork("dragon")


REVERSES: dict[str, Callable[[], Relief]] = {"claude": claude, "deepseek": deepseek, "gemini": gemini, "gpt": gpt}
# 正面的名字：文字、起止角度（12 点方向为 0，顺时针）、字高
TITLES = {"claude": ("CLAUDE", -78, -33, 0.105), "deepseek": ("DEEPSEEK", 20, 69, 0.092), "gemini": ("GEMINI", -104, -62, 0.098), "gpt": ("GPT", 39, 62, 0.120)}

# 反面文字的起止角度和字高，没写的用默认值；白龙的翼尖较高，文字略小并让开
BACK_TITLES = {"gpt": (-37, 32, 0.098)}


def lettering(text: str, start: float, end: float, size: float) -> tuple[F, F]:
    """弧形文字的高度，以及字周围需要让出的空地"""
    sheet = np.zeros((N, N), np.float32)
    arc_text(sheet, text, FONT, 0.80, start, end, size)
    clear = 1 - np.clip(ndi.gaussian_filter(ndi.grey_dilation(sheet, 25), 5) * 1.4, 0, 1)
    return ndi.gaussian_filter(sheet, 2.6) * 14, clear


Face = tuple[F, F, F, F, F]  # 高度、做旧深浅、颜料颜色、颜料浓度、点缀范围


def obverse(name: str) -> Face:
    r = artwork(name)
    letters, clear = lettering(*TITLES[name])
    keep = inside(0.885) * clear
    return r.h * keep + letters + border(), r.tone * keep, r.color, r.paint * keep, r.key * keep


def reverse(name: str) -> Face:
    r = REVERSES[name]()
    letters, clear = lettering("COIN FLIP", *BACK_TITLES.get(name, (-38, 38, 0.112)))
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

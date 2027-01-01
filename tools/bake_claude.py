"""硬币贴图：正面是 Claude 头像浮雕（见 portrait.py），反面是大丽花与枫叶，全部由代码造型。

画布以硬币圆心为原点、半径为 1，x 向右、y 向上。输出 2048×1088 图集：
上方 1024 行左半正面、右半反面，底部 64 行是币边滚字。
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

F = NDArray[np.float64]
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "coin"
PORTRAIT = ROOT / "assets" / "coin"
PREVIEW = ROOT / "assets" / "preview"
FONTS = "C:/Windows/Fonts/"
DEPTH = 0.55  # 纹路深浅，越大越深
N = 2048  # 工作分辨率，最后缩小一半
SIZE = 1024
EDGE_ROWS = 64
YY, XX = np.mgrid[0:N, 0:N]
X: F = (XX + 0.5) / N * 2 - 1
Y: F = 1 - (YY + 0.5) / N * 2


FONT = "Futura Md BT Medium.ttf"
RANGE = 64.0  # 与 portrait.py 的高度量程一致


class Relief:
    """逐层叠放的浮雕高度（单位：工作像素）。"""

    def __init__(self) -> None:
        self.h: F = np.zeros((N, N))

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
    d = ndi.distance_transform_edt(m > 0.5)
    z = base + 11 * np.sqrt(np.clip(1 - (1 - np.clip(d / 46, 0, 1)) ** 2, 0, 1))
    vein = Image.new("L", (N, N), 0)
    draw = ImageDraw.Draw(vein)
    for p, q in VEINS:
        draw.line([((c[0] + 1) / 2 * N, (1 - c[1]) / 2 * N) for c in (at(*p), at(*q))], fill=255, width=7)
    z -= ndi.gaussian_filter(np.asarray(vein, float) / 255, 2.0) * 7
    a = np.clip(d / 2, 0, 1)
    r.h = r.h * (1 - a) + z * a


def polygon(points: list[tuple[float, float]]) -> F:
    im = Image.new("L", (N, N), 0)
    ImageDraw.Draw(im).polygon([((x + 1) / 2 * N, (1 - y) / 2 * N) for x, y in points], fill=255)
    return np.asarray(im, float) / 255


def dahlia() -> tuple[F, F]:
    """正面朝上的大丽花，花瓣按黄金角排布，由外向内一层层叠高；背后衬五片枫叶"""
    r = Relief()
    for a, size, lean in ((180, 0.52, 0), (-126, 0.54, -6), (126, 0.54, 6), (-72, 0.52, 4), (72, 0.52, -4)):
        x, y = polar(0.30, a)
        maple(r, x, y - 0.03, size, a + lean, 2)
    leaves = r.h.copy()
    count = 110
    golden = 180 * (3 - 5**0.5)
    for i in range(count):
        k = 1 - i / (count - 1)  # 外圈 1，花心 0
        a = i * golden
        reach = 0.040 + 0.475 * (1 - (1 - k) ** 1.45)
        root = reach * 0.30
        width = 0.017 + 0.050 * (1 - (1 - k) ** 1.5)
        pts = [polar(root, a), polar(root + (reach - root) * 0.55, a + 3), polar(reach, a)]
        r.blade([(px, py - 0.03) for px, py in pts], width, 13 + 20 * (1 - k) ** 1.15, 12, groove=0.50 + 0.12 * k, tip=0.58, root=0.45)
    return r.h, 0.17 * ((leaves > 2) & (r.h == leaves))


def border(radius: float = 0.925, count: int = 120) -> F:
    """贴着币缘的一圈珠点"""
    a = np.arctan2(X, Y) / (2 * np.pi) * count
    off = (a - np.round(a)) / count * 2 * np.pi * radius
    d = np.hypot(off, np.hypot(X, Y) - radius) / 0.0165
    return 11 * np.sqrt(np.clip(1 - d**2, 0, 1))


def inside(radius: float) -> F:
    return np.clip((radius - np.hypot(X, Y)) * N / 2 / 3, 0, 1)


def obverse() -> tuple[F, F]:
    h = np.asarray(Image.open(PORTRAIT / "portrait.png"), float) / 65535 * RANGE
    tone = np.asarray(Image.open(PORTRAIT / "portrait-tone.png"), float) / 255
    text = np.zeros((N, N))
    arc_text(text, "CLAUDE", FONT, 0.80, -78, -33, 0.105)
    lettering = ndi.gaussian_filter(text, 2.6)
    clear = 1 - np.clip(ndi.gaussian_filter(ndi.grey_dilation(text, 25), 5) * 1.4, 0, 1)  # 字周围让出空地
    cut = inside(0.885)
    return h * cut * clear + lettering * 14 + border(), tone * cut * clear


def reverse() -> tuple[F, F]:
    text = np.zeros((N, N))
    arc_text(text, "COIN FLIP", FONT, 0.79, -38, 38, 0.118)
    flower, tone = (ndi.gaussian_filter(m, 1.5) for m in dahlia())
    clear = 1 - np.clip(ndi.gaussian_filter(ndi.grey_dilation(text, 25), 5) * 1.4, 0, 1)
    return flower * inside(0.885) * clear + ndi.gaussian_filter(text, 2.6) * 14 + border(), tone * inside(0.885) * clear


def edge_strip() -> F:
    """币边滚字：三组 CLAUDE，凹入。返回 64×2048 的高度。"""
    im = Image.new("L", (N, EDGE_ROWS), 0)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONTS + FONT, 40)
    for g in range(3):
        for i, c in enumerate("CLAUDE"):
            d.text(((g + 0.15) * N / 3 + i * 84, EDGE_ROWS / 2), c, font=f, fill=255, anchor="mm")
    return -ndi.gaussian_filter(np.asarray(im, float) / 255, 0.8) * 2.6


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
    np.maximum(sheet, np.asarray(canvas, float) / 255, out=sheet)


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


def maps(h: F, k: float, seed: int, tone: F | None = None) -> tuple[F, F, F]:
    rng = np.random.default_rng(seed)
    wear = ndi.gaussian_filter(rng.normal(size=h.shape), 2.2) * 2.2 * 1.77
    hw = h + wear * 0.16
    gy, gx = np.gradient(hw)
    n = np.stack([-gx * k, gy * k, np.ones_like(gx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    # 图案根部的沟影：窄而深的一圈，加一层较宽的过渡，缩小后仍能勾出轮廓
    cavity = np.clip(np.maximum((ndi.gaussian_filter(h, 7) - h) / 4.5, (ndi.gaussian_filter(h, 18) - h) / 13.0), 0, 1)
    ridge = np.clip((h - ndi.gaussian_filter(h, 11)) / 9.0, 0, 1)
    lift = np.clip(ndi.gaussian_filter((h > 2).astype(float), 2), 0, 1)
    edge = np.clip(np.hypot(gx, gy) / 2.2, 0, 1)
    grey = 0.95 + 0.03 * lift - 0.44 * cavity + 0.02 * ridge - 0.06 * edge
    if tone is not None:
        grey = grey * (1 - 0.62 * tone)
    albedo = np.stack([grey, grey * 0.992, grey * 0.978], -1)
    relief = np.clip(ndi.gaussian_filter((h > 2).astype(float), 3), 0, 1)
    rough = np.clip(0.215 + 0.13 * relief + 0.26 * cavity - 0.05 * ridge + 0.02 * np.abs(wear), 0.16, 0.8)
    if tone is not None:
        rough = np.clip(rough + 0.25 * tone, 0.16, 0.8)
    orm = np.stack([np.clip(1 - 0.8 * cavity, 0.15, 1), rough, np.ones_like(h)], -1)
    return albedo, n, orm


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


def face(i: int) -> tuple[F, F, F]:
    h, tone = obverse() if i == 0 else reverse()
    albedo, n, orm = maps(h, DEPTH, i, tone)
    return half(albedo), half(n), half(orm)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    PREVIEW.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(2) as pool:
        faces = list(pool.map(face, (0, 1)))
    rim = maps(edge_strip(), 0.9, 9)
    shots = []
    for i, name in enumerate(("albedo", "normal", "orm")):
        atlas = np.concatenate([np.concatenate([faces[0][i], faces[1][i]], 1), rim[i]], 0)
        if i == 1:
            atlas = atlas / np.linalg.norm(atlas, axis=-1, keepdims=True) * 0.5 + 0.5
        Image.fromarray(u8(atlas)).save(OUT / f"{name}.webp", quality=95 if i == 1 else 88, method=4)
    for albedo, n, _ in faces:
        m = n / np.linalg.norm(n, axis=-1, keepdims=True)
        shots.append(light(m, albedo, 130) * (np.hypot(half(X), half(Y)) < 1)[..., None])
    Image.fromarray(u8(np.concatenate(shots, 1))).resize((1800, 900), Image.Resampling.LANCZOS).save(PREVIEW / "coin.png")


if __name__ == "__main__":
    main()

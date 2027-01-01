"""小鲸鱼（DeepSeek 反面）：三维造型渲染后转成浮雕。whale.py [draft]，draft 只出低分辨率预览。

造型用距离场拼成，由 whale_render.py 在 Blender 里渲染颜色和高度；Blender 的位置可用环境变量 BLENDER 指定。
坐标：x 向右，y 向画面里，z 向上，硬币半径为 1。输出与 portrait.py 相同的三张图 assets/coin/whale*。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage as ndi
from scipy import sparse
from scipy.interpolate import PchipInterpolator
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

from portrait import OUT, PAINT, RANGE, u8

F = NDArray[np.float64]
ROOT = Path(__file__).resolve().parent.parent
PITCH = np.deg2rad(16)  # 镜头俯角
VIEW = np.array([0, -np.cos(PITCH), np.sin(PITCH)])  # 由物体指向镜头
UP = np.array([0, np.sin(PITCH), np.cos(PITCH)])


def rgb(code: str) -> F:
    return np.array([int(code[i:i + 2], 16) for i in (0, 2, 4)], float) / 255


def ramp(t: F, stops: list[tuple[float, str]]) -> F:
    """按位置在几种颜色之间过渡"""
    at = [s[0] for s in stops]
    colors = np.array([rgb(s[1]) for s in stops])
    return np.stack([np.interp(t, at, colors[:, i]) for i in range(3)], -1)


def smoothstep(a: float, b: float, x: F) -> F:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def blend(a: F, b: F, k: float) -> F:
    """两个距离场圆滑相接"""
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b * (1 - h) + a * h - k * h * (1 - h)


def curve(points: list[tuple[float, ...]], steps: int = 40) -> F:
    p = np.array([points[0], *points, points[-1]], float)
    t = np.linspace(0, 1, steps, endpoint=False)[:, None]
    out = []
    for i in range(1, len(p) - 2):
        a, b, c, d = p[i - 1], p[i], p[i + 1], p[i + 2]
        out.append(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3))
    return np.concatenate([*out, p[-1:]])


def nearest(line: F, p: F) -> tuple[F, NDArray[np.int_]]:
    d, i = cKDTree(line).query(p, workers=4)
    return d, i


def noise(p: F, scale: float, seed: int) -> F:
    """平滑噪声，约 -1~1"""
    grid = np.random.default_rng(seed).normal(size=(32, 32, 32))
    return ndi.map_coordinates(ndi.gaussian_filter(grid, 0.8, mode="wrap") * 2.6, (p * scale).T % 32, order=1, mode="grid-wrap")


SPINE = curve([(-0.480, -0.170, 0.090), (-0.360, -0.140, 0.066), (-0.160, -0.070, 0.015), (0.080, 0.020, -0.040), (0.275, 0.090, -0.025), (0.405, 0.130, 0.080), (0.470, 0.150, 0.215), (0.495, 0.155, 0.300)], 60)
TANGENT = np.gradient(SPINE, axis=0)
TANGENT /= np.linalg.norm(TANGENT, axis=1, keepdims=True)
SIDE = np.cross(TANGENT, (0.0, 0.10, 1.0))  # 略向镜头侧倾，多露一点背
SIDE /= np.linalg.norm(SIDE, axis=1, keepdims=True)
DORSAL = np.cross(SIDE, TANGENT)
ARC = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(SPINE, axis=0), axis=1))])
ARC /= ARC[-1]
GIRTH = PchipInterpolator([0, 0.06, 0.13, 0.21, 0.30, 0.40, 0.51, 0.62, 0.73, 0.84, 0.93, 1.0], [0.172, 0.210, 0.246, 0.276, 0.290, 0.280, 0.240, 0.180, 0.118, 0.072, 0.050, 0.040])(ARC)


def frame(p: F) -> tuple[F, F, F]:
    """身体坐标：沿脊线的位置 0~1、绕脊线的角度（背 0，近镜头一侧为正，腹 ±π）、到脊线的距离"""
    d, i = nearest(SPINE, p)
    off = p - SPINE[i]
    return ARC[i], np.arctan2(-(off * SIDE[i]).sum(1) * np.sign(SIDE[i, 1]), (off * DORSAL[i]).sum(1)), d


def blade(p: F, line: list[tuple[float, ...]], width: list[float], thick: float, normal: tuple[float, float, float]) -> F:
    """一片鳍：沿曲线，宽而薄，边缘收圆"""
    c = curve(line, 40)
    d, i = nearest(c, p)
    w = np.interp(np.linspace(0, 1, len(c)), np.linspace(0, 1, len(width)), width)[i]
    n = np.array(normal) / np.linalg.norm(normal)
    off = p - c[i]
    z = off @ n
    flat = np.sqrt(np.maximum(d**2 - z**2, 0))
    h = thick * np.sqrt(w / max(width))
    return (np.sqrt((flat / w) ** 2 + (z / h) ** 2) - 1) * h


def body(p: F) -> F:
    """沿脊线排开的一串球的外包面，头部和躯干之间没有接缝"""
    c, r = SPINE[::4].astype(np.float32), GIRTH[::4].astype(np.float32)
    q = p.astype(np.float32)
    out = np.empty(len(q))
    for i in range(0, len(q), 60000):
        part = q[i:i + 60000]
        square = (part**2).sum(1)[:, None] + (c**2).sum(1)[None] - 2 * part @ c.T
        out[i:i + 60000] = (np.sqrt(np.maximum(square, 0)) - r).min(1)
    return out


def whale(p: F) -> F:
    out = body(p)
    # 胸鳍、尾鳍两叶、背鳍
    out = blend(out, blade(p, [(-0.215, -0.290, -0.060), (-0.165, -0.400, -0.125), (-0.055, -0.470, -0.195), (0.075, -0.490, -0.235)], [0.075, 0.088, 0.066, 0.016], 0.026, (0.30, -0.62, 0.72)), 0.035)
    tip = (0.495, 0.155, 0.290)
    out = blend(out, blade(p, [tip, (0.425, 0.070, 0.370), (0.320, -0.010, 0.415), (0.215, -0.060, 0.385)], [0.052, 0.092, 0.070, 0.012], 0.024, (0.40, -0.80, -0.35)), 0.030)
    out = blend(out, blade(p, [tip, (0.570, 0.185, 0.345), (0.648, 0.210, 0.385), (0.735, 0.225, 0.400)], [0.048, 0.088, 0.066, 0.010], 0.024, (-0.25, -0.90, 0.30)), 0.030)
    out = blend(out, blade(p, [(0.170, 0.050, 0.135), (0.225, 0.070, 0.190), (0.285, 0.090, 0.205)], [0.050, 0.034, 0.008], 0.018, (0.25, -0.95, 0.1)), 0.030)
    return out


def water(p: F) -> F:
    """喷出的水柱和船头般溅起的水花"""
    out = np.full(len(p), 9.0)

    def jet(line: list[tuple[float, ...]], width: list[float], k: float = 0.02) -> None:
        nonlocal out
        c = curve(line, 30)
        d, i = nearest(c, p)
        out = blend(out, d - np.interp(np.linspace(0, 1, len(c)), np.linspace(0, 1, len(width)), width)[i], k)

    x, y, z = -0.235, -0.075, 0.262
    jet([(x, y, z - 0.03), (x - 0.006, y, z + 0.07), (x - 0.004, y, z + 0.13)], [0.034, 0.024, 0.030])
    for s, k in ((-1, 1.0), (1, 1.08)):
        jet([(x, y, z + 0.09), (x + s * 0.035 * k, y, z + 0.175), (x + s * 0.100 * k, y, z + 0.195), (x + s * 0.150 * k, y, z + 0.145), (x + s * 0.140 * k, y, z + 0.095), (x + s * 0.105 * k, y, z + 0.105)], [0.024, 0.027, 0.026, 0.021, 0.014, 0.006])
    return out


WATERLINE = -0.250


def splash(rng: np.random.Generator) -> list[tuple[F, float]]:
    """水珠：水柱周围、身体两侧和尾鳍滴落"""
    out: list[tuple[F, float]] = []
    for x, y, z, r in ((-0.235, -0.075, 0.520, 0.020), (-0.425, -0.08, 0.375, 0.015), (-0.050, -0.07, 0.385, 0.017), (-0.330, -0.09, 0.500, 0.010), (-0.135, -0.09, 0.512, 0.012), (-0.462, -0.08, 0.300, 0.008), (-0.010, -0.07, 0.315, 0.009),
                       (0.300, -0.05, 0.385, 0.011), (0.255, -0.06, 0.330, 0.008), (0.655, 0.20, 0.290, 0.012), (0.690, 0.2, 0.235, 0.008), (0.600, 0.18, 0.225, 0.007)):
        out.append((np.array((x, y, z)), r))
    for side, cx, cy in ((-1, -0.62, -0.30), (1, 0.44, 0.00)):
        for _ in range(20):
            t = rng.uniform(0.35, 1)
            a = rng.uniform(0.15, 1.15)
            reach = rng.uniform(0.14, 0.34)
            out.append((np.array((cx + side * np.cos(a) * reach * t, cy + rng.uniform(-0.12, 0.08), WATERLINE + np.sin(a) * reach * 1.25 * t - 0.16 * t * t)), float(rng.uniform(0.005, 0.0125) * (1.25 - 0.6 * t))))
    return out


def sea(step: float) -> dict[str, F]:
    """海面：多组尖峰波浪，船体四周隆起并带泡沫"""
    xs, ys = np.arange(-1.02, 1.02, step), np.arange(-3.5, 0.62, step * 1.6)
    gx, gy = np.meshgrid(xs, ys)
    p = np.stack([gx.ravel(), gy.ravel(), np.zeros(gx.size)], 1)
    rng = np.random.default_rng(11)
    move = np.zeros_like(p)
    fold = np.zeros(len(p))
    waves = [(0.95, 0.040, 78, 0.9), (0.62, 0.030, 101, 2.4), (0.41, 0.017, 62, 0.3)]
    waves += [(float(w), float(w * rng.uniform(0.006, 0.017)), float(rng.normal(85, 34)), float(rng.uniform(0, 6.28))) for w in np.geomspace(0.32, 0.06, 20)]
    for length, amp, heading, phase in waves:
        k = 2 * np.pi / length
        d = np.array([np.cos(np.deg2rad(heading)), np.sin(np.deg2rad(heading)), 0])
        a = k * (p @ d) + phase
        move -= np.outer(amp * 0.85 * np.sin(a), d)
        move[:, 2] += amp * np.cos(a)
        fold += amp * k * 0.85 * np.cos(a)
    out = p + move
    near = np.abs(out[:, 1]) < 0.9
    gap = np.full(len(p), 9.0)
    at = out.copy()
    at[:, 2] += WATERLINE
    gap[near] = body(at[near])
    swell = np.exp(-np.clip(gap, 0, None) / 0.055)
    rough = noise(out, 34, 3) * 0.5 + noise(out, 80, 4) * 0.35
    out[:, 2] += WATERLINE + 0.030 * swell + 0.012 * swell * rough
    crest = smoothstep(0.42, 0.95, fold + 0.20 * rough)
    ring = smoothstep(0.150, 0.020, gap + 0.030 * rough + 0.020 * noise(out, 14, 6))
    # 船体外侧一圈圈散开的细碎泡沫
    web = smoothstep(0.10, 0.0, np.abs(noise(out, 20, 8))) * smoothstep(0.34, 0.08, gap) * 0.8
    foam = np.clip(np.maximum(np.maximum(crest * 0.95, ring), web), 0, 1)
    tall = np.clip((move[:, 2] + 0.085) / 0.19, 0, 1)
    depth = smoothstep(-0.2, -2.6, p[:, 1])  # 越靠近画面下方越深
    color = ramp(np.clip(tall * 0.95 - 0.42 * depth + 0.10, 0, 1), [(0, "0A1A52"), (0.28, "123A94"), (0.52, "1E6CC8"), (0.75, "35B0DE"), (1, "9BEBF2")])
    color = color * (1 - foam[:, None]) + rgb("F4FCFF") * foam[:, None]
    ny, nx = gx.shape
    i = np.arange(nx * ny).reshape(ny, nx)
    quads = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    relief = 4 + 17 * tall + 6 * smoothstep(0.3, -1.8, p[:, 1]) + 3.0 * foam * (1 + 0.6 * rough)
    return {"v": out, "f": quads, "color": color, "rough": 0.20 + 0.40 * foam, "relief": relief, "kind": np.zeros(len(p))}


def solid(field: object, lo: tuple[float, ...], hi: tuple[float, ...], step: float) -> tuple[F, F]:
    """从距离场取出表面：先粗算一遍，只在表面附近细算"""
    axes = [np.arange(a, b, step) for a, b in zip(lo, hi)]
    shape = tuple(len(a) for a in axes)
    k = 6
    coarse = np.stack(np.meshgrid(*[np.linspace(a[0], a[-1], len(a) // k + 2) for a in axes], indexing="ij"), -1)
    rough = field(coarse.reshape(-1, 3)).reshape(coarse.shape[:3])
    full = ndi.zoom(rough, [s / c for s, c in zip(shape, rough.shape)], order=1, grid_mode=False)
    full = full[: shape[0], : shape[1], : shape[2]]
    close = np.argwhere(np.abs(full) < step * k * 1.6)
    full[tuple(close.T)] = field(np.stack([axes[i][close[:, i]] for i in range(3)], 1))
    v, f, _, _ = marching_cubes(full, 0.0)
    return v * step + np.array(lo), f[:, ::-1].astype(np.int64)


def normals(v: F, f: F) -> F:
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    m = sparse.csr_matrix((np.ones(f.size), (f.ravel(), np.repeat(np.arange(len(f)), 3))), shape=(len(v), len(f)))
    out = m @ n
    return out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-12)


EYE_AT = (0.145, 1.60)  # 眼睛在身体坐标里的位置


def on_body(s: float, a: float, lift: float = 0.0) -> F:
    i = int(np.searchsorted(ARC, s))
    side = -SIDE[i] * np.sign(SIDE[i, 1])
    ray = DORSAL[i] * np.cos(a) + side * np.sin(a)
    t = np.linspace(0.05, 0.4, 900)[:, None]
    return SPINE[i] + ray * (t[np.argmin(np.abs(whale(SPINE[i] + ray * t)))] + lift)


def skin(v: F, n: F) -> tuple[F, F, F]:
    """鲸鱼的颜色、粗糙度，以及喉褶和嘴线的凹凸"""
    s, a, d = frame(v)
    limb = np.clip((whale(v) - body(v)) / -0.02, 0, 1)  # 鳍上为 1
    wave = 0.05 * noise(v, 9, 1)
    belly = smoothstep(1.86, 2.02, np.abs(a) + wave + 0.55 * np.clip(s - 0.42, 0, 1) * -1 - 0.10 * np.cos(np.clip(s / 0.3, 0, 1) * np.pi)) * smoothstep(0.86, 0.70, s) * (1 - limb)
    shade = np.clip(np.abs(a) / 1.95, 0, 1)
    back = ramp(shade + 0.05 * noise(v, 6, 2), [(0, "0E1F66"), (0.35, "17389A"), (0.68, "2463CC"), (1, "3E9BE6")])
    fins = ramp(np.clip(0.5 + 0.5 * n @ UP, 0, 1), [(0, "3E93E0"), (0.5, "1E50B4"), (1, "122C80")])
    color = back * (1 - limb[:, None]) + fins * limb[:, None]
    # 背上星星点点的浅斑
    rng = np.random.default_rng(5)
    spots = [(float(rng.uniform(0.05, 0.84)), float(rng.uniform(0.15, 1.75)), float(rng.uniform(0.0035, 0.0105))) for _ in range(95)]
    points = np.array([on_body(s0, a0) for s0, a0, _ in spots])
    far, which = nearest(points, v)
    size = np.array([r for _, _, r in spots])[which]
    dots = smoothstep(1.0, 0.55, far / size) * 0.62 * (1 - belly) * (1 - limb)
    color = color * (1 - dots[:, None]) + rgb("9FDCF6") * dots[:, None]
    pale = ramp(np.clip((np.abs(a) - 1.9) / 1.2, 0, 1), [(0, "F6FCFF"), (0.5, "DCEFFB"), (1, "A9CFEF")])
    color = color * (1 - belly[:, None]) + pale * belly[:, None]
    # 喉褶沿身体纵向，嘴线在浅色边界上方，尾端上扬
    lane = np.abs((np.abs(a) - 2.03) / 0.135 % 1.0 - 0.5) * 2
    groove = smoothstep(0.62, 1.0, lane) * belly * smoothstep(0.66, 0.50, s) * smoothstep(0.02, 0.07, s) * (np.abs(a) > 2.0)
    color = color * (1 - 0.75 * groove[:, None] * (1 - rgb("5F9AD6")))
    smile = 1.90 - 0.10 * smoothstep(0.10, 0.20, s) + 0.10 * smoothstep(0.06, 0.0, s)
    line = np.exp(-(((np.abs(a) - smile) * np.clip(d, 0.05, 1) / 0.0042) ** 2)) * smoothstep(0.205, 0.190, s) * (1 - limb)
    color = color * (1 - 0.78 * line[:, None])
    blush = np.exp(-((np.linalg.norm(v - on_body(0.215, 1.80), axis=1) / 0.034) ** 2)) * 0.62
    color = color * (1 - blush[:, None]) + rgb("FF8FA8") * blush[:, None]
    socket = smoothstep(0.062, 0.040, np.linalg.norm(v - on_body(*EYE_AT), axis=1))
    color = color * (1 - 0.55 * socket[:, None])
    return color, 0.24 + 0.12 * belly, 0.0085 * groove + 0.005 * line + 0.006 * socket


def model(path: Path, draft: bool) -> None:
    """建好全部网格，连同颜色和浮雕高度存成一个文件"""
    fine = 0.0075 if draft else 0.0042
    meshes: dict[str, F] = {}

    def add(name: str, v: F, f: F, color: F, rough: F, relief: F, kind: float) -> None:
        for key, value in (("v", v), ("f", f), ("color", color), ("rough", rough), ("relief", relief), ("kind", np.full(len(v), kind))):
            meshes[f"{name}.{key}"] = value

    def toward(v: F) -> F:
        """离镜头越近浮雕越高；前后差压缩到币面能容纳的范围"""
        return 14 + 34 * np.clip((v @ VIEW + 0.02) / 0.47, 0, 1) ** 0.8

    v, f = solid(whale, (-0.80, -0.62, -0.42), (0.86, 0.42, 0.62), fine)
    n = normals(v, f)
    color, rough, dent = skin(v, n)
    relief = toward(v) - 420 * dent
    add("whale", v - n * dent[:, None], f, color, rough, relief, 1)
    v, f = solid(water, (-0.46, -0.16, 0.18), (0.0, 0.01, 0.52), fine * 0.7)
    n = normals(v, f)
    streak = 0.5 + 0.5 * noise(v * [1, 1, 0.35], 46, 2)
    add("jet", v, f, ramp(np.clip(0.55 * streak + 0.35 * (n @ UP) + 0.15, 0, 1), [(0, "3AA6DE"), (0.5, "8FDDF2"), (1, "F4FDFF")]), np.full(len(v), 0.10), toward(v) - 6, 2)
    for key, value in sea(0.0065 if draft else 0.0032).items():
        meshes[f"sea.{key}"] = value
    # 水珠：统一的球面网格平移缩放
    t, u = np.meshgrid(np.linspace(0, np.pi, 15), np.linspace(0, 2 * np.pi, 24, endpoint=False), indexing="ij")
    ball = np.stack([np.sin(t) * np.cos(u), np.sin(t) * np.sin(u), np.cos(t)], -1).reshape(-1, 3)
    i = np.arange(15 * 24).reshape(15, 24)
    j = np.roll(i, -1, 1)
    quad = np.stack([i[:-1], i[1:], j[1:], j[:-1]], -1).reshape(-1, 4)
    drops = splash(np.random.default_rng(8))
    v = np.concatenate([c + ball * r for c, r in drops])
    f = np.concatenate([quad + k * len(ball) for k in range(len(drops))])
    add("drops", v, f, np.tile(rgb("BDEBFA"), (len(v), 1)), np.full(len(v), 0.08), np.concatenate([toward(c[None]) - 4 + 500 * r * (ball @ VIEW) for c, r in drops]), 2)
    # 眼睛：深色眼球、蓝色虹膜、两点高光
    eye = on_body(*EYE_AT)
    out = normals_at(eye)
    face = out * 0.55 + VIEW * 0.6 + np.array([-0.16, 0, 0.0])
    face /= np.linalg.norm(face)
    radius = 0.050
    t, u = np.meshgrid(np.linspace(0, np.pi, 90), np.linspace(0, 2 * np.pi, 120, endpoint=False), indexing="ij")
    ball = np.stack([np.sin(t) * np.cos(u), np.sin(t) * np.sin(u), np.cos(t)], -1).reshape(-1, 3)
    i = np.arange(90 * 120).reshape(90, 120)
    j = np.roll(i, -1, 1)
    quad = np.stack([i[:-1], i[1:], j[1:], j[:-1]], -1).reshape(-1, 4)
    c = np.arccos(np.clip(ball @ face, -1, 1))
    iris = ramp(np.clip(0.5 - 1.1 * (ball @ UP), 0, 1), [(0, "0B1740"), (0.45, "1B4FB0"), (1, "62D6F5")])
    color = np.where((c < 0.42)[:, None], rgb("060B1E"), np.where((c < 0.86)[:, None], iris, rgb("070D26")))
    for dx, dz, size in ((-0.34, 0.42, 0.32), (0.32, -0.36, 0.15)):
        spot = face + dx * np.array([1.0, 0, 0]) + dz * UP
        spot /= np.linalg.norm(spot)
        color = np.where((np.arccos(np.clip(ball @ spot, -1, 1)) < size)[:, None], 1.0, color)
    add("eye", eye - out * radius * 0.50 + ball * radius * [1, 1, 1.12], quad, color, np.full(len(ball), 0.05), toward(eye[None]) + 5 * np.clip(ball @ out, 0, 1), 1)
    np.savez(path, **meshes)


def normals_at(p: F) -> F:
    e = np.eye(3) * 1e-3
    n = np.array([whale((p + d)[None])[0] - whale((p - d)[None])[0] for d in e])
    return n / np.linalg.norm(n)


def convert(folder: Path, draft: bool) -> None:
    """渲染结果转成与 portrait.py 相同格式的三张图"""
    color, relief = np.load(folder / "color.npy"), np.load(folder / "relief.npy")
    alpha = np.clip(color[..., 3], 0, 1)
    light = np.clip(color[..., :3] / np.maximum(alpha, 1e-3)[..., None], 0, None)
    light = np.where(light > 0.75, 0.75 + 0.25 * (1 - np.exp(-(light - 0.75) / 0.25)), light)  # 高光缓收，不截断
    paint = np.clip(light, 0, 1) ** (1 / 2.2)
    if draft:
        Image.fromarray(u8(paint * alpha[..., None] + 0.72 * (1 - alpha[..., None]))).save(ROOT / "assets" / "preview" / "whale-draft.png")
        h = relief[..., 0] / 60
        Image.fromarray(u8(h)).save(ROOT / "assets" / "preview" / "whale-height.png")
        return
    a = np.clip(relief[..., 3], 0, 1)
    height = ndi.gaussian_filter(np.maximum(relief[..., 0], 0), 1.2)
    kind = relief[..., 1] / np.maximum(a, 1e-3)
    # 渲染的明暗也刻进浮雕并做旧，不上色时同样看得清海浪、眼睛和喉褶
    lum = paint @ np.array([0.30, 0.59, 0.11]) * alpha
    weight = np.maximum(ndi.gaussian_filter(alpha, 14), 0.05)
    detail = np.clip((ndi.gaussian_filter(lum, 2.0) - ndi.gaussian_filter(lum, 14) / weight) / 0.16, -1, 1) * np.clip(ndi.distance_transform_edt(alpha > 0.5) / 12, 0, 1)
    sea = kind < 0.5
    height = np.maximum(height + detail * np.where(sea, 5.0, 2.2), 0)
    tone = a * np.clip(0.72 * np.clip((0.50 - lum) / 0.34, 0, 1) + 0.30 * np.clip(-detail, 0, 1), 0, 0.95) * np.where(sea, 0.75, 1)
    Image.fromarray((np.clip(height / RANGE, 0, 1) * 65535).astype(np.uint16)).save(OUT / "whale.png")
    fill = ndi.distance_transform_edt(alpha < 0.5, return_distances=False, return_indices=True)
    full = np.where((alpha > 0.5)[..., None], paint, paint[tuple(fill)])
    keep = ndi.maximum_filter(alpha, 9)[..., None] > 0.02
    Image.fromarray(u8(full * keep)).save(OUT / "whale-color.webp", quality=92, method=4)
    Image.fromarray(np.dstack([u8(ndi.gaussian_filter(tone, 1.0)), u8(a * PAINT), u8(a * np.clip(kind, 0, 1))])).save(OUT / "whale-ink.png", optimize=True)


if __name__ == "__main__":
    quick = "draft" in sys.argv
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        model(work / "scene.npz", quick)
        blender = os.environ.get("BLENDER", "D:/blender/blender.exe")
        args = [str(work / "scene.npz"), str(work), *(("900", "48") if quick else ("2048", "160"))]
        script = str(Path(__file__).with_name("whale_render.py"))
        done = subprocess.run([blender, "-b", "--factory-startup", "--python-exit-code", "1", "--python", script, "--", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            sys.exit(done.stdout[-2500:] + done.stderr[-2500:])
        convert(work, quick)

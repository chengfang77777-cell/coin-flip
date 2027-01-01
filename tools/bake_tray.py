"""生成托盘用的可平铺贴图：皮革法线、胡桃木颜色。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

OUT = Path(__file__).resolve().parent.parent / "web" / "public" / "tray"
F = NDArray[np.float64]


def tile_blur(a: F, s: float | tuple[float, float]) -> F:
    return ndi.gaussian_filter(a, s, mode="wrap")


def leather(size: int = 512, cells: int = 1500) -> None:
    rng = np.random.default_rng(11)
    pts = rng.random((cells, 2)) * size
    for _ in range(3):  # Lloyd 松弛，让毛孔间距更均匀
        g = np.stack(np.meshgrid(np.arange(0, size, 2), np.arange(0, size, 2), indexing="ij"), -1).reshape(-1, 2)
        _, idx = cKDTree(pts, boxsize=size).query(g)
        d = (g - pts[idx] + size / 2) % size - size / 2
        pts = (pts + 0.6 * np.stack([np.bincount(idx, d[:, k], cells) / np.maximum(np.bincount(idx, minlength=cells), 1) for k in (0, 1)], -1)) % size
    yy, xx = np.mgrid[0:size, 0:size].astype(float)
    warp = [tile_blur(rng.normal(size=(size, size)), 9) * 42 for _ in range(2)]
    q = np.stack([(yy + warp[0]) % size, (xx + warp[1]) % size], -1).reshape(-1, 2) % size
    dist, _ = cKDTree(pts, boxsize=size).query(q, k=2)
    crease = (dist[:, 1] - dist[:, 0]).reshape(size, size)
    h = 1 - np.exp(-crease / 2.6)
    h = tile_blur(h, 1.0) * 2.1 + tile_blur(rng.normal(size=(size, size)), 1.2) * 0.35 + tile_blur(rng.normal(size=(size, size)), 26) * 9
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2
    gy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2
    n = np.stack([-gx, gy, np.ones_like(gx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    Image.fromarray(((n * 0.5 + 0.5) * 255 + 0.5).astype(np.uint8)).save(OUT / "leather-normal.webp", quality=92)


def walnut(w: int = 2048, h: int = 512) -> None:
    rng = np.random.default_rng(5)
    base = tile_blur(rng.normal(size=(h, w)), (18, 300))
    base /= base.std()
    yy = np.arange(h)[:, None] / h
    rings = np.sin(2 * np.pi * (yy * 7 + base * 0.55))
    fine = tile_blur(rng.normal(size=(h, w)), (0.9, 46))
    fine /= fine.std()
    pore = tile_blur((rng.random((h, w)) > 0.9978).astype(float), (0.7, 13))
    pore /= pore.max()
    t = np.clip(0.5 + 0.20 * rings + 0.10 * fine + 0.10 * base, 0, 1)[..., None]
    dark, light = np.array([62, 36, 22.0]), np.array([138, 88, 54.0])
    rgb = dark + (light - dark) * t
    rgb *= 1 - 0.5 * pore[..., None]
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(OUT / "walnut.webp", quality=88)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    leather()
    walnut()

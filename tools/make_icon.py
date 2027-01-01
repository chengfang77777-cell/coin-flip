"""用烘焙好的正面贴图打光，生成自适应图标前景（432×432，硬币在安全区内）。"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
COIN = ROOT / "web" / "public" / "coin" / "deepseek"
S = 1024
alb = np.asarray(Image.open(COIN / "albedo.webp").convert("RGB"), float)[:S, :S] / 255
nor = np.asarray(Image.open(COIN / "normal.webp").convert("RGB"), float)[:S, :S] / 255 * 2 - 1
orm = np.asarray(Image.open(COIN / "orm.webp").convert("RGB"), float)[:S, :S] / 255
nor[..., :2] *= 1.5
nor /= np.linalg.norm(nor, axis=-1, keepdims=True)
y, x = np.mgrid[0:S, 0:S]
dx, dy = (x - 511.5) / 512, (511.5 - y) / 512
r = np.hypot(dx, dy)
rim = -np.exp(-(((r - 0.985) / 0.014) ** 2))
nor[..., 0] += -rim * dx * 0.9
nor[..., 1] += -rim * dy * 0.9
nor /= np.linalg.norm(nor, axis=-1, keepdims=True)
l = np.array([-0.62, 0.62, 0.48])
l /= np.linalg.norm(l)
h = l + np.array([0, 0, 1.0])
h /= np.linalg.norm(h)
d = np.clip(nor @ l, 0, 1)
spec = np.clip(nor @ h, 0, 1) ** 26
ang = np.arctan2(dy, dx)
wheel = np.abs(np.cos(ang - np.deg2rad(45))) ** 14 * np.clip(r * 2, 0, 1) * (r < 0.91) * (orm[..., 1] < 0.29)
v = alb * (0.34 + 1.0 * d[..., None]) * orm[..., :1] + 0.42 * spec[..., None] + 0.24 * wheel[..., None]
rgb = np.clip(v, 0, 1) ** 0.92
alpha = np.clip((0.997 - r) * 512, 0, 1)
coin = Image.fromarray((np.dstack([rgb, alpha]) * 255).astype(np.uint8), "RGBA").resize((268, 268), Image.Resampling.LANCZOS)
icon = Image.new("RGBA", (432, 432))
shadow = Image.new("RGBA", (432, 432))
shadow.paste((6, 10, 22, 180), (92, 98), coin.getchannel("A"))
icon.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(11)))
icon.alpha_composite(coin, (82, 80))
out = ROOT / "android" / "app" / "src" / "main" / "res" / "drawable-nodpi"
out.mkdir(parents=True, exist_ok=True)
icon.save(out / "ic_coin.webp", lossless=True)
bg = Image.new("RGBA", (432, 432), (29, 49, 86, 255))
bg.alpha_composite(icon)
bg.save(ROOT / "assets" / "preview" / "icon.png")

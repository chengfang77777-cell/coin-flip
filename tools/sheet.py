"""把 assets/preview 里的几张截图横向拼成一张，方便查看。用法：sheet.py 输出名 图1 图2 ..."""
import sys
from pathlib import Path

from PIL import Image

D = Path(__file__).resolve().parent.parent / "assets" / "preview"
ims = [Image.open(D / f).convert("RGB") for f in sys.argv[2:]]
w = 480
h = round(w * ims[0].height / ims[0].width)
o = Image.new("RGB", (w * len(ims), h))
for i, im in enumerate(ims):
    o.paste(im.resize((w, h), Image.Resampling.LANCZOS), (i * w, 0))
o.save(D / sys.argv[1])

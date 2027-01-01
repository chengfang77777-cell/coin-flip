"""快速看硬币两面在不同距离下的样子：look.py 输出名。需要 npm run dev（5195）。"""
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

D = Path(__file__).resolve().parent.parent / "assets" / "preview"
shots = []
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
    page = b.new_context(viewport={"width": 393, "height": 873}, device_scale_factor=2.5).new_page()
    page.goto("http://127.0.0.1:5195/")
    page.wait_for_selector("body.ready")
    for coins, faces in ((1, "1"), (1, "0"), (12, "110100101011"), (40, "1101001010110011010010101100110100101011")):
        # 直接给定要展示的面，只用于看外观
        page.evaluate("([n, f]) => { const g = window.__game; g.setItems(n + 1, 0, true); g.values = [...f].map(Number); g.values.push(1); g.coins = n + 1; g.dice = 0; g.setItems(n, 0, true); }", [coins, faces])
        page.wait_for_timeout(600)
        f = D / f"look-{len(shots)}.png"
        page.screenshot(path=f, clip={"x": 0, "y": 60, "width": 393, "height": 560})
        shots.append(Image.open(f).convert("RGB").resize((590, 840)))
    # 空中的各种倾角：朝向光、背光、侧立
    page.evaluate("""() => { const g = window.__game; g.setItems(13, 0, true); g.setItems(12, 0, true); cancelAnimationFrame(g.raf); g.raf = 1; g.frame(1/60);
      const p = g.pose; for (let i = 0; i < 12; i++) { const a = (i % 3 - 1) * 0.7 + (i % 2 ? Math.PI : 0), b = (Math.floor(i / 3) - 1.5) * 0.45, o = i * 7;
        const sa = Math.sin(a/2), ca = Math.cos(a/2), sb = Math.sin(b/2), cb = Math.cos(b/2);
        p[o+1] = 3; p[o+3] = sa*cb; p[o+4] = sa*sb; p[o+5] = ca*sb; p[o+6] = ca*cb; }
      g.stage.setPose(p); g.stage.render(1/60); }""")
    f = D / "look-air.png"
    page.screenshot(path=f, clip={"x": 0, "y": 60, "width": 393, "height": 560})
    shots.append(Image.open(f).convert("RGB").resize((590, 840)))
    o = Image.new("RGB", (590 * len(shots), 840))
    for i, s in enumerate(shots):
        o.paste(s, (i * 590, 0))
    o.save(D / sys.argv[1])
    import os
    os._exit(0)

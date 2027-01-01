"""快速看硬币两面在不同距离下的样子：look.py [人物…]，不带参数时四款都看。需要 npm run dev（5195）。"""
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

D = Path(__file__).resolve().parent.parent / "assets" / "preview"
CLIP = {"x": 0, "y": 60, "width": 393, "height": 560}
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
    page = b.new_context(viewport={"width": 393, "height": 873}, device_scale_factor=2.5).new_page()
    page.goto("http://127.0.0.1:5195/")
    page.wait_for_selector("body.ready")
    for design in sys.argv[1:] or ("claude", "deepseek", "gemini", "gpt"):
        page.evaluate("async d => { const g = window.__game; await g.stage.setDesign(d); g.wake(); }", design)
        shots = []
        for coins, faces in ((1, "1"), (1, "0"), (12, "110100101011"), (40, "1101001010110011010010101100110100101011")):
            # 直接给定要展示的面，只用于看外观
            page.evaluate("([n, f]) => { const g = window.__game; g.setItems(n + 1, 0, true); g.values = [...f].map(Number); g.values.push(1); g.coins = n + 1; g.dice = 0; g.setItems(n, 0, true); }", [coins, faces])
            page.wait_for_timeout(500)
            f = D / f"look-{design}-{len(shots)}.png"
            page.screenshot(path=f, clip=CLIP)
            shots.append(Image.open(f).convert("RGB").resize((590, 840)))
        # 三种上色方式，正反面各一张
        for finish in ("silver", "accent", "color"):
            for face in (1, 0):
                page.evaluate("([n, f]) => { const g = window.__game; g.stage.setFinish(n); g.setItems(2, 0, true); g.values = [f, 1]; g.setItems(1, 0, true); g.wake(); }", [finish, face])
                page.wait_for_timeout(350)
                page.screenshot(path=D / f"finish-{design}-{finish}-{face}.png", clip={"x": 78, "y": 217, "width": 237, "height": 230})
        o = Image.new("RGB", (590 * len(shots), 840))
        for i, s in enumerate(shots):
            o.paste(s, (i * 590, 0))
        o.save(D / f"look-{design}.png")
        print(design, flush=True)
    os._exit(0)

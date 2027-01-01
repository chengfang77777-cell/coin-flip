"""在独立 Chrome 里用手机视口、触摸输入和 CPU 降速测最终构建产物。先启动 npm run preview（5196）。

用法：python tools/phone_test.py <硬币数> <骰子数> <CPU 降速倍数>
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

coins, dice, slow = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
tag = f"{coins}-{dice}"
out = Path(__file__).resolve().parent.parent / "assets" / "preview"
PROBE = """() => { window.__f = []; window.__long = 0; let last = 0;
  const tick = (t) => { if (last) window.__f.push(t - last); last = t; window.__id = requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  new PerformanceObserver(l => { for (const e of l.getEntries()) window.__long = Math.max(window.__long, e.duration); }).observe({ entryTypes: ['longtask'] }); }"""

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist"])
    ctx = browser.new_context(viewport={"width": 393, "height": 873}, device_scale_factor=2.75, is_mobile=True, has_touch=True, reduced_motion="reduce")
    ctx.add_init_script(f"localStorage.setItem('coinflip.settings.v1', JSON.stringify({{coins:{coins},dice:{dice},hinted:true}}))")
    page = ctx.new_page()
    logs: list[str] = []
    page.on("console", lambda m: logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    cdp = ctx.new_cdp_session(page)
    page.goto("http://127.0.0.1:5196/")
    page.wait_for_selector("body.ready")
    gpu = page.evaluate("() => { const g = document.createElement('canvas').getContext('webgl2'); const e = g.getExtension('WEBGL_debug_renderer_info'); return g.getParameter(e.UNMASKED_RENDERER_WEBGL); }")
    page.wait_for_timeout(900)
    page.screenshot(path=out / f"start-{tag}.png")
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": slow})
    box = page.locator("#toss").bounding_box()
    assert box
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    results = []
    for k, hold in enumerate((60, 700, 1300)):
        page.evaluate(PROBE)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        page.wait_for_timeout(hold)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        if k == 1:  # 截图本身会停顿一帧，这一次的最差帧不作数
            page.wait_for_timeout(750)
            page.screenshot(path=out / f"fly-{tag}.png")
        page.wait_for_function("document.getElementById('toss').getAttribute('aria-disabled') === 'true'", timeout=8000)
        page.wait_for_function("document.getElementById('toss').getAttribute('aria-disabled') === 'false'", timeout=20000)
        f = sorted(page.evaluate("() => { cancelAnimationFrame(window.__id); return window.__f; }"))
        results.append({"按住ms": hold, "秒": round(sum(f) / 1000, 2), "平均fps": round(1000 * len(f) / sum(f), 1), "p95帧ms": round(f[int(len(f) * 0.95)], 1), "最差帧ms": round(f[-1], 1), "长任务ms": page.evaluate("window.__long"), "结果": page.inner_text("#result").replace("\n", " ")})
    page.wait_for_timeout(1300)
    page.screenshot(path=out / f"result-{tag}.png")
    stats = page.evaluate("JSON.parse(localStorage['coinflip.stats.v1'])")
    print(json.dumps({"硬币": coins, "骰子": dice, "CPU降速": slow, "GPU": gpu[:60], "投掷": results, "统计枚数": stats["coins"], "统计点数": stats["pips"], "日志": logs[:5]}, ensure_ascii=False), flush=True)
    os._exit(0)  # 关闭无头浏览器偶尔会挂住，结果已经输出，直接退出

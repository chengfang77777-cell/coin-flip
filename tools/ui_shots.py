"""在开发页（5195）截取主界面和各弹层，并检查文字溢出。360×800，等于实测手机的页面尺寸。
用法：ui_shots.py <zh-CN|zh-TW|en>，输出 assets/preview/ui-<语言>.png"""
import io
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

LANG = sys.argv[1]
D = Path(__file__).resolve().parent.parent / "assets" / "preview"
OVERFLOW = """() => [...document.querySelectorAll('.panel *, .top *, .sheet.on *')].filter(e => {
  const r = e.getBoundingClientRect();
  return r.width && !e.closest('svg') && (r.right > innerWidth + 1 || r.left < -1 || (e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).display !== 'inline'));
}).map(e => e.tagName + '#' + e.id + '.' + e.className + ' ' + e.textContent.trim().slice(0, 30))"""
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
    # 不预设语言，由系统语言自动选中，顺便检验识别
    page = b.new_context(viewport={"width": 360, "height": 800}, device_scale_factor=2, locale=LANG).new_page()
    logs: list[str] = []
    page.on("console", lambda m: logs.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: logs.append(str(e)))
    page.goto("http://127.0.0.1:5195/")
    page.wait_for_selector("body.ready")
    page.evaluate("async () => { await import('/test/filmstrip.js'); }")
    shots: list[Image.Image] = []

    def snap(name: str) -> None:
        page.wait_for_timeout(550)
        for bad in page.evaluate(OVERFLOW):
            logs.append(f"溢出 {name}: {bad}")
        shots.append(Image.open(io.BytesIO(page.screenshot())).convert("RGB"))

    def close() -> None:
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

    page.wait_for_function("getComputedStyle(document.getElementById('view')).opacity === '1'")
    snap("首次提示")
    page.evaluate("async () => { await window.verify(1, 1, 1); }")
    snap("单枚单颗")
    page.evaluate("async () => { await window.verify(12, 7, 3); }")
    snap("多枚")
    page.evaluate("async () => { await window.verify(100, 30, 1); }")
    snap("最多")
    page.click("#dice")
    snap("键盘")
    close()
    page.click("#open-settings")
    snap("设置")
    page.evaluate("document.querySelector('#sheet-settings .scroll').scrollTop = 1e5")
    page.click("#selftest")
    page.wait_for_function("!document.getElementById('selftest').disabled")
    page.evaluate("document.querySelector('#sheet-settings .scroll').scrollTop = 1e5")
    snap("设置底部")
    close()
    page.click("#open-stats")
    snap("统计")
    page.click("#reset")
    snap("清空确认")
    page.click("#keep-no")
    page.evaluate("document.getElementById('stats-body').scrollTop = 1e5")
    snap("统计底部")
    close()
    o = Image.new("RGB", (720 * 5, 1600 * 2))
    for i, s in enumerate(shots):
        o.paste(s, (i % 5 * 720, i // 5 * 1600))
    o.resize((o.width * 5 // 9, o.height * 5 // 9), Image.Resampling.LANCZOS).save(D / f"ui-{LANG}.png")
    print(LANG, page.evaluate("document.documentElement.lang + ' ' + document.title"), logs, flush=True)
    os._exit(0)

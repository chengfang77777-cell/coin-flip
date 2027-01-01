"""检查各种数量下硬币和骰子是否始终在画面内：framing.py <次数> [硬币+骰子…]。需要 npm run dev（5195）。"""
import os
import sys

from playwright.sync_api import sync_playwright

CASES = sys.argv[2:] or ["1+0", "2+0", "3+0", "0+1", "0+3", "2+1", "4+0", "5+2", "8+0", "12+0", "10+5", "18+0", "40+10", "100+30"]
bad = 0
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
    page = b.new_context(viewport={"width": 393, "height": 873}).new_page()
    page.goto("http://127.0.0.1:5195/")
    page.wait_for_selector("body.ready")
    page.evaluate("async () => { await import('/test/framing.js'); }")
    for case in CASES:
        coins, dice = map(int, case.split("+"))
        r = page.evaluate("a => window.framing(...a)", [coins, dice, int(sys.argv[1])])
        bad += r["throws"]
        print(f"{case}：{sys.argv[1]} 次里有 {r['throws']} 次出画面，出画面帧 {r['outside']}/{r['frames']}，最远到边界的 {r['worst']:.0%}", flush=True)
print("全部在画面内" if not bad else f"共 {bad} 次出画面", flush=True)
os._exit(0)

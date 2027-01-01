"""在开发页（5195）里连投，核对画面朝上的面与计数一致：verify_view.py <硬币> <骰子> <次数>"""
import os
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
    page = b.new_context(viewport={"width": 393, "height": 873}).new_page()
    page.goto("http://127.0.0.1:5195/")
    page.wait_for_selector("body.ready")
    page.evaluate("async () => { await import('/test/filmstrip.js'); }")
    print(page.evaluate("a => window.verify(...a)", [int(v) for v in sys.argv[1:4]]), flush=True)
    os._exit(0)

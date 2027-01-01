"""录制演示视频。画面逐帧渲染，不受电脑快慢影响；声音按撞击时刻用应用自己的音效混出。需要 npm run dev（5195）和 ffmpeg。

demo.py scene <序号>   录一段，可并行
demo.py compose        拼成 docs/demo.mp4
demo.py preview        由成片生成 docs/images/demo.webp
"""
import base64
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "assets" / "preview" / "demo"
FPS = 60
VIEW = {"width": 375, "height": 812}
SCENES = [
    ("按住蓄力，松手抛出", "Hold to charge, release to toss"),
    ("四款头像硬币", "Four portrait coins"),
    ("银色、点缀、彩色三种上色", "Silver, accent and color finishes"),
    ("慢动作查看翻转", "Every flip in slow motion"),
    ("硬币和骰子一起投", "Coins and dice in one toss"),
    ("最多 100 枚硬币、30 颗骰子", "Up to 100 coins and 30 dice"),
    ("四种底盘颜色，三种语言", "Four tray colors, three languages"),
    ("点数分布与历史记录", "Distribution and toss history"),
]

SETUP = """async () => {
  await import('/test/filmstrip.js');
  const g = window.__game;
  cancelAnimationFrame(g.raf); g.raf = 1;  // 停掉自动循环，逐帧推进
  const bank = [], log = []; let now = 0;
  g.audio.play = (buffer, volume, rate, pan) => {
    if (!buffer) return;
    if (!bank.includes(buffer)) bank.push(buffer);
    log.push([now, bank.indexOf(buffer), volume, rate, pan]);
  };
  const dot = document.createElement('div');
  dot.style.cssText = 'position:fixed;width:44px;height:44px;margin:-22px;border-radius:50%;background:#fff7;box-shadow:0 0 0 1.5px #0003,0 2px 10px #0004;z-index:99;opacity:0;pointer-events:none';
  document.body.append(dot);
  const at = (el) => { const b = el.getBoundingClientRect(); dot.style.left = b.x + b.width / 2 + 'px'; dot.style.top = b.y + b.height / 2 + 'px'; };
  let fade = 0, holding = false;
  window.demo = {
    down(sel) { at(document.querySelector(sel)); holding = true; fade = 1; },
    up() { holding = false; },
    tap(sel) { const el = document.querySelector(sel); at(el); fade = 1; el.click(); },
    press() { this.down('#toss'); document.getElementById('toss').classList.add('down'); g.press(); },
    release(p) { this.up(); document.getElementById('toss').classList.remove('down'); g.release(p); },
    get idle() { return g.phase === 'idle'; },
    async step(dt) {
      if (g.playback && !g.playback.complete) while (!g.playback.complete) await new Promise((r) => setTimeout(r, 5));
      g.frame(dt); now += dt;
      if (!holding) fade = Math.max(0, fade - dt * 3.2);
      dot.style.opacity = Math.min(1, fade * 1.6);
      for (const a of document.getAnimations()) {
        a.pause(); a.demoTime = (a.demoTime ?? 0) + dt * 1000;
        if (a.demoTime >= a.effect.getComputedTiming().endTime) a.finish(); else a.currentTime = a.demoTime;
      }
    },
    async sound() {
      const ctx = new OfflineAudioContext(2, Math.ceil(48000 * now), 48000);
      const lim = ctx.createDynamicsCompressor();
      lim.threshold.value = -14; lim.ratio.value = 8; lim.attack.value = 0.002; lim.release.value = 0.09;
      const master = ctx.createGain(); master.gain.value = 0.55; master.connect(lim).connect(ctx.destination);
      for (const [t, i, volume, rate, pan] of log) {
        const s = ctx.createBufferSource(); s.buffer = bank[i]; s.playbackRate.value = rate;
        const v = ctx.createGain(); v.gain.value = volume;
        const p = ctx.createStereoPanner(); p.pan.value = Math.max(-0.8, Math.min(0.8, pan));
        s.connect(v).connect(p).connect(master); s.start(t);
      }
      const r = await ctx.startRendering(), n = r.length, out = new Float32Array(n * 2);
      const [a, b] = [r.getChannelData(0), r.getChannelData(1)];
      for (let i = 0; i < n; i++) { out[i * 2] = a[i]; out[i * 2 + 1] = b[i]; }
      const bytes = new Uint8Array(out.buffer); let text = '';
      for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode(...bytes.subarray(i, i + 32768));
      return btoa(text);
    },
  };
}"""


def record(index: int) -> None:
    TMP.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=d3d11", "--ignore-gpu-blocklist"])
        page = b.new_context(viewport=VIEW, device_scale_factor=2, locale="zh-CN").new_page()
        design, coins, dice = [("deepseek", 1, 0), ("deepseek", 2, 0), ("gemini", 1, 0), ("claude", 1, 0), ("gemini", 6, 3), ("deepseek", 100, 30), ("gpt", 3, 2), ("claude", 20, 6)][index]
        slow = "true" if index == 3 else "false"
        page.add_init_script(f"localStorage['coinflip.settings.v1'] ??= JSON.stringify({{design:'{design}',coins:{coins},dice:{dice},slow:{slow},hinted:true}})")
        page.goto("http://127.0.0.1:5195/")
        page.wait_for_selector("body.ready")
        page.wait_for_timeout(1800)  # 等音效合成和画面淡入结束
        page.evaluate(SETUP)
        clip = TMP / f"clip-{index}.mp4"
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", str(clip)], stdin=subprocess.PIPE)
        assert ff.stdin

        def frame() -> None:
            page.evaluate(f"window.demo.step(1 / {FPS})")
            ff.stdin.write(page.screenshot(type="jpeg", quality=95))

        def wait(seconds: float) -> None:
            for _ in range(round(seconds * FPS)):
                frame()

        def tap(selector: str, after: float) -> None:
            page.evaluate("s => window.demo.tap(s)", selector)
            wait(after)

        def toss(hold: float, rest: float) -> None:
            page.evaluate("window.demo.press()")
            wait(hold)
            page.evaluate("window.demo.release(-1)")
            for _ in range(14 * FPS):
                frame()
                if page.evaluate("window.demo.idle"):
                    break
            wait(rest)

        play(index, page, wait, tap, toss)
        ff.stdin.close()
        ff.wait()
        (TMP / f"clip-{index}.pcm").write_bytes(base64.b64decode(page.evaluate("window.demo.sound()")))
        print("完成", index, flush=True)
        os._exit(ff.returncode)


def play(index: int, page: Page, wait, tap, toss) -> None:
    if index == 0:
        wait(0.6)
        toss(0.85, 1.3)
    elif index == 1:
        # 两枚硬币一正一反，同时看到两面
        page.evaluate("() => { const g = window.__game; g.setItems(3, 0, true); g.values = [1, 0, 1]; g.setItems(2, 0, true); }")
        wait(1.3)
        for i in (2, 3, 4):
            tap("#open-settings", 0.45)
            tap(f"#set-design button:nth-child({i})", 0.45)
            page.evaluate("document.querySelector('.scrim').click()")
            wait(1.25)
    elif index == 2:
        wait(0.6)
        for i in (1, 2, 3):
            tap("#open-settings", 0.45)
            tap(f"#set-finish button:nth-child({i})", 0.45)
            page.evaluate("document.querySelector('.scrim').click()")
            wait(1.15)
    elif index == 3:
        wait(0.2)
        toss(0.25, 0.9)
    elif index == 4:
        wait(0.4)
        toss(0.7, 1.5)
    elif index == 5:
        wait(0.5)
        toss(0.8, 1.6)
    elif index == 6:
        wait(0.3)
        tap("#open-settings", 0.8)
        tap("#set-lining button:nth-child(3)", 0.75)
        tap("#set-language button:nth-child(2)", 1.0)
        tap("#set-language button:nth-child(3)", 1.0)
        page.evaluate("document.querySelector('.scrim').click()")
        wait(0.5)
        toss(0.45, 1.3)
    else:
        page.evaluate("async () => { await window.verify(20, 6, 14); window.__game.raf = 1; }")
        wait(0.5)
        tap("#open-stats", 1.6)
        for i in range(round(1.5 * FPS)):
            k = (i + 1) / (1.5 * FPS)
            page.evaluate("k => { const s = document.getElementById('stats-body'); s.scrollTop = (s.scrollHeight - s.clientHeight) * k * k * (3 - 2 * k) * 0.62; }", k)
            wait(1 / FPS)
        wait(1.5)


W, H = 1920, 1080
PH = 984
PW = round(PH * VIEW["width"] / VIEW["height"])
PX, PY = 1180, (H - PH) // 2


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(f"C:/Windows/Fonts/{'msyhbd' if bold else 'msyh'}.ttc", size)


def backdrop(zh: str, en: str) -> Image.Image:
    im = Image.new("RGB", (W, H), "#d8d1c3")
    shade = Image.new("L", (W, H))
    ImageDraw.Draw(shade).rounded_rectangle((PX + 6, PY + 18, PX + PW + 6, PY + PH + 18), 46, fill=120)
    im.paste(Image.new("RGB", (W, H), "#3a2f1c"), mask=shade.filter(ImageFilter.GaussianBlur(26)))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((PX - 7, PY - 7, PX + PW + 7, PY + PH + 7), 49, fill="#171c26")
    icon = Image.open(ROOT / "assets" / "preview" / "icon.png").convert("RGB").resize((104, 104), Image.Resampling.LANCZOS)
    mask = Image.new("L", (416, 416))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 415, 415), 96, fill=255)
    im.paste(icon, (150, 300), mask.resize((104, 104), Image.Resampling.LANCZOS))
    d.text((284, 300), "掷硬币", font=font(44, True), fill="#171c26")
    d.text((284, 362), "Coin Flip", font=font(28), fill="#5b5f68")
    d.text((150, 480), zh, font=font(62, True), fill="#171c26")
    d.text((150, 580), en, font=font(36), fill="#5b5f68")
    return im


def merge(i: int) -> None:
    """把一段录屏放进背景图里的手机框"""
    backdrop(*SCENES[i]).save(TMP / f"bg-{i}.png")
    graph = (f"[1:v]scale={PW}:{PH}:flags=bicubic,format=yuv420p[p];[2:v]format=gray[m];[p][m]alphamerge[r];"
             f"[0:v]format=yuv420p[b];[b][r]overlay={PX}:{PY}:shortest=1,setsar=1[v]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(TMP / f"bg-{i}.png"), "-i", str(TMP / f"clip-{i}.mp4"),
                    "-i", str(TMP / "mask.png"), "-filter_complex", graph, "-map", "[v]", "-frames:v", str(frames(TMP / f"clip-{i}.mp4")),
                    "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-threads", "4", str(TMP / f"part-{i}.mp4")], check=True)


def frames(path: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return int(out.strip().strip(","))


def compose() -> None:
    (ROOT / "docs" / "images").mkdir(parents=True, exist_ok=True)
    mask = Image.new("L", (PW * 4, PH * 4))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, PW * 4 - 1, PH * 4 - 1), 168, fill=255)
    mask.resize((PW, PH), Image.Resampling.LANCZOS).save(TMP / "mask.png")
    order = range(len(SCENES))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(merge, order))
    # 声音按每段的帧数补齐或截断，拼起来不会错位
    with open(TMP / "all.pcm", "wb") as f:
        for i in order:
            size = frames(TMP / f"part-{i}.mp4") * 48000 // FPS * 8
            f.write((TMP / f"clip-{i}.pcm").read_bytes()[:size].ljust(size, b"\0"))
    (TMP / "list.txt").write_text("".join(f"file 'part-{i}.mp4'\n" for i in order), encoding="utf-8")
    demo = ROOT / "docs" / "demo.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(TMP / "list.txt"), "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", str(TMP / "all.pcm"),
                    "-c:v", "copy", "-af", "volume=-2dB,alimiter=limit=0.84:level=false", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(demo)], check=True)


def preview() -> None:
    """README 里自动播放的动图"""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ROOT / "docs" / "demo.mp4"), "-vf", "fps=12,scale=820:-2:flags=bicubic", "-an", "-c:v", "libwebp_anim",
                    "-quality", "55", "-compression_level", "4", "-loop", "0", str(ROOT / "docs" / "images" / "demo.webp")], check=True)


if sys.argv[1] == "scene":
    record(int(sys.argv[2]))
elif sys.argv[1] == "compose":
    compose()
else:
    preview()

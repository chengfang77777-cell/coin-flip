import { fairBits } from "./core/rng.ts";
import { Game, type Phase } from "./game.ts";
import { LANGUAGES, setLang, systemLang, t, type Lang } from "./i18n.ts";
import { DESIGNS, FINISHES, type Design } from "./scene/coin.ts";
import { Stage } from "./scene/stage.ts";
import { LININGS, type Lining } from "./scene/tray.ts";
import { loadSettings, saveSettings, Stats } from "./stats.ts";
import { Amounts } from "./ui/amounts.ts";
import { quiet, redrawResult, showResult, showTotal } from "./ui/results.ts";
import { closeSheet, openSheet } from "./ui/sheets.ts";
import { renderStats } from "./ui/statsView.ts";

const $ = <T extends HTMLElement = HTMLElement>(id: string): T => document.getElementById(id) as T;
const settings = loadSettings();
if (!(settings.design in DESIGNS)) settings.design = "deepseek";
if (!FINISHES.includes(settings.finish)) settings.finish = "color";
if (!(settings.lining in LININGS)) settings.lining = "ink";
if (!(settings.language in LANGUAGES)) settings.language = systemLang();
setLang(settings.language);
const stats = new Stats();

const canvas = $<HTMLCanvasElement>("view");
const tossButton = $<HTMLButtonElement>("toss");

function fatal(message: string): void {
  const box = $("fatal");
  box.textContent = message;
  box.hidden = false;
}

async function boot(): Promise<void> {
  let stage: Stage;
  try {
    stage = await Stage.create(canvas, settings.design);
  } catch {
    fatal(t.noStage);
    return;
  }

  const game = new Game(stage, {
    phase: onPhase,
    charge: (p) => {
      $("charge").style.transform = `scaleX(${p})`;
    },
    result: (faces, dice) => {
      stats.record(faces, dice);
      showTotal(stats);
      showResult(faces, dice);
      if (!settings.hinted) {
        settings.hinted = true;
        saveSettings(settings);
      }
    },
    error: fatal,
  });

  const amounts = new Amounts(
    settings,
    () => {
      if (game.phase !== "idle") return false;
      saveSettings(settings);
      quiet(() => t.ready(amounts.text));
      game.setItems(settings.coins, settings.dice);
      return true;
    },
    () => game.haptics.tick(),
  );

  function onPhase(phase: Phase): void {
    const idle = phase === "idle";
    if (idle) amounts.refresh();
    else amounts.lock();
    tossButton.setAttribute("aria-disabled", String(phase === "flick" || phase === "fly"));
    drawToss(phase);
    if (phase === "hold") quiet(() => t.charging);
    if (phase === "flick") $("charge").style.transform = "scaleX(0)";
    if (phase === "fly") quiet(() => t.waiting);
  }

  function drawToss(phase: Phase): void {
    $("toss-label").textContent = phase === "hold" ? t.release : phase === "idle" ? t.toss : t.tossing;
  }

  const layout = (): void => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const panel = $("panel").getBoundingClientRect();
    const landscape = panel.top <= 0;
    const width = landscape ? w - panel.width : w;
    canvas.style.width = `${width}px`;
    stage.resize(width, h, landscape ? 0 : $("open-stats").getBoundingClientRect().bottom + 6, landscape ? 0 : h - panel.top + 4);
    game.wake();
  };

  game.audio.enabled = settings.sound;
  game.haptics.enabled = settings.haptics;
  game.slow = settings.slow;
  stage.setQuality(settings.quality);
  layout();
  stage.setFinish(settings.finish);
  stage.setLining(settings.lining);
  game.setItems(settings.coins, settings.dice, true);
  window.addEventListener("resize", layout);

  // 投掷按钮：按住蓄力，松手抛出
  const press = (): void => {
    if (game.phase !== "idle") return;
    tossButton.classList.add("down");
    game.press();
  };
  const release = (): void => {
    tossButton.classList.remove("down");
    game.release();
  };
  tossButton.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    tossButton.setPointerCapture(e.pointerId);
    press();
  });
  tossButton.addEventListener("pointerup", release);
  tossButton.addEventListener("pointercancel", release);
  tossButton.addEventListener("contextmenu", (e) => e.preventDefault());
  tossButton.addEventListener("keydown", (e) => {
    if ((e.key === " " || e.key === "Enter") && !e.repeat) press();
  });
  tossButton.addEventListener("keyup", (e) => {
    if (e.key === " " || e.key === "Enter") release();
  });
  // 读屏软件只会发 click，没有按下和松开
  tossButton.addEventListener("click", (e) => {
    if (e.detail === 0 && game.phase === "idle") {
      game.press();
      game.release(0.45);
    }
  });

  // 在硬币区域向上甩也能投掷，速度决定力度
  let swipe: { id: number; y: number; t: number } | undefined;
  canvas.addEventListener("pointerdown", (e) => {
    swipe = { id: e.pointerId, y: e.clientY, t: e.timeStamp };
  });
  canvas.addEventListener("pointerup", (e) => {
    if (!swipe || swipe.id !== e.pointerId) return;
    const dy = swipe.y - e.clientY;
    const dt = Math.max(16, e.timeStamp - swipe.t);
    swipe = undefined;
    if (dy < 50 || dt > 600 || game.phase !== "idle") return;
    game.press();
    game.release(Math.min(1, Math.max(0.1, (dy / dt - 0.3) / 2.2)));
  });
  canvas.addEventListener("pointercancel", () => {
    swipe = undefined;
  });

  // 统计与设置
  $("open-stats").addEventListener("click", () => {
    renderStats($("stats-body"), stats, () => showTotal(stats));
    $("stats-body").scrollTop = 0;
    openSheet("sheet-stats");
  });
  $("open-settings").addEventListener("click", () => openSheet("sheet-settings"));
  const toggle = (id: string, key: "sound" | "haptics" | "slow", apply: (on: boolean) => void): void => {
    const input = $<HTMLInputElement>(id);
    input.checked = settings[key];
    input.addEventListener("change", () => {
      settings[key] = input.checked;
      apply(input.checked);
      saveSettings(settings);
      game.haptics.tick();
    });
  };
  toggle("set-sound", "sound", (on) => (game.audio.enabled = on));
  toggle("set-haptics", "haptics", (on) => (game.haptics.enabled = on));
  toggle("set-slow", "slow", (on) => (game.slow = on));
  const segment = <K extends "quality" | "finish">(id: string, key: K, apply: (v: (typeof settings)[K]) => void): void => {
    const options = [...$(id).querySelectorAll<HTMLButtonElement>("button")];
    const draw = (): void => {
      for (const b of options) {
        const on = b.dataset.v === settings[key];
        b.setAttribute("aria-checked", String(on));
        b.tabIndex = on ? 0 : -1;
      }
    };
    for (const [i, b] of options.entries()) {
      b.addEventListener("click", () => {
        settings[key] = b.dataset.v as (typeof settings)[K];
        saveSettings(settings);
        draw();
        apply(settings[key]);
        game.wake();
      });
      b.addEventListener("keydown", (e) => {
        const move = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!move) return;
        const next = options[(i + move + options.length) % options.length];
        next.focus();
        next.click();
      });
    }
    draw();
  };
  segment("set-quality", "quality", (q) => stage.setQuality(q));
  segment("set-finish", "finish", (f) => stage.setFinish(f));

  const designs = (Object.keys(DESIGNS) as Design[]).map((key) => {
    const b = document.createElement("button");
    b.setAttribute("role", "radio");
    b.ariaLabel = DESIGNS[key];
    b.style.backgroundImage = `url(coin/${key}/thumb.webp)`;
    b.addEventListener("click", () => {
      settings.design = key;
      saveSettings(settings);
      drawDesign();
      game.haptics.tick();
      void stage.setDesign(key).then(() => game.wake());
    });
    return { key, b };
  });
  const drawDesign = (): void => {
    for (const { key, b } of designs) b.setAttribute("aria-checked", String(key === settings.design));
    $("design-name").textContent = DESIGNS[settings.design];
  };
  $("set-design").append(...designs.map(({ b }) => b));
  drawDesign();

  const swatches = (Object.keys(LININGS) as Lining[]).map((key) => {
    const b = document.createElement("button");
    b.setAttribute("role", "radio");
    b.style.setProperty("--c", LININGS[key].chip);
    b.addEventListener("click", () => {
      settings.lining = key;
      saveSettings(settings);
      drawLining();
      stage.setLining(key);
      game.haptics.tick();
      game.wake();
    });
    return { key, b };
  });
  const drawLining = (): void => {
    for (const { key, b } of swatches) {
      b.setAttribute("aria-checked", String(key === settings.lining));
      b.ariaLabel = t.linings[key];
    }
  };
  $("set-lining").append(...swatches.map(({ b }) => b));
  drawLining();

  const languages = (Object.keys(LANGUAGES) as Lang[]).map((key) => {
    const b = document.createElement("button");
    b.setAttribute("role", "radio");
    b.lang = key;
    b.textContent = LANGUAGES[key];
    b.addEventListener("click", () => {
      settings.language = key;
      saveSettings(settings);
      game.haptics.tick();
      drawLanguage();
    });
    return { key, b };
  });
  /** 换上当前语言的全部文字 */
  const drawLanguage = (): void => {
    setLang(settings.language);
    for (const { key, b } of languages) b.setAttribute("aria-checked", String(key === settings.language));
    drawLining();
    drawToss(game.phase);
    amounts.refresh();
    if (game.phase !== "idle") amounts.lock();
    showTotal(stats);
    redrawResult();
    $("verdict").textContent = "";
  };
  $("set-language").append(...languages.map(({ b }) => b));

  const selftest = $<HTMLButtonElement>("selftest");
  selftest.addEventListener("click", () => {
    const total = 1_000_000;
    const part = 25_000;
    let done = 0;
    let heads = 0;
    selftest.disabled = true;
    const step = (): void => {
      for (const b of fairBits(part)) heads += b;
      done += part;
      $("verdict").textContent = t.testProgress(done);
      if (done < total) {
        requestAnimationFrame(step);
        return;
      }
      const z = Math.abs(heads - total / 2) / Math.sqrt(total / 4);
      $("verdict").textContent = t.testResult(heads, `${((heads / total) * 100).toFixed(3)}%`, total - heads, z < 3.29);
      selftest.disabled = false;
    };
    step();
  });

  window.coinBack = closeSheet;
  window.coinPause = (): void => game.audio.suspend();
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) game.audio.suspend();
  });
  canvas.addEventListener("webglcontextrestored", () => {
    stage.rebuild();
    game.wake();
  });

  quiet(() => (settings.hinted ? t.ready(amounts.text) : t.hint));
  drawLanguage();
  await stage.warmUp();
  void game.audio.prepare();
  document.body.classList.add("ready");
  window.CoinHost?.ready();
  if (import.meta.env.DEV) Object.assign(window, { __game: game, __stage: stage });
}

void boot();

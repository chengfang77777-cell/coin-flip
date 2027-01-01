import { MAX_COINS, MAX_DICE } from "../core/spec.ts";
import { t } from "../i18n.ts";
import type { Settings } from "../stats.ts";
import { closeSheet, openSheet } from "./sheets.ts";

export type Kind = "coins" | "dice";

const KINDS = {
  coins: { max: MAX_COINS, presets: [1, 2, 5, 10, 20, 50, 100] },
  dice: { max: MAX_DICE, presets: [0, 1, 2, 3, 5, 10, 30] },
} as const;
const BOTH = ["coins", "dice"] as const;
const $ = <T extends HTMLElement = HTMLElement>(id: string): T => document.getElementById(id) as T;

/** 两组数量：加减按钮（长按连续）、数字键盘弹层 */
export class Amounts {
  private readonly settings: Settings;
  private readonly changed: () => boolean;
  private readonly tick: () => void;
  private editing: Kind = "coins";
  private entry = "";
  private fresh = true;

  /** changed 返回 false 表示当前不能改（正在投掷） */
  constructor(settings: Settings, changed: () => boolean, tick: () => void) {
    this.settings = settings;
    this.changed = changed;
    this.tick = tick;
    const bound = (v: number, max: number): number => Math.min(max, Math.max(0, Math.round(v) || 0));
    for (const kind of BOTH) settings[kind] = bound(settings[kind], KINDS[kind].max);
    if (settings.coins + settings.dice === 0) settings.coins = 1;
    for (const kind of BOTH) this.bindStepper(kind);
    this.bindKeypad();
    this.refresh();
  }

  /** 两样至少留一个 */
  private least(kind: Kind): number {
    return this.settings[kind === "coins" ? "dice" : "coins"] > 0 ? 0 : 1;
  }

  get text(): string {
    const { coins, dice } = this.settings;
    return [coins ? t.coins(coins) : "", dice ? t.dice(dice) : ""].filter(Boolean).join(t.join);
  }

  refresh(): void {
    for (const kind of BOTH) {
      $<HTMLButtonElement>(kind).disabled = false;
      $(kind).querySelector("b")!.textContent = String(this.settings[kind]);
      $(kind).querySelector("span")!.textContent = kind === "coins" ? t.coinLabel(this.settings.coins) : t.diceLabel(this.settings.dice);
      $<HTMLButtonElement>(`${kind}-minus`).disabled = this.settings[kind] <= this.least(kind);
      $<HTMLButtonElement>(`${kind}-plus`).disabled = this.settings[kind] >= KINDS[kind].max;
    }
  }

  lock(): void {
    for (const b of document.querySelectorAll<HTMLButtonElement>(".stepper button")) b.disabled = true;
  }

  private set(kind: Kind, n: number): void {
    const before = this.settings[kind];
    const next = Math.min(KINDS[kind].max, Math.max(this.least(kind), n));
    if (next === before) return;
    this.settings[kind] = next;
    if (!this.changed()) {
      this.settings[kind] = before;
      return;
    }
    this.tick();
    this.refresh();
  }

  private bindStepper(kind: Kind): void {
    for (const [name, step] of [["minus", -1], ["plus", 1]] as const) {
      const button = $<HTMLButtonElement>(`${kind}-${name}`);
      let timer = 0;
      let held = false;
      const stop = (): void => window.clearTimeout(timer);
      button.addEventListener("pointerdown", () => {
        held = false;
        let wait = 420;
        const repeat = (): void => {
          held = true;
          this.set(kind, this.settings[kind] + step);
          wait = Math.max(45, wait * 0.8);
          timer = window.setTimeout(repeat, wait);
        };
        stop();
        timer = window.setTimeout(repeat, wait);
      });
      for (const type of ["pointerup", "pointerleave", "pointercancel"]) button.addEventListener(type, stop);
      button.addEventListener("click", () => {
        if (!held) this.set(kind, this.settings[kind] + step);
        held = false;
      });
    }
  }

  private draw(note?: string): void {
    const { max } = KINDS[this.editing];
    $("entry").textContent = this.entry || "0";
    $("entry-note").textContent = note ?? t.span(this.least(this.editing), max, this.editing === "coins");
    for (const b of $("presets").children) b.setAttribute("aria-pressed", String(b.textContent === (this.entry || "0")));
  }

  private commit(): void {
    const n = Number(this.entry || "0");
    const least = this.least(this.editing);
    if (n < least) {
      this.draw(t.atLeast(least, this.editing === "coins"));
      return;
    }
    closeSheet();
    this.set(this.editing, n);
  }

  private type(key: string): void {
    this.tick();
    const { max } = KINDS[this.editing];
    if (key === "del") this.entry = this.fresh ? "" : this.entry.slice(0, -1);
    else {
      const next = Number((this.fresh ? "" : this.entry) + key);
      if (next > max) {
        this.entry = String(max);
        this.fresh = true;
        this.draw(t.atMost(max, this.editing === "coins"));
        return;
      }
      this.entry = next ? String(next) : "";
    }
    this.fresh = false;
    this.draw();
  }

  private open(kind: Kind): void {
    this.editing = kind;
    $("t-count").textContent = kind === "coins" ? t.coinAmount : t.diceAmount;
    $("presets").replaceChildren(
      ...KINDS[kind].presets.map((n) => {
        const b = document.createElement("button");
        b.textContent = String(n);
        b.disabled = n < this.least(kind);
        b.addEventListener("click", () => {
          this.entry = String(n);
          this.commit();
        });
        return b;
      }),
    );
    this.entry = String(this.settings[kind]);
    this.fresh = true;
    this.draw();
    openSheet("sheet-count");
  }

  private bindKeypad(): void {
    for (const key of ["1", "2", "3", "4", "5", "6", "7", "8", "9", "del", "0", "ok"]) {
      const b = document.createElement("button");
      if (key === "del") {
        b.dataset.tLabel = "del";
        b.ariaLabel = t.del;
        b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6h11v12H9l-6-6zM12.5 9.5l5 5M17.5 9.5l-5 5" stroke-linejoin="round"/></svg>';
      } else if (key === "ok") {
        b.dataset.t = "ok";
        b.textContent = t.ok;
        b.className = "ok";
      } else b.textContent = key;
      b.addEventListener("click", () => (key === "ok" ? this.commit() : this.type(key)));
      $("keys").append(b);
    }
    for (const kind of BOTH) $(kind).addEventListener("click", () => this.open(kind));
    document.addEventListener("keydown", (e) => {
      if (!$("sheet-count").classList.contains("on")) return;
      if (/^\d$/.test(e.key)) this.type(e.key);
      else if (e.key === "Backspace") this.type("del");
      else if (e.key === "Enter") {
        e.preventDefault();
        this.commit();
      }
    });
  }
}

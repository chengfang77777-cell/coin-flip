import { systemLang, type Lang } from "./i18n.ts";
import type { Design, Finish } from "./scene/coin.ts";
import type { Lining } from "./scene/tray.ts";

const KEY = "coinflip.stats.v1";
const SETTINGS_KEY = "coinflip.settings.v1";
const HISTORY = 200;
const CURVE = 240;

export interface TossRecord {
  at: number;
  count: number;
  heads: number;
  /** 骰子点数，没有骰子时不存 */
  dice?: number[];
}

interface StatsData {
  coins: number;
  heads: number;
  tosses: number;
  /** 各点数累计次数，下标 0 对应 1 点 */
  pips: number[];
  run: { face: 0 | 1; length: number };
  longest: { face: 0 | 1; length: number };
  history: TossRecord[];
  /** 累计比例曲线：[投掷枚数, 正面数] */
  curve: [number, number][];
}

const empty = (): StatsData => ({
  coins: 0,
  heads: 0,
  tosses: 0,
  pips: [0, 0, 0, 0, 0, 0],
  run: { face: 1, length: 0 },
  longest: { face: 1, length: 0 },
  history: [],
  curve: [],
});

function read<T extends object>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? { ...fallback, ...(JSON.parse(raw) as Partial<T>) } : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // 存储不可用时只影响历史保存，不影响投掷
  }
}

export class Stats {
  data: StatsData = read(KEY, empty());

  record(faces: Uint8Array, dice: Uint8Array): void {
    const d = this.data;
    let heads = 0;
    for (const f of faces) {
      const face = f as 0 | 1;
      heads += face;
      if (d.run.length > 0 && d.run.face === face) d.run.length++;
      else d.run = { face, length: 1 };
      if (d.run.length > d.longest.length) d.longest = { ...d.run };
    }
    d.coins += faces.length;
    d.heads += heads;
    d.tosses++;
    for (const v of dice) d.pips[v - 1]++;
    d.history.unshift({ at: Date.now(), count: faces.length, heads, ...(dice.length ? { dice: [...dice] } : {}) });
    d.history.length = Math.min(d.history.length, HISTORY);
    if (faces.length) d.curve.push([d.coins, d.heads]);
    if (d.curve.length > CURVE) d.curve = d.curve.filter((_, i) => i % 2 === 1 || i === d.curve.length - 1);
    write(KEY, d);
  }

  reset(): void {
    this.data = empty();
    write(KEY, this.data);
  }
}

export interface Settings {
  coins: number;
  dice: number;
  design: Design;
  finish: Finish;
  lining: Lining;
  language: Lang;
  sound: boolean;
  haptics: boolean;
  slow: boolean;
  quality: "auto" | "high" | "low";
  hinted: boolean;
}

export const loadSettings = (): Settings =>
  read<Settings>(SETTINGS_KEY, { coins: 1, dice: 0, design: "deepseek", finish: "color", lining: "ink", language: systemLang(), sound: true, haptics: true, slow: false, quality: "auto", hinted: false });
export const saveSettings = (s: Settings): void => write(SETTINGS_KEY, s);

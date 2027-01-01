/** 随机源检验：总体比例、相邻相关、100 枚一组的正面数分布。 */
import { CUBE_ROTATIONS, dieValue, drawSkins } from "../src/core/fair.ts";
import { fairBits } from "../src/core/rng.ts";
const N = 50_000_000, PART = 100_000;
let ones = 0, same = 0, prev = 0, n = 0;
const groups = new Float64Array(101);
while (n < N) {
  const b = fairBits(PART);
  for (let i = 0; i < PART; i += 100) {
    let s = 0;
    for (let k = i; k < i + 100; k++) { s += b[k]; if (b[k] === prev) same++; prev = b[k]; }
    ones += s; groups[s]++;
  }
  n += PART;
}
const z = (k: number): number => (k - N / 2) / Math.sqrt(N / 4);
let logC = 0, chi = 0, df = -1; const G = N / 100;
for (let k = 0; k <= 100; k++) {
  const e = G * Math.exp(logC - 100 * Math.LN2);
  if (e >= 10) { chi += (groups[k] - e) ** 2 / e; df++; }
  logC += Math.log((100 - k) / (k + 1));
}
console.log(JSON.stringify({ 样本: N, 正面率: (ones / N).toFixed(6), z: z(ones).toFixed(2), 相邻相同z: z(same).toFixed(2), 分布卡方: chi.toFixed(1), 自由度: df, 卡方z: ((chi - df) / Math.sqrt(2 * df)).toFixed(2) }));

// 骰子：24 种朝向两两不同，每个点数恰好对应 4 种；任意一侧朝上都均匀
const key = (q: readonly number[]): string => { const s = Math.sign(q.find((v) => Math.abs(v) > 1e-9)!); return q.map((v) => (v * s + 0).toFixed(3).replace("-0.000", "0.000")).join(); };
const sides = [[0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1], [1, 0, 0], [-1, 0, 0]] as [number, number, number][];
const perSide = sides.map((up) => { const c = [0, 0, 0, 0, 0, 0]; for (const q of CUBE_ROTATIONS) c[dieValue(up, q) - 1]++; return c.join(""); });
const M = 6_000_000, pips = [0, 0, 0, 0, 0, 0];
for (let i = 0; i < M; i += 30_000) for (const q of drawSkins(0, 30_000)) pips[dieValue([0, 0, 1], q) - 1]++;
console.log(JSON.stringify({ 不同朝向: new Set(CUBE_ROTATIONS.map(key)).size, 每侧朝上时各点数的朝向数: [...new Set(perSide)], 骰子样本: M, 占比: pips.map((c) => (c / M).toFixed(5)), "卡方(<15.1)": pips.reduce((s, c) => s + (c - M / 6) ** 2 / (M / 6), 0).toFixed(1) }));

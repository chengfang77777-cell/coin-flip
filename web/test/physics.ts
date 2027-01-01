/** 真实刚体模拟 + 公平抽取的整体检验。用法：physics.ts <硬币数> <骰子数> <秒数> */
import { COIN_HEADS, dieSkin, drawSkins, readResults } from "../src/core/fair.ts";
import { makePlan } from "../src/core/plan.ts";
import { initPhysics, TossSim } from "../src/core/sim.ts";
import { COIN, DIE, FRAME_DT, playSpeed, STRIDE, TRAY_CORNER } from "../src/core/spec.ts";

const [coins, dice] = [Number(process.argv[2] ?? 1), Number(process.argv[3] ?? 0)];
const budget = Number(process.argv[4] ?? 12) * 1000;
const count = coins + dice;
await initPhysics();
const plain = [...Array(coins).fill(COIN_HEADS), ...Array(dice).fill(dieSkin(1))];
let tosses = 0, rawHeads = 0, heads = 0, bad = 0, out = 0, nudged = 0, ms = 0, frames = 0, sunk = 0, corner = 0, jitter = 0, tail = 0, jumps = 0, longest = 0, over = 0, leftover = 0;
const spans: number[] = [], shownTime: number[] = [];
const rawPips = new Array<number>(7).fill(0), pips = new Array<number>(7).fill(0), time: number[] = [];
const began = performance.now();
while (performance.now() - began < budget) {
  const plan = makePlan(coins, dice);
  const sim = new TossSim(plan, Math.random());
  const f = new Float32Array(count * STRIDE);
  const track: Float32Array[] = [];
  // 每个物体从落到皮面附近起，连续没躺平的时间（按用户看到的播放时间）
  const lean = new Float64Array(count);
  let shown = 0, t = 0;
  for (;;) {
    const t1 = performance.now();
    const more = sim.advance(f, 0);
    ms += performance.now() - t1;
    t += FRAME_DT;
    const step = FRAME_DT / playSpeed(t, count);
    shown += step;
    frames++;
    track.push(f.slice());
    if (!more) break;
    for (let i = 0; i < count; i++) {
      const [x, y, z, qx, qy, qz, qw] = f.subarray(i * STRIDE);
      const u = [2 * (qx * qy + qw * qz), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qw * qx)].map(Math.abs);
      const low = i < coins ? COIN.radius * Math.sqrt(Math.max(0, 1 - u[1] ** 2)) + (COIN.thickness / 2) * u[1] : (u[0] + u[1] + u[2]) * (DIE.half - DIE.round) + DIE.round;
      if (y < low - 1e-3) sunk++;
      const level = i < coins ? u[1] > 0.85 : Math.max(...u) > 0.93;
      if (level) { if (lean[i] > 0.5) spans.push(lean[i]); lean[i] = 0; }
      else if (lean[i] > 0 || y < 1.7) lean[i] += step;
      longest = Math.max(longest, lean[i]);
      if (lean[i] > 3 && lean[i] - step <= 3) over++;
      const cx = Math.abs(x) - (plan.tray.hx - TRAY_CORNER), cz = Math.abs(z) - (plan.tray.hz - TRAY_CORNER);
      if (y < 1.2 && cx > 0 && cz > 0 && Math.hypot(cx, cz) + (i < coins ? COIN.radius * u[1] : DIE.half) > TRAY_CORNER + 0.15) corner++;
    }
  }
  const end = track.slice(-60);
  for (let k = 2; k < end.length; k++) for (let i = 0; i < count; i++) {
    const o = i * STRIDE + 3;
    const turn = (a: Float32Array, b: Float32Array): number => 2 * Math.acos(Math.min(1, Math.abs(a[o] * b[o] + a[o + 1] * b[o + 1] + a[o + 2] * b[o + 2] + a[o + 3] * b[o + 3])));
    const [d1, d2] = [turn(end[k - 2], end[k - 1]), turn(end[k - 1], end[k])];
    tail++;
    if (Math.abs(d2 - d1) > 0.02) jitter++;
    if (d1 < 0.002 && d2 > 0.03) jumps++;
  }
  for (let i = 0; i < count; i++) {
    const [x, y, z] = f.subarray(i * STRIDE);
    if (lean[i] > 0) leftover++;
    if (!Number.isFinite(x + y + z)) bad++;
    else if (Math.abs(x) > plan.tray.hx || Math.abs(z) > plan.tray.hz || y < 0 || y > 7) out++;
  }
  const up = sim.up();
  readResults(up, plain, coins).forEach((v, i) => (i < coins ? (rawHeads += v) : rawPips[v]++));
  readResults(up, drawSkins(coins, dice), coins).forEach((v, i) => (i < coins ? (heads += v) : pips[v]++));
  nudged += sim.nudged;
  time.push(sim.elapsed);
  shownTime.push(shown);
  tosses++;
  sim.free();
}
time.sort((a, b) => a - b);
shownTime.sort((a, b) => a - b);
spans.sort((a, b) => a - b);
const nc = coins * tosses, nd = dice * tosses;
const z = (k: number): string => ((k - nc / 2) / Math.sqrt(nc / 4)).toFixed(2);
const chi = (p: number[]): string => p.slice(1).reduce((s, k) => s + (k - nd / 6) ** 2 / (nd / 6), 0).toFixed(1);
console.log(JSON.stringify({
  硬币: coins, 骰子: dice, 次数: tosses,
  ...(coins ? { 物理偏向z: z(rawHeads), 正面率: (heads / nc).toFixed(4), 正面z: z(heads) } : {}),
  ...(dice ? { 点数: pips.slice(1).join("/"), "卡方(5自由度,<15.1)": chi(pips), 物理卡方: chi(rawPips) } : {}),
  竖着最久秒: longest.toFixed(2), 竖着超过3秒: over, 结束时没躺平: leftover, 播放中位秒: shownTime[shownTime.length >> 1].toFixed(2), 播放p99秒: shownTime[Math.floor(shownTime.length * 0.99)].toFixed(2),
  中位秒: time[time.length >> 1].toFixed(2), p99秒: time[Math.floor(time.length * 0.99)].toFixed(2), 每帧ms: (ms / frames).toFixed(3),
  穿皮面帧: sunk, 角落穿模帧: corner, 每次再推: (nudged / tosses).toFixed(3), 收尾抖动: ((jitter / tail) * 100).toFixed(1) + "%", 停住又跳起: jumps, NaN: bad, 越界: out,
}));

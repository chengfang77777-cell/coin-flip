import { range, uniform } from "./rng.ts";
import { KICK_STRIDE, STRIDE, trayFor, type TossPlan } from "./spec.ts";

const TAU = Math.PI * 2;

/** 生成一次投掷的全部初始条件。这里完全不知道也不关心上一次的结果。 */
export function makePlan(coins: number, dice = 0): TossPlan {
  const count = coins + dice;
  const tray = trayFor(coins, dice);
  const pose = new Float32Array(count * STRIDE);
  const kick = new Float32Array(count * KICK_STRIDE);

  const pitch = 2.75;
  const maxCols = Math.floor((tray.hx * 1.7) / pitch);
  const cols = Math.max(1, Math.min(maxCols, Math.ceil(Math.sqrt(count * 0.72))));
  const rows = Math.max(1, Math.min(Math.floor((tray.hz * 1.6) / pitch), Math.ceil(count / cols)));
  const layer = cols * rows;

  // 打乱手里的位置，让硬币和骰子混在一起
  const slots = Array.from({ length: count }, (_, i) => i);
  for (let i = count - 1; i > 0; i--) {
    const j = Math.floor(uniform() * (i + 1));
    [slots[i], slots[j]] = [slots[j], slots[i]];
  }

  for (let i = 0; i < count; i++) {
    const die = i >= coins;
    const level = Math.floor(slots[i] / layer);
    const inLayer = Math.min(layer, count - level * layer);
    const slot = slots[i] % layer;
    const row = Math.floor(slot / cols);
    const rowCount = Math.min(cols, inLayer - row * cols);
    const rowTotal = Math.ceil(inLayer / cols);
    const x = ((slot % cols) - (rowCount - 1) / 2) * pitch + range(-0.05, 0.05);
    const z = (row - (rowTotal - 1) / 2) * pitch + range(-0.05, 0.05);
    const yaw = count === 1 ? range(-0.25, 0.25) : range(0, TAU);
    const o = i * STRIDE;
    pose[o] = x;
    pose[o + 1] = 3.6 + level * 2.9 + range(0, 0.12);
    pose[o + 2] = z;
    pose[o + 4] = Math.sin(yaw / 2);
    pose[o + 6] = Math.cos(yaw / 2);

    const k = i * KICK_STRIDE;
    const spread = count === 1 ? 5 : 7;
    kick[k] = range(-spread, spread) - x * 0.3;
    kick[k + 1] = range(-spread, spread) - z * 0.3;
    kick[k + 2] = range(0.86, 1.14) + level * 0.05;
    kick[k + 3] = (die ? range(3.5, 7.5) : range(7.2, 11.5)) * TAU * (uniform() < 0.5 ? -1 : 1);
    kick[k + 4] = range(-1.6, 1.6) * TAU;
    kick[k + 5] = die ? range(0, TAU) : range(-0.6, 0.6);
  }
  return { coins, dice, tray, pose, kick };
}

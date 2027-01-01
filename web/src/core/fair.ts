/**
 * 公平性核心。物理线程只算“哪一侧朝上”，不知道那一侧是什么图案或点数。
 *
 * 松手之后才为每个物体抽一个公平的贴面旋转：硬币是“翻或不翻”（2 选 1），
 * 骰子是立方体的 24 种朝向之一（等概率）。它与力度、起手面、物理过程都无关。
 * 对任意一个物理结果，硬币有 1/2 的旋转让正面朝上，骰子有 4/24 的旋转让某个点数朝上，
 * 所以最终概率严格是 1/2 和 1/6，即使物理本身有偏向也不受影响。
 */
import { fairBits, fairIndex } from "./rng.ts";

export type Quat = readonly [number, number, number, number];

const S = Math.SQRT1_2;
/** 立方体旋转群的 24 个元素（单位四元数，正负视为同一个） */
export const CUBE_ROTATIONS: readonly Quat[] = (() => {
  const out: Quat[] = [[0, 0, 0, 1], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]];
  for (const a of [-0.5, 0.5]) for (const b of [-0.5, 0.5]) for (const c of [-0.5, 0.5]) out.push([a, b, c, 0.5]);
  for (const s of [-S, S]) out.push([s, 0, 0, S], [0, s, 0, S], [0, 0, s, S]);
  for (const s of [-S, S]) out.push([S, s, 0, 0], [S, 0, s, 0], [0, S, s, 0]);
  return out;
})();

export const COIN_HEADS: Quat = [0, 0, 0, 1];
export const COIN_TAILS: Quat = [1, 0, 0, 0];

/** 把向量转到贴面坐标系：v' = q⁻¹ v q */
function unrotate(q: Quat, v: readonly [number, number, number]): [number, number, number] {
  const [x, y, z, w] = [-q[0], -q[1], -q[2], q[3]];
  const tx = 2 * (y * v[2] - z * v[1]);
  const ty = 2 * (z * v[0] - x * v[2]);
  const tz = 2 * (x * v[1] - y * v[0]);
  return [v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx];
}

/** 骰子贴面：+Y=1，−Y=6，+Z=2，−Z=5，+X=3，−X=4，对面之和为 7 */
export function dieValue(up: readonly [number, number, number], skin: Quat): number {
  const [x, y, z] = unrotate(skin, up);
  const [ax, ay, az] = [Math.abs(x), Math.abs(y), Math.abs(z)];
  if (ay >= ax && ay >= az) return y > 0 ? 1 : 6;
  if (az >= ax) return z > 0 ? 2 : 5;
  return x > 0 ? 3 : 4;
}

/** 硬币：贴面 +Y 为正面。返回 1 正面、0 反面 */
export function coinFace(up: readonly [number, number, number], skin: Quat): number {
  return unrotate(skin, up)[1] > 0 ? 1 : 0;
}

/** 物体平放在手里（+Y 朝上）时，显示指定结果所需的贴面旋转 */
export const coinSkin = (face: number): Quat => (face ? COIN_HEADS : COIN_TAILS);
const HELD = [1, 2, 3, 4, 5, 6].map((v) => CUBE_ROTATIONS.find((q) => dieValue([0, 1, 0], q) === v)!);
export const dieSkin = (value: number): Quat => HELD[value - 1];

/** 松手后调用：为每个物体抽取公平的贴面旋转 */
export function drawSkins(coins: number, dice: number): Quat[] {
  const out: Quat[] = [];
  for (const bit of fairBits(coins)) out.push(coinSkin(bit));
  for (let i = 0; i < dice; i++) out.push(CUBE_ROTATIONS[fairIndex(24)]);
  return out;
}

/** up 为物理给出的“本体坐标系里朝上的方向”，每个物体 3 个数 */
export function readResults(up: Float32Array, skins: readonly Quat[], coins: number): Uint8Array {
  return Uint8Array.from(skins, (skin, i) => {
    const v = [up[i * 3], up[i * 3 + 1], up[i * 3 + 2]] as const;
    return i < coins ? coinFace(v, skin) : dieValue(v, skin);
  });
}

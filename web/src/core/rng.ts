/**
 * 随机源。全部来自系统的加密级随机数（安卓上由内核 getrandom 提供），不使用 Math.random。
 */
const POOL = 4096;
const pool = new Uint8Array(POOL);
let cursor = POOL;

function nextByte(): number {
  if (cursor >= POOL) {
    crypto.getRandomValues(pool);
    cursor = 0;
  }
  const value = pool[cursor];
  pool[cursor++] = 0;
  return value;
}

/** n 个独立的公平比特，每个字节只取最低位。256 是 2 的整数倍，所以没有取模偏差。 */
export function fairBits(n: number): Uint8Array {
  const out = new Uint8Array(n);
  for (let i = 0; i < n; i++) out[i] = nextByte() & 1;
  return out;
}

/** [0, 1) 上的均匀实数，32 位精度。只用来抖动抛掷的初始条件，不决定正反面。 */
export function uniform(): number {
  return (nextByte() * 0x1000000 + nextByte() * 0x10000 + nextByte() * 0x100 + nextByte()) / 0x100000000;
}

export function range(min: number, max: number): number {
  return min + (max - min) * uniform();
}

/** 0 ~ n-1 的等概率整数（n ≤ 256）。超出整倍数的字节丢弃重抽，没有取模偏差。 */
export function fairIndex(n: number): number {
  const limit = 256 - (256 % n);
  for (;;) {
    const b = nextByte();
    if (b < limit) return b % n;
  }
}

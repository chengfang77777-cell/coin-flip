/** 长度单位 cm，质量单位 g，时间单位 s。硬币直径 25 mm、钢芯镀镍。 */
export const COIN = {
  radius: 2.5 / 2,
  thickness: 0.185,
  mass: 6.1,
} as const;

/** 16 mm 标准骰子，圆角，亚克力 */
export const DIE = {
  half: 0.8,
  round: 0.17,
  mass: 4.8,
} as const;

export const GRAVITY = 980.665;
export const MAX_COINS = 100;
export const MAX_DICE = 30;

/** 轨迹记录间隔。物理在两帧之间再细分若干子步 */
export const FRAME_DT = 1 / 120;

/** 每个物体一帧的数据：位置 3 + 四元数 4 */
export const STRIDE = 7;

export interface Tray {
  /** 内底半宽、半深，以及边框高度 */
  hx: number;
  hz: number;
  rim: number;
}

/** 内底圆角半径 */
export const TRAY_CORNER = 1.3;

/** 托盘按物体数量分档，长宽比贴合手机竖屏 */
export function trayFor(coins: number, dice: number): Tray {
  const load = coins + dice * 0.7;
  if (load <= 3) return { hx: 9.2, hz: 13.2, rim: 1.6 };
  if (load <= 10) return { hx: 10.8, hz: 15.6, rim: 1.7 };
  if (load <= 28) return { hx: 13.4, hz: 19.4, rim: 1.9 };
  if (load <= 60) return { hx: 16.4, hz: 23.6, rim: 2.1 };
  return { hx: 19.4, hz: 28, rim: 2.3 };
}

/** 一次投掷的物理初始条件，不含任何正反面或点数信息。前 coins 个是硬币，其余是骰子。 */
export interface TossPlan {
  coins: number;
  dice: number;
  tray: Tray;
  /** 手中初始姿态 */
  pose: Float32Array;
  /** 每个物体：横向速度 x、z，高度系数，翻转转速 rad/s，自旋 rad/s，翻转轴方位角 */
  kick: Float32Array;
}

export const KICK_STRIDE = 6;

/** 撞击声类型 */
export const Hit = { CoinTray: 0, CoinCoin: 1, DieTray: 2, DieOther: 3 } as const;

/** 事件：时间、类型、强度(冲量 g·cm/s)、x 位置 */
export const EVENT_STRIDE = 4;

/** 常速播放倍率；数量多时，大部分物体停下后逐渐加快，缩短等最后几枚的时间 */
export function playSpeed(time: number, count: number): number {
  const tail = count > 12 ? Math.min(1, Math.max(0, (time - 2) / 2)) : 0;
  return 0.75 + 0.55 * tail;
}

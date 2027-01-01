/** 安卓壳注入的接口；在普通浏览器里退回 navigator.vibrate。 */
interface CoinHost {
  impact(strength: number): void;
  tick(): void;
  ready(): void;
  /** 状态栏背后是深色画面时用浅色图标 */
  lightIcons(on: boolean): void;
}

declare global {
  interface Window {
    CoinHost?: CoinHost;
    /** 安卓返回键：返回 true 表示页面已处理 */
    coinBack?: () => boolean;
    coinPause?: () => void;
  }
}

export class Haptics {
  enabled = true;
  private last = 0;

  impact(strength: number): void {
    const now = performance.now();
    if (!this.enabled || now - this.last < 45) return;
    this.last = now;
    const s = Math.min(1, Math.max(0.05, strength));
    if (window.CoinHost) window.CoinHost.impact(s);
    else navigator.vibrate?.(Math.round(6 + s * 16));
  }

  tick(): void {
    if (!this.enabled) return;
    if (window.CoinHost) window.CoinHost.tick();
    else navigator.vibrate?.(4);
  }
}

import { Hit } from "./core/spec.ts";

/** 硬币声音：按薄圆盘的固有振动模态实时合成，不含采样文件。 */

interface Mode {
  f: number;
  gain: number;
  decay: number;
}

/** 25 mm 钢芯硬币的主要振动模态（Hz），成对的微小频差形成真实硬币的“颤音” */
const RING: Mode[] = [
  { f: 5870, gain: 1, decay: 0.34 },
  { f: 5912, gain: 0.7, decay: 0.31 },
  { f: 9980, gain: 0.5, decay: 0.2 },
  { f: 13340, gain: 0.42, decay: 0.15 },
  { f: 13460, gain: 0.25, decay: 0.13 },
  { f: 17200, gain: 0.16, decay: 0.08 },
];
const WOOD: Mode[] = [
  { f: 176, gain: 1, decay: 0.05 },
  { f: 412, gain: 0.7, decay: 0.032 },
  { f: 905, gain: 0.45, decay: 0.02 },
  { f: 1830, gain: 0.28, decay: 0.012 },
];
/** 亚克力骰子：短促的“嗒”，几乎没有余音 */
const RESIN: Mode[] = [
  { f: 1240, gain: 1, decay: 0.014 },
  { f: 2310, gain: 0.8, decay: 0.01 },
  { f: 3880, gain: 0.5, decay: 0.007 },
  { f: 260, gain: 0.5, decay: 0.03 },
];
const MAX_VOICES = 20;

const RATE = 48000;

function render(seconds: number, parts: { modes: Mode[]; level: number; damp: number }[], noise: number, detune: number): AudioBuffer {
  const sr = RATE;
  const buffer = new AudioBuffer({ length: Math.ceil(seconds * sr), sampleRate: sr });
  const out = buffer.getChannelData(0);
  for (const part of parts) {
    for (const m of part.modes) {
      const f = m.f * detune;
      if (f > sr * 0.45) continue;
      const w = (2 * Math.PI * f) / sr;
      const k = Math.exp(-1 / (m.decay * part.damp * sr));
      let env = m.gain * part.level;
      for (let i = 0; i < out.length && env > 1e-5; i++) {
        out[i] += Math.sin(w * i) * env;
        env *= k;
      }
    }
  }
  let env = noise;
  const k = Math.exp(-1 / (0.0016 * sr));
  for (let i = 0; i < out.length && env > 1e-4; i++) {
    out[i] += (Math.random() * 2 - 1) * env;
    env *= k;
  }
  let peak = 0;
  for (const v of out) peak = Math.max(peak, Math.abs(v));
  const fade = Math.floor(sr * 0.004);
  for (let i = 0; i < out.length; i++) out[i] = (out[i] / peak) * Math.min(1, (out.length - i) / fade);
  return buffer;
}

export class CoinAudio {
  enabled = true;
  private ctx: AudioContext | undefined;
  private master!: GainNode;
  private tray: AudioBuffer[] = [];
  private clink: AudioBuffer[] = [];
  private clack: AudioBuffer[] = [];
  private flick: AudioBuffer | undefined;
  private voices = 0;

  /** 启动后分段合成音效，每段之间让出主线程，首次投掷就不会卡 */
  async prepare(): Promise<void> {
    this.connect();
    const yieldFrame = (): Promise<void> => new Promise((done) => window.setTimeout(done, 30));
    for (const d of [0.965, 0.99, 1.012, 1.04]) {
      this.tray.push(render(0.4, [{ modes: WOOD, level: 1, damp: 1 }, { modes: RING, level: 0.24, damp: 0.42 }], 0.35, d));
      await yieldFrame();
      this.clink.push(render(0.9, [{ modes: RING, level: 1, damp: 0.8 }], 0.3, d));
      await yieldFrame();
    }
    for (const d of [0.94, 1, 1.07]) this.clack.push(render(0.18, [{ modes: RESIN, level: 1, damp: 1 }], 0.5, d));
    this.flick = render(1.6, [{ modes: RING, level: 1, damp: 1.7 }], 0.1, 1);
  }

  /** 必须在用户手势里调用 */
  unlock(): void {
    this.connect();
    if (this.ctx?.state === "suspended") void this.ctx.resume();
  }

  private connect(): void {
    if (!this.ctx) {
      const ctx = new AudioContext({ latencyHint: "interactive" });
      this.ctx = ctx;
      const limiter = ctx.createDynamicsCompressor();
      limiter.threshold.value = -14;
      limiter.ratio.value = 8;
      limiter.attack.value = 0.002;
      limiter.release.value = 0.09;
      this.master = ctx.createGain();
      this.master.gain.value = 0.55;
      this.master.connect(limiter).connect(ctx.destination);
    }
  }

  private play(buffer: AudioBuffer | undefined, volume: number, rate: number, pan: number): void {
    const ctx = this.ctx;
    if (!ctx || !buffer || !this.enabled || ctx.state !== "running" || this.voices >= MAX_VOICES) return;
    const src = ctx.createBufferSource();
    src.buffer = buffer;
    src.playbackRate.value = rate;
    const gain = ctx.createGain();
    gain.gain.value = volume;
    const panner = ctx.createStereoPanner();
    panner.pan.value = Math.max(-0.8, Math.min(0.8, pan));
    src.connect(gain).connect(panner).connect(this.master);
    this.voices++;
    src.onended = (): void => {
      this.voices--;
      panner.disconnect();
    };
    src.start();
  }

  toss(power: number, coins: number, dice: number): void {
    if (coins) this.play(this.flick, 0.16 + 0.14 * power, 1, 0);
    if (coins > 1) this.play(this.clink[1], 0.25, 0.98, 0.1);
    if (dice) this.play(this.clack[0], 0.4, 0.9, -0.1);
  }

  hit(kind: number, strength: number, x: number): void {
    const die = kind === Hit.DieTray || kind === Hit.DieOther;
    const bank = die ? this.clack : kind === Hit.CoinCoin ? this.clink : this.tray;
    const buffer = bank[Math.floor(Math.random() * bank.length)];
    const level = die ? 0.8 : kind === Hit.CoinCoin ? 0.5 : 0.95;
    this.play(buffer, level * strength, 0.97 + Math.random() * 0.06, x / 16);
  }

  suspend(): void {
    void this.ctx?.suspend();
  }
}

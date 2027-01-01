import { CoinAudio } from "./audio.ts";
import { coinSkin, dieSkin, drawSkins, readResults, type Quat } from "./core/fair.ts";
import { makePlan } from "./core/plan.ts";
import { COIN, DIE, playSpeed, STRIDE, trayFor, type TossPlan } from "./core/spec.ts";
import type { TossRequest, WorkerMessage } from "./core/worker.ts";
import { Haptics } from "./haptics.ts";
import { t } from "./i18n.ts";
import { Playback } from "./scene/playback.ts";
import type { Stage } from "./scene/stage.ts";

export type Phase = "idle" | "hold" | "flick" | "fly";

export interface GameEvents {
  phase(phase: Phase): void;
  charge(power: number): void;
  /** coins：1 正面、0 反面；dice：点数 1~6 */
  result(coins: Uint8Array, dice: Uint8Array): void;
  error(message: string): void;
}

const GATHER = 0.3;
const FLICK = 0.12;
const CHARGE_TIME = 1.0;
const ARRANGE = 0.42;
/** 镜头把硬币放大了很多，按实时播放会显得过快；统一放慢到 75%，轨迹不变 */
const SLOW_SPEED = 0.3;
/** 空中跟拍的弹簧频率，跟随滞后约 2 / FOLLOW 秒 */
const FOLLOW = 12;
/** 提前多少秒为要弹远的物体拉开镜头 */
const LOOKAHEAD = 0.35;

const clamp01 = (v: number): number => Math.min(1, Math.max(0, v));
const easeOut = (t: number): number => 1 - (1 - t) ** 3;
const easeInOut = (t: number): number => (t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2);

/** out = pose × 贴面旋转；贴面旋转在 a、b 之间按 t 插值 */
function wear(out: Float32Array, o: number, pose: Float32Array, a: Quat, b: Quat, t: number): void {
  const dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3];
  const angle = Math.acos(Math.min(1, Math.abs(dot)));
  const s = Math.sin(angle);
  const ka = s < 1e-4 ? 1 - t : Math.sin((1 - t) * angle) / s;
  const kb = (s < 1e-4 ? t : Math.sin(t * angle) / s) * (dot < 0 ? -1 : 1);
  const qx = a[0] * ka + b[0] * kb;
  const qy = a[1] * ka + b[1] * kb;
  const qz = a[2] * ka + b[2] * kb;
  const qw = a[3] * ka + b[3] * kb;
  const x = pose[o + 3];
  const y = pose[o + 4];
  const z = pose[o + 5];
  const w = pose[o + 6];
  out[o + 3] = w * qx + x * qw + y * qz - z * qy;
  out[o + 4] = w * qy - x * qz + y * qw + z * qx;
  out[o + 5] = w * qz + x * qy - y * qx + z * qw;
  out[o + 6] = w * qw - x * qx - y * qy - z * qz;
}

function slerp(out: Float32Array, o: number, a: Float32Array, b: Float32Array, t: number): void {
  let dot = 0;
  for (let k = 3; k < 7; k++) dot += a[o + k] * b[o + k];
  const sign = dot < 0 ? -1 : 1;
  const angle = Math.acos(Math.min(1, Math.abs(dot)));
  const s = Math.sin(angle);
  const ka = s < 1e-4 ? 1 - t : Math.sin((1 - t) * angle) / s;
  const kb = (s < 1e-4 ? t : Math.sin(t * angle) / s) * sign;
  let len = 0;
  for (let k = 3; k < 7; k++) {
    out[o + k] = a[o + k] * ka + b[o + k] * kb;
    len += out[o + k] ** 2;
  }
  len = Math.sqrt(len);
  for (let k = 3; k < 7; k++) out[o + k] /= len;
}

export class Game {
  readonly audio = new CoinAudio();
  readonly haptics = new Haptics();
  slow = false;
  phase: Phase = "idle";
  coins = 0;
  dice = 0;
  private readonly stage: Stage;
  private readonly events: GameEvents;
  private readonly worker: Worker;
  private pose = new Float32Array(0);
  /** 过渡动画的起点与终点 */
  private from = new Float32Array(0);
  private to = new Float32Array(0);
  private body = new Float32Array(0);
  /** 当前结果：硬币为 1 / 0，骰子为点数 */
  private values: number[] = [];
  /** 握在手里时的贴面，以及松手后抽到的公平贴面 */
  private held: Quat[] = [];
  private drawn: Quat[] = [];
  private plan: TossPlan | undefined;
  private playback: Playback | undefined;
  private up: Float32Array | undefined;
  private tossId = 0;
  private clock = 0;
  private power = 0;
  private released = false;
  private forcedPower = -1;
  private tickStep = 0;
  private closing = false;
  private raf = 0;
  private lastFrame = 0;

  constructor(stage: Stage, events: GameEvents) {
    this.stage = stage;
    this.events = events;
    this.worker = new Worker(new URL("./core/worker.ts", import.meta.url), { type: "module" });
    this.worker.onmessage = (e: MessageEvent<WorkerMessage>): void => this.onWorker(e.data);
    this.worker.onerror = (): void => events.error(t.noPhysics);
  }

  private get count(): number {
    return this.coins + this.dice;
  }

  /** 改变数量并整齐排开。仅在空闲时可用。 */
  setItems(coins: number, dice: number, instant = false): void {
    if (this.phase !== "idle" || (coins === this.coins && dice === this.dice)) return;
    const n = coins + dice;
    const oldCoins = this.coins;
    const oldDice = this.dice;
    const oldPose = this.pose;
    const oldValues = this.values;
    this.to = layout(coins, dice);
    this.from = new Float32Array(n * STRIDE);
    this.values = [];
    for (let i = 0; i < n; i++) {
      const die = i >= coins;
      const k = die ? i - coins : i;
      const existed = die ? k < oldDice : k < oldCoins;
      const source = die ? oldCoins + k : k;
      const value = existed ? oldValues[source] : die ? (k % 6) + 1 : 1;
      this.values.push(value);
      const o = i * STRIDE;
      // 硬币正反面同向，反面朝上时先转半圈，图案才端正
      if (!die && !value) {
        this.to[o + 4] = 1;
        this.to[o + 6] = 0;
      }
      const skin = die ? dieSkin(value) : coinSkin(value);
      wear(this.to, o, this.to.slice(), skin, skin, 0);
      for (let c = 0; c < STRIDE; c++) this.from[o + c] = existed ? oldPose[source * STRIDE + c] : this.to[o + c];
      if (!existed) this.from[o + 1] += 2.2;
    }
    this.pose = this.from.slice();
    this.body = new Float32Array(n * STRIDE);
    this.coins = coins;
    this.dice = dice;
    this.stage.setItems(coins, dice);
    this.clock = instant ? ARRANGE : 0;
    this.stage.aimRest(this.to, n, 7);
    if (instant) this.stage.snapCamera();
    this.wake();
  }

  press(): void {
    if (this.phase !== "idle" || this.count === 0) return;
    this.audio.unlock();
    const plan = makePlan(this.coins, this.dice);
    this.plan = plan;
    this.from = this.pose.slice();
    this.to = plan.pose.slice();
    this.held = this.values.map((v, i) => (i < this.coins ? coinSkin(v) : dieSkin(v)));
    for (let i = 0; i < this.count; i++) wear(this.to, i * STRIDE, plan.pose, this.held[i], this.held[i], 0);
    this.power = 0;
    this.tickStep = 0;
    this.released = false;
    this.forcedPower = -1;
    this.stage.aimTray(9);
    this.haptics.tick();
    this.enter("hold");
  }

  release(power = -1): void {
    if (this.phase !== "hold" || this.released) return;
    this.released = true;
    this.forcedPower = power;
  }

  /** 力度已经定下来之后，才抽取公平贴面。 */
  private launch(): void {
    const plan = this.plan!;
    if (this.forcedPower >= 0) this.power = this.forcedPower;
    this.drawn = drawSkins(this.coins, this.dice);
    this.up = undefined;
    this.closing = false;
    this.playback = new Playback(plan.pose, this.count);
    this.from = this.pose.slice();
    const request: TossRequest = { id: ++this.tossId, plan, power: this.power };
    this.worker.postMessage(request);
    this.enter("flick");
  }

  private onWorker(m: WorkerMessage): void {
    if (m.type === "ready") return;
    if (m.type === "error") {
      this.events.error(t.physicsError);
      return;
    }
    if (m.id !== this.tossId || !this.playback) return;
    if (m.type === "chunk") this.playback.append(m.frames, m.length, m.events);
    else {
      this.up = m.up;
      this.playback.complete = true;
    }
  }

  private enter(phase: Phase): void {
    this.phase = phase;
    this.clock = 0;
    this.events.phase(phase);
    this.wake();
  }

  wake(): void {
    if (this.raf) return;
    this.lastFrame = 0;
    this.raf = requestAnimationFrame(this.loop);
  }

  private readonly loop = (now: number): void => {
    const elapsed = this.lastFrame ? now - this.lastFrame : 1000 / 60;
    if (this.lastFrame) this.stage.feed(elapsed);
    this.lastFrame = now;
    const busy = this.frame(Math.min(0.05, elapsed / 1000));
    this.raf = busy ? requestAnimationFrame(this.loop) : 0;
  };

  /** 推进一帧。返回 false 时停止渲染循环，静止时不耗电。 */
  private frame(dt: number): boolean {
    this.clock += dt;
    let busy = true;
    if (this.phase === "idle") busy = this.arrange();
    else if (this.phase === "hold") this.hold();
    else if (this.phase === "flick") this.flick();
    else this.fly(dt);
    const camera = this.stage.stepCamera(dt, this.phase === "fly" ? this.pose : undefined);
    this.stage.setPose(this.pose);
    this.stage.render();
    return busy || camera;
  }

  private arrange(): boolean {
    if (this.to.length !== this.pose.length || this.clock > ARRANGE + 0.1) return false;
    const t = clamp01(this.clock / ARRANGE);
    const e = easeInOut(t);
    for (let i = 0; i < this.count; i++) {
      const o = i * STRIDE;
      for (let k = 0; k < 3; k++) this.pose[o + k] = this.from[o + k] + (this.to[o + k] - this.from[o + k]) * e;
      const travel = Math.hypot(this.to[o] - this.from[o], this.to[o + 2] - this.from[o + 2]);
      this.pose[o + 1] += Math.sin(Math.PI * e) * Math.min(1.6, travel * 0.25);
      slerp(this.pose, o, this.from, this.to, e);
    }
    return t < 1;
  }

  private hold(): void {
    const stagger = Math.min(0.12, this.count * 0.004);
    for (let i = 0; i < this.count; i++) {
      const o = i * STRIDE;
      const delay = (i / this.count) * stagger;
      const t = clamp01((this.clock - delay) / GATHER);
      const e = easeOut(t);
      for (let k = 0; k < 3; k++) this.pose[o + k] = this.from[o + k] + (this.to[o + k] - this.from[o + k]) * e;
      this.pose[o + 1] += Math.sin(Math.PI * t) * 0.8;
      slerp(this.pose, o, this.from, this.to, e);
      // 蓄力时随力度下沉并颤动
      const shake = this.power * 0.045;
      this.pose[o] += Math.sin(this.clock * 71 + i * 2.1) * shake;
      this.pose[o + 1] += Math.sin(this.clock * 83 + i * 1.3) * shake - this.power * 0.9;
    }
    const held = this.clock - GATHER * 0.5;
    if (!this.released) {
      this.power = clamp01(held / CHARGE_TIME);
      this.events.charge(this.power);
      const step = Math.floor(this.power * 8);
      if (step > this.tickStep) {
        this.tickStep = step;
        this.haptics.tick();
      }
    }
    if (this.released && this.clock >= GATHER + stagger) this.launch();
  }

  private flick(): void {
    const plan = this.plan!;
    const t = clamp01(this.clock / FLICK);
    const e = easeInOut(t);
    for (let i = 0; i < this.count; i++) {
      const o = i * STRIDE;
      for (let k = 0; k < 3; k++) this.pose[o + k] = this.from[o + k] + (plan.pose[o + k] - this.from[o + k]) * e;
      this.pose[o + 1] -= Math.sin(Math.PI * t) * (0.7 + 0.9 * this.power);
      wear(this.pose, o, plan.pose, this.held[i], this.drawn[i], e);
    }
    // 轨迹缓冲到 0.2 秒以上再离手，播放过程不会等待计算
    if (t >= 1 && (this.playback!.available > 0.2 || this.playback!.complete)) {
      this.audio.toss(this.power, this.coins, this.dice);
      this.haptics.impact(0.55 + 0.45 * this.power);
      this.enter("fly");
    }
  }

  private fly(dt: number): void {
    const pb = this.playback!;
    const body = this.body;
    const speed = this.slow ? SLOW_SPEED : playSpeed(pb.time, this.count);
    pb.step(dt * speed, body, (kind, impulse, x) => {
      const strength = clamp01((impulse / 2100) ** 0.75);
      this.audio.hit(kind, strength, x);
      if (strength > 0.12) this.haptics.impact(strength * 0.8);
    });
    for (let i = 0; i < this.count; i++) {
      const o = i * STRIDE;
      this.pose[o] = body[o];
      this.pose[o + 1] = body[o + 1];
      this.pose[o + 2] = body[o + 2];
      wear(this.pose, o, body, this.drawn[i], this.drawn[i], 0);
    }
    const remaining = pb.available - pb.time;
    if (pb.complete && remaining < 0.35 && !this.closing) {
      this.closing = true;
      this.stage.aimRest(this.pose, this.count, 5);
    } else if (!this.closing) {
      const next = pb.ahead((2 / FOLLOW) * speed);
      this.stage.follow(next.x, next.y, next.z, pb.path(LOOKAHEAD * speed), this.count, FOLLOW, dt);
    }
    if (pb.finished && this.up) this.settle(this.up);
  }

  private settle(up: Float32Array): void {
    const results = readResults(up, this.drawn, this.coins);
    this.values = [...results];
    this.playback = undefined;
    this.to = this.pose.slice();
    this.from = this.pose.slice();
    this.stage.aimRest(this.pose, this.count, 5);
    this.haptics.tick();
    this.events.result(results.slice(0, this.coins), results.slice(this.coins));
    this.enter("idle");
    this.clock = ARRANGE + 1;
  }
}

/** 空闲时的整齐排布：硬币在上，骰子在下，朝向端正 */
function layout(coins: number, dice: number): Float32Array<ArrayBuffer> {
  const pose = new Float32Array((coins + dice) * STRIDE);
  const tray = trayFor(coins, dice);
  const grid = (first: number, n: number, pitch: number, cols: number, y: number, top: number): number => {
    const rows = Math.ceil(n / cols);
    for (let i = 0; i < n; i++) {
      const row = Math.floor(i / cols);
      const inRow = row === rows - 1 ? n - row * cols : cols;
      const o = (first + i) * STRIDE;
      pose[o] = ((i % cols) - (inRow - 1) / 2) * pitch;
      pose[o + 1] = y;
      pose[o + 2] = top + (row + 0.5) * pitch;
      pose[o + 6] = 1;
    }
    return top + rows * pitch;
  };
  const coinPitch = COIN.radius * 2 * (coins + dice <= 8 ? 1.14 : 1.05);
  const diePitch = DIE.half * 2 * 1.4;
  const coinCols = Math.min(Math.floor((tray.hx * 2 - 0.4) / coinPitch), Math.max(1, Math.round(Math.sqrt(coins * 0.72))));
  const block = Math.max(coinCols * coinPitch, 4 * diePitch);
  const dieCols = coins ? Math.max(1, Math.min(dice, Math.floor(block / diePitch))) : Math.max(1, Math.round(Math.sqrt(dice * 0.72)));
  let end = grid(0, coins, coinPitch, coinCols, COIN.thickness / 2, 0);
  if (dice) end = grid(coins, dice, diePitch, dieCols, DIE.half, end + (coins ? 0.35 : 0));
  for (let i = 0; i < coins + dice; i++) pose[i * STRIDE + 2] -= end / 2;
  return pose;
}

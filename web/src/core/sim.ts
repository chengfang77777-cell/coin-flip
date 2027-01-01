import RAPIER from "@dimforge/rapier3d-compat";
import { COIN, DIE, FRAME_DT, GRAVITY, Hit, KICK_STRIDE, playSpeed, STRIDE, TRAY_CORNER, type TossPlan, type Tray } from "./spec.ts";

const MAX_TIME = 7;
/** 还有没躺平的就继续处理，最长到这个时刻 */
const HARD_STOP = 12;
/** 静止判定的比较窗口（秒） */
const WINDOW = 0.1;
/** 倾倒角速度（rad/s），刚好越过半个币厚造成的势垒 */
const TIP = 2.4;
/**
 * 竖着或斜靠着的物体，用户看到的时间最长 3 秒。到 LEAN 秒先推一把，没倒再接着推，
 * 留出的余量够推好几次。按播放时间计，单位秒。
 */
const LEAN = 1.3;
const LEAN_AGAIN = 0.4;
/** 推开后扶正的时长（模拟时间，秒） */
const ASSIST = 0.22;
/** 力度 0~1 对应的上抛高度（cm） */
export const tossHeight = (power: number): number => 30 + 55 * power;

let ready: Promise<void> | undefined;
export const initPhysics = (): Promise<void> => (ready ??= RAPIER.init());

interface Item {
  body: RAPIER.RigidBody;
  collider: RAPIER.Collider;
  die: boolean;
  /** 低速后弹性归零，避免贴地微弹 */
  dead: boolean;
  lastHit: number;
  /** 已经连续竖着或斜靠了多久（播放时间） */
  lean: number;
  pushAt: number;
  pushes: number;
  /** 在这个时刻之前持续往躺平的方向转 */
  assist: number;
}

interface Q {
  x: number;
  y: number;
  z: number;
  w: number;
}

/** 本体三个轴在世界竖直方向上的分量，也就是“本体坐标系里朝上的方向” */
const upOf = (q: Q): [number, number, number] => [2 * (q.x * q.y + q.w * q.z), 1 - 2 * (q.x * q.x + q.z * q.z), 2 * (q.y * q.z - q.w * q.x)];

/**
 * 一次投掷的刚体模拟。硬币是没有正反之分的圆柱，骰子是没有点数的圆角立方体，
 * 这里拿不到任何公平随机量，物理结果与它们因此相互独立。
 */
export class TossSim {
  readonly count: number;
  private readonly tray: Tray;
  private readonly world: RAPIER.World;
  private readonly queue = new RAPIER.EventQueue(true);
  private readonly items: Item[] = [];
  private readonly byHandle = new Map<number, number>();
  /** 每个记录帧内的物理子步数 */
  private readonly substeps: number;
  private readonly dt: number;
  private time = 0;
  private calm = 0;
  private readonly anchor: Float32Array;
  private anchorAge = 0;
  private settling = -1;
  private nextTip = 0;
  private nudges = 0;
  done = false;
  events: number[] = [];

  constructor(plan: TossPlan, power: number) {
    this.count = plan.coins + plan.dice;
    this.tray = plan.tray;
    this.anchor = new Float32Array(this.count * 6).fill(Infinity);
    // 子步越密，撞击瞬间冲过接触面的距离越短；数量多时按计算量递减
    this.substeps = this.count <= 24 ? 4 : this.count <= 60 ? 3 : 2;
    this.dt = FRAME_DT / this.substeps;
    const world = new RAPIER.World({ x: 0, y: -GRAVITY, z: 0 });
    world.timestep = this.dt;
    world.integrationParameters.lengthUnit = 1;
    world.integrationParameters.numSolverIterations = 4;
    world.integrationParameters.contact_natural_frequency = 60;
    this.world = world;
    this.buildTray();

    for (let i = 0; i < this.count; i++) {
      const die = i >= plan.coins;
      const o = i * STRIDE;
      const k = i * KICK_STRIDE;
      const p = plan.pose;
      const az = plan.kick[k + 5];
      const spin = plan.kick[k + 3] * (0.85 + 0.25 * power);
      const body = world.createRigidBody(
        RAPIER.RigidBodyDesc.dynamic()
          .setTranslation(p[o], p[o + 1], p[o + 2])
          .setRotation({ x: p[o + 3], y: p[o + 4], z: p[o + 5], w: p[o + 6] })
          .setLinvel(plan.kick[k], Math.sqrt(2 * GRAVITY * tossHeight(power) * plan.kick[k + 2]), plan.kick[k + 1])
          .setAngvel({ x: Math.cos(az) * spin, y: plan.kick[k + 4], z: Math.sin(az) * spin })
          .setLinearDamping(0.02)
          .setAngularDamping(0.12)
          .setCcdEnabled(true)
          .setCanSleep(false),
      );
      const inner = DIE.half - DIE.round;
      const shape = die
        ? RAPIER.ColliderDesc.roundCuboid(inner, inner, inner, DIE.round).setMass(DIE.mass).setFriction(0.3).setRestitution(0.42)
        : RAPIER.ColliderDesc.cylinder(COIN.thickness / 2, COIN.radius).setMass(COIN.mass).setFriction(0.32).setRestitution(0.5);
      const collider = world.createCollider(
        shape
          .setRestitutionCombineRule(RAPIER.CoefficientCombineRule.Average)
          .setActiveEvents(RAPIER.ActiveEvents.CONTACT_FORCE_EVENTS)
          .setContactForceEventThreshold(COIN.mass * GRAVITY * 5),
        body,
      );
      this.byHandle.set(collider.handle, i);
      this.items.push({ body, collider, die, dead: false, lastHit: -1, lean: 0, pushAt: LEAN, pushes: 0, assist: -1 });
    }
  }

  private buildTray(): void {
    const { hx, hz, rim } = this.tray;
    const wall = 4;
    const tall = 80;
    const fixed = (x: number, y: number, z: number, w: number, h: number, d: number, restitution: number, friction: number, yaw = 0): void => {
      this.world.createCollider(
        RAPIER.ColliderDesc.cuboid(w, h, d)
          .setTranslation(x, y, z)
          .setRotation({ x: 0, y: Math.sin(yaw / 2), z: 0, w: Math.cos(yaw / 2) })
          .setRestitution(restitution)
          .setFriction(friction),
      );
    };
    fixed(0, -5, 0, hx + wall * 2, 5, hz + wall * 2, 0.42, 0.46);
    for (const s of [-1, 1]) {
      fixed(s * (hx + wall), rim / 2, 0, wall, rim / 2, hz + wall * 2, 0.35, 0.06);
      fixed(0, rim / 2, s * (hz + wall), hx + wall * 2, rim / 2, wall, 0.35, 0.06);
      // 边框上方的隐形挡板，只拦飞得过偏的物体
      fixed(s * (hx + wall), rim + tall, 0, wall, tall, hz + wall * 2, 0.15, 0.02);
      fixed(0, rim + tall, s * (hz + wall), hx + wall * 2, tall, wall, 0.15, 0.02);
      // 圆角：每个角用三块斜板贴出弧面
      for (const t of [-1, 1]) {
        for (const a of [Math.PI / 8, Math.PI / 4, (Math.PI * 3) / 8]) {
          const r = TRAY_CORNER + 1;
          fixed(s * (hx - TRAY_CORNER + Math.cos(a) * r), rim / 2, t * (hz - TRAY_CORNER + Math.sin(a) * r), 1, rim / 2, 0.45, 0.35, 0.06, -s * t * a);
        }
      }
    }
  }

  /** 推进一个记录帧，把姿态写进 out。返回 false 表示已经全部静止。 */
  advance(out: Float32Array, offset: number): boolean {
    for (const item of this.items) if (item.assist > this.time) this.lay(item);
    for (let s = 0; s < this.substeps; s++) {
      this.world.step(this.queue);
      this.time += this.dt;
      this.queue.drainContactForceEvents((e) => this.onContact(e));
    }
    this.anchorAge += FRAME_DT;
    const shown = FRAME_DT / playSpeed(this.time, this.count);
    const judge = this.anchorAge >= WINDOW;
    const tolerance = 0.016 + (this.settling < 0 ? 0 : Math.max(0, this.time - this.settling - 1.1) * 0.05);
    let moving = false;
    let tilted = false;
    let airborne = false;
    for (let i = 0; i < this.count; i++) {
      const item = this.items[i];
      const p = item.body.translation();
      const q = item.body.rotation();
      const o = offset + i * STRIDE;
      out[o] = p.x;
      out[o + 1] = p.y;
      out[o + 2] = p.z;
      out[o + 3] = q.x;
      out[o + 4] = q.y;
      out[o + 5] = q.z;
      out[o + 6] = q.w;
      this.seat(item, out, o);
      if (p.y > 3.2) airborne = true;
      const up = upOf(q);
      if (judge) {
        const a = i * 6;
        const n = [p.x, p.y, p.z, up[0], up[1], up[2]];
        for (let c = 0; c < 6; c++) {
          if (Math.abs(n[c] - this.anchor[a + c]) > tolerance) moving = true;
          this.anchor[a + c] = n[c];
        }
      }
      if (this.flat(item, up)) {
        item.lean = 0;
        item.pushAt = item.pushes ? LEAN_AGAIN : LEAN;
      } else {
        tilted = true;
        // 从落到皮面附近开始算；推起来的那一小段也算在内
        if (item.lean > 0 || (p.y < 2 && Math.abs(item.body.linvel().y) < 20)) item.lean += shown;
        if (item.lean >= item.pushAt) this.push(item);
      }
    }
    if (this.settling < 0 && !airborne && this.time > 0.3) this.settling = this.time;
    if (this.settling >= 0) this.calmDown();
    if (judge) {
      this.calm = moving ? 0 : this.calm + this.anchorAge;
      this.anchorAge = 0;
    }
    if (this.calm >= WINDOW) {
      if (tilted && this.time < HARD_STOP) {
        for (const item of this.items) if (!this.flat(item, upOf(item.body.rotation()))) this.push(item);
        return true;
      }
      this.done = true;
    }
    if (this.time >= (tilted ? HARD_STOP : MAX_TIME)) this.done = true;
    return !this.done;
  }

  /**
   * 离散步长会让物体在撞击的那一两步里冲过接触面。记录轨迹时按它的实际外形
   * 贴回皮面和侧壁，画面上就不会穿模；只影响显示位置，不影响物理。
   */
  private seat(item: Item, out: Float32Array, o: number): void {
    const [x, y, z, w] = [out[o + 3], out[o + 4], out[o + 5], out[o + 6]];
    const reach = (a: number, b: number, c: number): number => {
      if (item.die) return (Math.abs(a) + Math.abs(b) + Math.abs(c)) * (DIE.half - DIE.round) + DIE.round;
      return COIN.radius * Math.sqrt(Math.max(0, 1 - b * b)) + (COIN.thickness / 2) * Math.abs(b);
    };
    const low = reach(2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x));
    if (out[o + 1] < low) out[o + 1] = low;
    const sideX = this.tray.hx - reach(1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y));
    const sideZ = this.tray.hz - reach(2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y));
    out[o] = Math.min(sideX, Math.max(-sideX, out[o]));
    out[o + 2] = Math.min(sideZ, Math.max(-sideZ, out[o + 2]));
  }

  /** 收尾：低速弹性归零、滚动阻力渐增、立着的硬币顺势倒下 */
  private calmDown(): void {
    const since = this.time - this.settling;
    const drag = Math.min(7, Math.max(0, since - 0.7) * 3.2);
    const tip = this.time >= this.nextTip;
    if (tip) this.nextTip = this.time + 0.1;
    for (const item of this.items) {
      const { body } = item;
      body.setAngularDamping(0.12 + drag);
      body.setLinearDamping(0.02 + drag * 0.5);
      const v = body.linvel();
      const w = body.angvel();
      if (!item.dead && Math.abs(v.y) < 26 && body.translation().y < 1.6) {
        // 真实材料在低速碰撞时几乎不回弹
        item.dead = true;
        item.collider.setRestitution(0);
        item.collider.setRestitutionCombineRule(RAPIER.CoefficientCombineRule.Min);
      }
      if (tip && !item.die) this.tipOver(body, v, w);
    }
  }

  /**
   * 现实中立着滚的硬币一慢下来就会因表面不平而失稳倒下，刚体求解器却能让它一直立着。
   * 速度降到阈值以下时补一个很小的倾倒角速度，方向取它已经偏向的一侧。
   */
  private tipOver(body: RAPIER.RigidBody, v: RAPIER.Vector, w: RAPIER.Vector): void {
    const q = body.rotation();
    const ny = 1 - 2 * (q.x * q.x + q.z * q.z);
    if (Math.abs(ny) > 0.45) return;
    if (v.x * v.x + v.z * v.z > 22 * 22 || Math.abs(v.y) > 12) return;
    const nx = 2 * (q.x * q.y - q.w * q.z);
    const nz = 2 * (q.y * q.z + q.w * q.x);
    const side = ny >= 0 ? 1 : -1;
    // 绕着地点倾倒：n × y 方向的角速度，加上与之匹配的质心速度
    const ax = -nz * side * TIP;
    const az = nx * side * TIP;
    body.setAngvel({ x: w.x + ax, y: w.y, z: w.z + az }, true);
    body.setLinvel({ x: v.x - az * COIN.radius, y: v.y, z: v.z + ax * COIN.radius }, true);
  }

  /** 是否算躺平。硬币搭在另一枚硬币上只差几度，竖着或靠墙则差得远 */
  private flat(item: Item, up: readonly [number, number, number]): boolean {
    if (item.die) return Math.max(Math.abs(up[0]), Math.abs(up[1]), Math.abs(up[2])) > 0.93;
    return Math.abs(up[1]) > 0.85;
  }

  /** 轻轻弹起并离开墙边，随后扶平。方向只由自身位置和次数决定，与图案无关。 */
  private push(item: Item): void {
    const { body, die } = item;
    const p = body.translation();
    this.nudges++;
    item.pushes++;
    item.pushAt = item.lean + LEAN_AGAIN;
    item.assist = this.time + ASSIST;
    this.calm = 0;
    // 靠近哪面墙就往反方向走；不在墙边就朝中心。连续推不倒时换个方向
    const near = (die ? DIE.half : COIN.radius) + 0.6;
    const toward = (v: number, h: number): number => (Math.abs(v) > h - near ? -Math.sign(v) : (-v / h) * 0.4);
    const angle = Math.atan2(toward(p.z, this.tray.hz), toward(p.x, this.tray.hx)) + (item.pushes - 1) * 0.9;
    const speed = 16 + 4 * Math.min(4, item.pushes);
    const hop = 44 + 10 * Math.min(5, item.pushes);
    body.setLinearDamping(0.02);
    body.setLinvel({ x: Math.cos(angle) * speed, y: hop, z: Math.sin(angle) * speed }, true);
  }

  /** 朝最近的躺平姿态转过去。转向哪一面由当时的倾斜方向决定。 */
  private lay(item: Item): void {
    const q = item.body.rotation();
    const up = upOf(q);
    const axes: [number, number, number][] = [
      [1 - 2 * (q.y * q.y + q.z * q.z), up[0], 2 * (q.x * q.z - q.w * q.y)],
      [2 * (q.x * q.y - q.w * q.z), up[1], 2 * (q.y * q.z + q.w * q.x)],
      [2 * (q.x * q.z + q.w * q.y), up[2], 1 - 2 * (q.x * q.x + q.y * q.y)],
    ];
    const k = item.die ? up.reduce((m, v, i) => (Math.abs(v) > Math.abs(up[m]) ? i : m), 0) : 1;
    const s = up[k] >= 0 ? 1 : -1;
    const [nx, ny, nz] = axes[k];
    // n × y 就是把 n 转向竖直的转轴
    const tilt = Math.acos(Math.min(1, Math.abs(ny)));
    const len = Math.hypot(nx, nz);
    if (len < 1e-4) return;
    const rate = (Math.min(18, tilt * 22) * s) / len;
    item.body.setAngvel({ x: -nz * rate, y: item.body.angvel().y * 0.9, z: nx * rate }, true);
  }

  private onContact(e: RAPIER.TempContactForceEvent): void {
    const a = this.byHandle.get(e.collider1());
    const b = this.byHandle.get(e.collider2());
    const index = a ?? b;
    if (index === undefined) return;
    const item = this.items[index];
    const impulse = e.totalForceMagnitude() * this.dt;
    if (impulse < 60 || this.time - item.lastHit < 0.028) return;
    item.lastHit = this.time;
    const both = a !== undefined && b !== undefined;
    const die = item.die || (both && this.items[b].die);
    const kind = die ? (both ? Hit.DieOther : Hit.DieTray) : both ? Hit.CoinCoin : Hit.CoinTray;
    this.events.push(this.time, kind, impulse, item.body.translation().x);
  }

  /** 每个物体“本体坐标系里朝上的方向” */
  up(): Float32Array {
    return Float32Array.from(this.items.flatMap((item) => upOf(item.body.rotation())));
  }

  get elapsed(): number {
    return this.time;
  }

  get nudged(): number {
    return this.nudges;
  }

  free(): void {
    this.queue.free();
    this.world.free();
  }
}

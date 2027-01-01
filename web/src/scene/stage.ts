import * as THREE from "three";
import { COIN, STRIDE, trayFor, type Tray } from "../core/spec.ts";
import { CoinMeshes, type CoinMaps, type Design, type Finish } from "./coin.ts";
import { DiceMeshes } from "./dice.ts";
import { TrayModel, type Lining } from "./tray.ts";

export type Quality = "auto" | "high" | "low";

/** 临界阻尼弹簧，和帧率无关 */
class Spring {
  value: number;
  velocity = 0;
  target: number;
  constructor(value: number) {
    this.value = value;
    this.target = value;
  }
  step(dt: number, rate: number): void {
    const x = this.value - this.target;
    const e = Math.exp(-rate * dt);
    const t = (this.velocity + rate * x) * dt;
    this.velocity = (this.velocity - rate * t) * e;
    this.value = this.target + (x + t) * e;
  }
  get resting(): boolean {
    return Math.abs(this.value - this.target) < 0.002 && Math.abs(this.velocity) < 0.01;
  }
}

interface Framing {
  x: number;
  y: number;
  z: number;
  /** 画面里必须容纳的半宽、半深 */
  hx: number;
  hz: number;
  pitch: number;
}

const load = (path: string): Promise<THREE.Texture> => new THREE.TextureLoader().loadAsync(path);

async function loadCoin(design: Design): Promise<CoinMaps> {
  const [albedo, normal, orm, plain] = await Promise.all((["albedo", "normal", "orm", "plain"] as const).map((kind) => load(`coin/${design}/${kind}.webp`)));
  albedo.colorSpace = THREE.SRGBColorSpace;
  return { albedo, normal, orm, plain };
}

const FOV = 26;
const BACKDROP = new THREE.Color("#cdc6b8");

export class Stage {
  readonly renderer: THREE.WebGLRenderer;
  private readonly coins: CoinMeshes;
  private readonly dice = new DiceMeshes();
  private coinCount = 0;
  private design: Design;
  private readonly probe = new THREE.Vector3();
  private lightIcons: boolean | undefined;
  private readonly scene = new THREE.Scene();
  private readonly camera = new THREE.PerspectiveCamera(FOV, 1, 1, 600);
  private readonly tray: TrayModel;
  private readonly sun = new THREE.DirectionalLight("#fff0da", 2.05);
  private readonly cam = { x: new Spring(0), y: new Spring(0), z: new Spring(0), dist: new Spring(60), pitch: new Spring(1) };
  private readonly fog = new THREE.Fog(BACKDROP, 100, 400);
  private readonly look = new THREE.Vector3();
  private width = 1;
  private height = 1;
  /** 为了装下所有物体，镜头当前要退到的距离 */
  private wide = 0;
  private insetTop = 0;
  private insetBottom = 0;
  private dpr = 1;
  private readonly textures: THREE.Texture[];
  private quality: Quality = "auto";
  private crowded = false;
  /** 自动档因掉帧累计降低的分辨率倍数 */
  private cut = 0;
  private trayShape: Tray = trayFor(1, 0);
  private framing: Framing = { x: 0, y: 0, z: 0, hx: 3, hz: 3, pitch: 1.1 };
  private rate = 5;
  private samples: number[] = [];
  private refresh = 1000 / 60;

  private constructor(canvas: HTMLCanvasElement, maps: CoinMaps & Record<"leather" | "walnut", THREE.Texture>, design: Design) {
    this.design = design;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance", stencil: false });
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.02;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;

    this.textures = Object.values(maps);
    const aniso = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    for (const t of Object.values(maps)) t.anisotropy = aniso;
    maps.walnut.colorSpace = THREE.SRGBColorSpace;

    this.scene.background = BACKDROP;
    this.scene.fog = this.fog;
    this.scene.environment = this.buildEnvironment();
    this.scene.environmentIntensity = 0.95;

    const table = new THREE.Mesh(
      new THREE.PlaneGeometry(600, 600).rotateX(-Math.PI / 2),
      new THREE.MeshStandardMaterial({ color: "#d3cbbd", roughness: 0.85, metalness: 0 }),
    );
    table.position.y = -0.5;
    table.receiveShadow = true;
    this.tray = new TrayModel(maps);
    this.coins = new CoinMeshes(maps);
    this.scene.add(table, this.tray.group, this.coins.group, this.dice.mesh);

    this.sun.castShadow = true;
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.018;
    this.sun.shadow.radius = 3.2;
    this.scene.add(this.sun, this.sun.target);
  }

  static async create(canvas: HTMLCanvasElement, design: Design): Promise<Stage> {
    const [coin, leather, walnut] = await Promise.all([
      loadCoin(design),
      load("tray/leather-normal.webp"),
      load("tray/walnut.webp"),
    ]);
    return new Stage(canvas, { ...coin, leather, walnut }, design);
  }

  /** 摄影棚环境：头顶大柔光箱 + 两侧灯条，金属才有明暗分界 */
  private buildEnvironment(): THREE.Texture {
    const room = new THREE.Scene();
    const shell = new THREE.Mesh(
      new THREE.SphereGeometry(50, 32, 16),
      new THREE.ShaderMaterial({
        side: THREE.BackSide,
        vertexShader: "varying vec3 d; void main(){ d = position; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }",
        fragmentShader: `varying vec3 d;
          void main(){
            float h = normalize(d).y;
            vec3 low = vec3(0.05, 0.055, 0.045);
            vec3 mid = vec3(0.16, 0.15, 0.135);
            vec3 top = vec3(0.15, 0.155, 0.16);
            gl_FragColor = vec4(h < 0.0 ? mix(mid, low, min(1.0, -h * 3.0)) : mix(mid, top, smoothstep(0.0, 0.7, h)), 1.0);
          }`,
      }),
    );
    room.add(shell);
    const box = (x: number, y: number, z: number, w: number, h: number, color: string, power: number): void => {
      const m = new THREE.Mesh(
        new THREE.PlaneGeometry(w, h),
        new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(power), side: THREE.DoubleSide }),
      );
      m.position.set(x, y, z);
      m.lookAt(0, 0, 0);
      room.add(m);
    };
    // 主光在左后上方，硬币平面只反射到它的边缘，浮雕的左坡亮、右坡暗
    box(-27, 27, -15, 20, 26, "#fff3e2", 8.0);
    box(30, 17, -16, 5, 30, "#dbe8ff", 3.2);
    box(4, 16, 36, 34, 5, "#fff8ee", 1.3);
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const map = pmrem.fromScene(room, 0.012, 0.1, 200).texture;
    pmrem.dispose();
    return map;
  }

  /** 提前编译全部着色器并上传贴图，第一次拉远镜头时不掉帧 */
  async warmUp(): Promise<void> {
    await this.renderer.compileAsync(this.scene, this.camera);
    for (const t of this.textures) this.renderer.initTexture(t);
    // 在托盘全景下真正画一帧，把阴影和木边也走一遍，再回到原镜头
    const saved = Object.values(this.cam).map((s) => s.value);
    const framing = this.framing;
    this.aimTray(this.rate);
    this.snapCamera();
    this.stepCamera(0);
    this.render();
    this.aim(framing, this.rate);
    Object.values(this.cam).forEach((s, i) => (s.value = saved[i]));
    this.stepCamera(0);
    this.render();
  }

  setQuality(q: Quality): void {
    this.quality = q;
    const device = window.devicePixelRatio || 1;
    const shadow = q === "low" ? 1024 : 2048;
    if (this.sun.shadow.mapSize.x !== shadow) {
      this.sun.shadow.mapSize.set(shadow, shadow);
      this.sun.shadow.map?.dispose();
      this.sun.shadow.map = null;
    }
    this.applyDpr(q === "low" ? Math.min(device, 1.25) : q === "high" ? Math.min(device, 2.75) : this.autoDpr());
  }

  /** 自动档：硬币少时把余量换成清晰度，多时优先帧率；掉过帧的设备再整体往下调 */
  private autoDpr(): number {
    return Math.max(1, Math.min(window.devicePixelRatio || 1, this.crowded ? 2 : 2.5) - this.cut);
  }

  setLining(lining: Lining): void {
    this.tray.setLining(lining);
  }

  /** 换一款硬币。贴图全部传到显卡后才切换，期间画面保持原样 */
  async setDesign(design: Design): Promise<void> {
    this.design = design;
    const maps = await loadCoin(design);
    if (this.design !== design) {
      // 加载期间又选了另一款
      for (const t of Object.values(maps)) t.dispose();
      return;
    }
    for (const t of Object.values(maps)) {
      t.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
      this.renderer.initTexture(t);
    }
    this.coins.setMaps(maps);
  }

  setFinish(finish: Finish): void {
    this.coins.setFinish(finish);
  }

  setPose(pose: Float32Array): void {
    this.coins.update(pose);
    this.dice.update(pose, this.coinCount);
  }

  setItems(coins: number, dice: number): void {
    this.coinCount = coins;
    this.coins.setCount(coins, dice);
    this.dice.setCount(dice);
    this.setTray(trayFor(coins, dice));
    this.crowded = coins + dice > 12;
    if (this.quality === "auto" && this.dpr !== this.autoDpr()) this.applyDpr(this.autoDpr());
  }

  private applyDpr(dpr: number): void {
    this.dpr = dpr;
    this.renderer.setPixelRatio(dpr);
    this.renderer.setSize(this.width, this.height, false);
  }

  resize(width: number, height: number, insetTop: number, insetBottom: number): void {
    this.width = width;
    this.height = height;
    this.insetTop = insetTop;
    this.insetBottom = insetBottom;
    this.camera.aspect = width / height;
    // 把视觉中心移到面板以上的可见区域
    this.camera.setViewOffset(width, height, 0, (insetBottom - insetTop) / 2, width, height);
    this.camera.updateProjectionMatrix();
    this.applyDpr(this.dpr);
    this.aim(this.framing, this.rate);
  }

  private setTray(tray: Tray): void {
    this.trayShape = tray;
    this.tray.resize(tray);
    const s = Math.hypot(tray.hx, tray.hz) + 2.2;
    const c = this.sun.shadow.camera;
    c.left = c.bottom = -s;
    c.right = c.top = s;
    c.near = 1;
    c.far = 260;
    c.updateProjectionMatrix();
    // 光从左上方照下，硬币飞到最高处时仍在光的视锥内
    this.sun.position.set(-112, 112, -56);
    this.sun.shadow.needsUpdate = true;
  }

  aim(f: Framing, rate: number): void {
    this.framing = f;
    this.rate = rate;
    const usable = Math.max(0.3, (this.height - this.insetTop - this.insetBottom) / this.height);
    const tv = Math.tan(THREE.MathUtils.degToRad(FOV / 2));
    const th = tv * this.camera.aspect;
    const byWidth = f.hx / th;
    const byDepth = (f.hz * Math.sin(f.pitch)) / (tv * usable);
    this.cam.x.target = f.x;
    this.cam.y.target = f.y;
    this.cam.z.target = f.z;
    this.cam.pitch.target = f.pitch;
    this.cam.dist.target = Math.max(byWidth, byDepth) + f.hz * Math.cos(f.pitch);
  }

  /** 拉到能看见整个托盘 */
  aimTray(rate: number): void {
    this.wide = 0;
    const t = this.trayShape;
    this.aim({ x: 0, y: 0, z: 0, hx: t.hx + WALL_VIEW, hz: t.hz + WALL_VIEW, pitch: 1.08 }, rate);
  }

  /** 以当前朝向对准 look 时，镜头至少要退到多远，才能让每个物体连同四周 margin 都在可见区域内 */
  private reach(pose: Float32Array, look: { x: number; y: number; z: number }, pitch: number, margin: number): number {
    const tv = Math.tan(THREE.MathUtils.degToRad(FOV / 2));
    const th = tv * this.camera.aspect;
    const usable = tv * Math.max(0.3, (this.height - this.insetTop - this.insetBottom) / this.height);
    const [sin, cos] = [Math.sin(pitch), Math.cos(pitch)];
    let far = 0;
    for (let o = 0; o < pose.length; o += STRIDE) {
      const y = pose[o + 1] - look.y;
      const z = pose[o + 2] - look.z;
      const across = (Math.abs(pose[o] - look.x) + margin) / th;
      const along = (Math.abs(y * cos - z * sin) + margin) / usable;
      far = Math.max(far, Math.max(across, along) + y * sin + z * cos);
    }
    return far;
  }

  /** 在垂直于视线的平面内把镜头目标移动最小的距离，让 path 里的物体尽量都进画面。返回移动后需要的镜头距离 */
  private center(path: Float32Array[], pitch: number, dist: number): number {
    const tv = Math.tan(THREE.MathUtils.degToRad(FOV / 2));
    const th = tv * this.camera.aspect;
    const usable = tv * Math.max(0.3, (this.height - this.insetTop - this.insetBottom) / this.height);
    const [sin, cos] = [Math.sin(pitch), Math.cos(pitch)];
    const look = { x: this.cam.x.target, y: this.cam.y.target, z: this.cam.z.target };
    // 每个物体都给出镜头目标的允许范围，取交集；没有交集就取正中
    let [x0, x1, u0, u1] = [-Infinity, Infinity, -Infinity, Infinity];
    for (const pose of path) {
      for (let o = 0; o < pose.length; o += STRIDE) {
        const x = pose[o] - look.x;
        const y = pose[o + 1] - look.y;
        const z = pose[o + 2] - look.z;
        const depth = dist - y * sin - z * cos;
        const u = y * cos - z * sin;
        const w = depth * th - AIR;
        const h = depth * usable - AIR;
        x0 = Math.max(x0, x - w);
        x1 = Math.min(x1, x + w);
        u0 = Math.max(u0, u - h);
        u1 = Math.min(u1, u + h);
      }
    }
    const nearest = (a: number, b: number): number => (a > b ? (a + b) / 2 : Math.min(b, Math.max(a, 0)));
    const dx = nearest(x0, x1);
    const du = nearest(u0, u1);
    look.x = this.cam.x.target += dx;
    look.y = this.cam.y.target += du * cos;
    look.z = this.cam.z.target -= du * sin;
    return path.reduce((far, pose) => Math.max(far, this.reach(pose, look, pitch, AIR)), 0);
  }

  /** 跟拍空中的硬币：偏俯视，硬币迎着镜头飞起，始终以皮面为背景。path 是接下来一小段时间里各物体的位置 */
  follow(x: number, height: number, z: number, path: Float32Array[], count: number, rate: number, dt: number): void {
    const t = this.trayShape;
    const close = count <= 3;
    const view = { hx: close ? 6.4 : t.hx + WALL_VIEW, hz: close ? 6.4 : t.hz + WALL_VIEW, pitch: 1.41 };
    const pan = close ? 0.6 : 0;
    this.aim({ x: x * pan, y: 0, z: z * pan, ...view }, rate);
    const d = this.cam.dist.target;
    const eye = Math.sin(view.pitch) * d;
    this.cam.y.target = Math.max(0, height * 0.6 * Math.min(1, 64 / d), height - eye + 27);
    // 高抛时镜头向后让一点，硬币不会顶到画面上沿
    this.cam.z.target -= ((height - this.cam.y.target) * 0.55) / Math.tan(view.pitch);
    // 有物体要弹远时先平移镜头，平移装不下再后退；退开后慢慢推回来，画面不会来回缩放
    const need = this.center(path, view.pitch, Math.max(d, this.wide));
    this.wide = Math.max(need, this.wide + (need - this.wide) * (1 - Math.exp(-RETURN * dt)));
    this.cam.dist.target = Math.max(d, this.wide);
  }

  /** 对准静止后的硬币 */
  aimRest(pose: Float32Array, count: number, rate: number): void {
    let [x0, x1, z0, z1] = [Infinity, -Infinity, Infinity, -Infinity];
    for (let i = 0; i < count; i++) {
      x0 = Math.min(x0, pose[i * 7]);
      x1 = Math.max(x1, pose[i * 7]);
      z0 = Math.min(z0, pose[i * 7 + 2]);
      z1 = Math.max(z1, pose[i * 7 + 2]);
    }
    const margin = COIN.radius + (count === 1 ? 0.95 : 0.7);
    const t = this.trayShape;
    this.aim(
      {
        x: (x0 + x1) / 2,
        y: 0,
        z: (z0 + z1) / 2,
        hx: Math.min((x1 - x0) / 2 + margin, t.hx + WALL_VIEW),
        hz: Math.min((z1 - z0) / 2 + margin, t.hz + WALL_VIEW),
        pitch: 1.2,
      },
      rate,
    );
  }

  /** 推进镜头。给出 pose 时保证其中每个物体都在画面内。返回 true 表示还没停稳，需要继续渲染。 */
  stepCamera(dt: number, pose?: Float32Array): boolean {
    let busy = false;
    for (const s of Object.values(this.cam)) {
      s.step(dt, this.rate);
      if (!s.resting) busy = true;
    }
    const { x, y, z, dist, pitch } = this.cam;
    if (pose) dist.value = Math.max(dist.value, this.reach(pose, { x: x.value, y: y.value, z: z.value }, pitch.value, COIN.radius + 0.1));
    this.look.set(x.value, y.value, z.value);
    this.camera.position.set(x.value, y.value + Math.sin(pitch.value) * dist.value, z.value + Math.cos(pitch.value) * dist.value);
    this.camera.lookAt(this.look);
    // 只有桌面受雾影响，用来把桌面边缘融进背景
    this.fog.near = dist.value * 1.35;
    this.fog.far = dist.value * 4;
    // 镜头停稳才切换：短时间内来回切，有的系统会漏掉最后一次
    if (!busy) {
      this.camera.updateMatrixWorld();
      this.syncStatusBar();
    }
    return busy;
  }

  /** 状态栏背后是托盘（深色）还是桌面（浅色）：取左、中、右三点，少数服从多数 */
  private syncStatusBar(): void {
    if (!window.CoinHost || !this.insetTop) return;
    let inside = 0;
    for (const x of [-0.7, 0, 0.7]) {
      const p = this.probe.set(x, 1 - STATUS_BAR / this.height, 0.5).unproject(this.camera).sub(this.camera.position);
      const k = -this.camera.position.y / p.y;
      const [px, pz] = [this.camera.position.x + p.x * k, this.camera.position.z + p.z * k];
      if (k > 0 && Math.abs(px) < this.trayShape.hx + 1 && Math.abs(pz) < this.trayShape.hz + 1) inside++;
    }
    const light = inside >= 2;
    if (light === this.lightIcons) return;
    this.lightIcons = light;
    window.CoinHost.lightIcons(light);
  }

  snapCamera(): void {
    for (const s of Object.values(this.cam)) {
      s.value = s.target;
      s.velocity = 0;
    }
  }

  /** 系统回收显存后重新生成环境贴图，其余资源由 three.js 自动重传 */
  rebuild(): void {
    this.scene.environment = this.buildEnvironment();
  }

  render(): void {
    this.renderer.render(this.scene, this.camera);
  }

  /** 连续动画期间每帧喂入间隔（ms）；自动画质据此逐级降低分辨率 */
  feed(frameMs: number): void {
    if (frameMs > 200) return;
    this.samples.push(frameMs);
    if (this.samples.length < 50) return;
    const sorted = this.samples.sort((a, b) => a - b);
    const fast = sorted[5];
    const typical = sorted[32];
    this.samples = [];
    this.refresh = Math.min(this.refresh, Math.max(6, fast));
    if (this.quality !== "auto") return;
    const budget = Math.max(this.refresh, 8.3) * 1.45;
    if (typical > budget && this.dpr > 1) {
      this.cut += 0.25;
      this.applyDpr(this.autoDpr());
    }
  }

  get pixelRatio(): number {
    return this.dpr;
  }
}

/** 状态栏图标所在高度（CSS 像素）的两倍，换算成归一化坐标用 */
const STATUS_BAR = 40;
const WALL_VIEW = 1.75;
/** 跟拍时物体中心到画面边缘至少留出的距离 */
const AIR = COIN.radius + 1;
/** 退开后推回来的快慢 */
const RETURN = 1.6;

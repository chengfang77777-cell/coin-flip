import * as THREE from "three";
import { COIN, DIE, MAX_COINS, MAX_DICE } from "../core/spec.ts";

/** 截面轮廓（右半边上表面，从圆心到腰线）：半径、高度、法线 */
const R = COIN.radius;
const H = COIN.thickness / 2;
const BASIN = H - 0.02;
const PROFILE: readonly (readonly [number, number, number, number])[] = [
  [0, BASIN, 0, 1],
  [R * 0.5, BASIN, 0, 1],
  [R * 0.9, BASIN, 0, 1],
  [R * 0.912, BASIN + 0.004, -0.6, 0.8],
  [R * 0.921, H - 0.003, -0.5, 0.86],
  [R * 0.934, H, 0, 1],
  [R * 0.968, H, 0.08, 1],
  [R * 0.992, H - 0.008, 0.6, 0.8],
  [R, H - 0.02, 1, 0.12],
];
/** 图集：上方 1024 行是两个面，底部 64 行是币边滚字 */
const STRIP = 64 / 1088;
const WAIST = H - 0.02;

function coinGeometry(segments: number): THREE.BufferGeometry {
  const pos: number[] = [];
  const nor: number[] = [];
  const uv: number[] = [];
  const edge: number[] = [];
  const index: number[] = [];
  const cols = segments + 1;

  const ring = (r: number, y: number, nr: number, ny: number, side: 1 | -1, isEdge: number): void => {
    const len = Math.hypot(nr, ny);
    for (let i = 0; i < cols; i++) {
      const a = (i / segments) * Math.PI * 2;
      const c = Math.cos(a);
      const s = Math.sin(a);
      pos.push(c * r, y, s * r);
      nor.push((c * nr) / len, ny / len, (s * nr) / len);
      if (isEdge) {
        uv.push(1 - i / segments, y > 0 ? STRIP * 0.98 : STRIP * 0.02);
      } else {
        // 贴图上方朝 -Z。硬币正反面同向：绕竖轴翻过来时反面图案是正的
        const k = Math.min(r / R, 0.99) * 0.5;
        uv.push((side > 0 ? 0.25 : 0.75) + c * k * 0.5 * side, STRIP + (0.5 - s * k) * (1 - STRIP));
      }
      edge.push(isEdge);
    }
  };
  const stitch = (first: number, rows: number, flip: boolean): void => {
    for (let r = 0; r < rows - 1; r++) {
      for (let i = 0; i < segments; i++) {
        const a = first + r * cols + i;
        const b = a + cols;
        if (flip) index.push(a, b, a + 1, a + 1, b, b + 1);
        else index.push(a, a + 1, b, a + 1, b + 1, b);
      }
    }
  };
  for (const side of [1, -1] as const) {
    const first = pos.length / 3;
    for (const [r, y, nr, ny] of PROFILE) ring(r, y * side, nr, ny * side, side, 0);
    stitch(first, PROFILE.length, side < 0);
  }
  const first = pos.length / 3;
  ring(R, WAIST, 1, 0, 1, 1);
  ring(R, -WAIST, 1, 0, 1, 1);
  stitch(first, 2, false);

  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  g.setAttribute("aEdge", new THREE.Float32BufferAttribute(edge, 1));
  g.setIndex(index);
  return g;
}

function coinMaterial(maps: { albedo: THREE.Texture; normal: THREE.Texture; orm: THREE.Texture }): THREE.MeshStandardMaterial {
  const mat = new THREE.MeshStandardMaterial({
    map: maps.albedo,
    normalMap: maps.normal,
    normalScale: new THREE.Vector2(1.35, 1.35),
    roughnessMap: maps.orm,
    metalnessMap: maps.orm,
    aoMap: maps.orm,
    aoMapIntensity: 0.55,
    color: new THREE.Color(0.98, 0.977, 0.965),
    metalness: 1,
    roughness: 1,
    envMapIntensity: 1.3,
    fog: false,
  });
  mat.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nattribute float aEdge;\nvarying float vEdge;\nvarying vec3 vLocal;\nvarying vec3 vRadial;")
      .replace(
        "#include <begin_vertex>",
        `#include <begin_vertex>
        vEdge = aEdge;
        vLocal = position;
        vRadial = normalMatrix * mat3(instanceMatrix) * vec3(position.x, 0.0, position.z);`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", "#include <common>\nvarying float vEdge;\nvarying vec3 vLocal;\nvarying vec3 vRadial;")
      .replace(
        "#include <emissivemap_fragment>",
        `#include <emissivemap_fragment>
        // 桌面和浅色环境的反光：金属没有漫反射，背光或反射到暗处时靠这一层保持镍白，不会整面发黑
        totalEmissiveRadiance += diffuseColor.rgb * mix(0.10, 0.20, 1.0 - clamp(dot(normal, normalize(vViewPosition)), 0.0, 1.0));
        #if NUM_DIR_LIGHTS > 0
        if (vEdge < 0.5) {
          // 铸币时金属向外流动留下的放射状细纹：沿半径方向的各向异性高光，即“车轮光”
          vec3 halfway = normalize(directionalLights[0].direction + normalize(vViewPosition));
          float along = dot(normalize(vRadial), halfway);
          float facing = smoothstep(0.0, 0.35, dot(normal, directionalLights[0].direction));
          float luster = pow(max(0.0, 1.0 - along * along), 22.0) * facing * smoothstep(0.05, 0.35, length(vLocal.xz));
          // 只有光滑的底面才有车轮光，浮雕是喷砂面
          luster *= 1.0 - smoothstep(0.24, 0.31, roughnessFactor);
          totalEmissiveRadiance += diffuseColor.rgb * luster * 0.85;
        }
        #endif`,
      );
  };
  return mat;
}

export class CoinMeshes {
  readonly group = new THREE.Group();
  private readonly fine: THREE.InstancedMesh;
  private readonly coarse: THREE.InstancedMesh;
  private readonly contact: THREE.InstancedMesh;
  private readonly m = new THREE.Matrix4();
  private readonly p = new THREE.Vector3();
  private readonly q = new THREE.Quaternion();
  private readonly s = new THREE.Vector3(1, 1, 1);
  private readonly level = new THREE.Quaternion();
  private readonly tint = new THREE.Color();
  private count = 0;
  private dice = 0;

  constructor(maps: { albedo: THREE.Texture; normal: THREE.Texture; orm: THREE.Texture }) {
    const material = coinMaterial(maps);
    this.fine = new THREE.InstancedMesh(coinGeometry(144), material, 12);
    this.coarse = new THREE.InstancedMesh(coinGeometry(48), material, MAX_COINS);
    this.contact = new THREE.InstancedMesh(
      new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
      new THREE.MeshBasicMaterial({
        map: contactTexture(),
        blending: THREE.MultiplyBlending,
        premultipliedAlpha: true,
        transparent: true,
        depthWrite: false,
        toneMapped: false,
        fog: false,
      }),
      MAX_COINS + MAX_DICE,
    );
    for (const mesh of [this.fine, this.coarse]) {
      mesh.castShadow = true;
      mesh.receiveShadow = true;
    }
    for (const mesh of [this.fine, this.coarse, this.contact]) {
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      mesh.frustumCulled = false;
      this.group.add(mesh);
    }
    for (let i = 0; i < MAX_COINS + MAX_DICE; i++) this.contact.setColorAt(i, this.tint.setScalar(1));
    this.contact.renderOrder = 1;
  }

  setCount(n: number, dice: number): void {
    this.count = n;
    this.dice = dice;
    const fine = n <= 12;
    this.fine.visible = fine;
    this.coarse.visible = !fine;
    this.fine.count = fine ? n : 0;
    this.coarse.count = fine ? 0 : n;
    this.contact.count = n + dice;
  }

  /** pose 为显示姿态，每个物体 7 个数，硬币在前、骰子在后 */
  update(pose: Float32Array): void {
    const mesh = this.count <= 12 ? this.fine : this.coarse;
    for (let i = 0; i < this.count + this.dice; i++) {
      const o = i * 7;
      const die = i >= this.count;
      this.p.set(pose[o], pose[o + 1], pose[o + 2]);
      this.q.set(pose[o + 3], pose[o + 4], pose[o + 5], pose[o + 6]);
      if (!die) {
        this.s.setScalar(1);
        mesh.setMatrixAt(i, this.m.compose(this.p, this.q, this.s));
      }

      // 接触阴影：越贴近皮面越深
      const lift = Math.max(0, this.p.y - (die ? DIE.half : COIN.thickness));
      const strength = Math.exp(-lift * 0.9) * (die ? 0.7 : 0.85);
      const size = strength < 0.02 ? 0 : (die ? DIE.half * 2.7 : R * 2 + 0.55) + lift * 0.5;
      this.p.y = 0.006 + i * 0.00002;
      this.s.set(size, 1, size);
      this.contact.setMatrixAt(i, this.m.compose(this.p, this.level, this.s));
      // 乘法混合：乘到 1 以上会截断成白色，即不变暗
      this.contact.setColorAt(i, this.tint.setScalar(1 + (1 - strength) * 9));
    }
    mesh.instanceMatrix.needsUpdate = true;
    this.contact.instanceMatrix.needsUpdate = true;
    if (this.contact.instanceColor) this.contact.instanceColor.needsUpdate = true;
  }
}

function contactTexture(): THREE.Texture {
  const size = 128;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const d = Math.hypot(x - 63.5, y - 63.5) / 64;
      const t = Math.min(1, Math.max(0, (d - 0.72) / 0.28));
      const v = 90 + 165 * (t * t * (3 - 2 * t));
      const o = (y * size + x) * 4;
      data[o] = data[o + 1] = data[o + 2] = v;
      data[o + 3] = 255;
    }
  }
  const tex = new THREE.DataTexture(data, size, size);
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.needsUpdate = true;
  return tex;
}

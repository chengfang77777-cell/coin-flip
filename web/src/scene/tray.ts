import * as THREE from "three";
import { toCreasedNormals } from "three/addons/utils/BufferGeometryUtils.js";
import { TRAY_CORNER, type Tray } from "../core/spec.ts";

/** 皮面颜色 */
export const LININGS = {
  ink: { color: "#1a2c50", chip: "#24385c" },
  graphite: { color: "#2a2c30", chip: "#43464c" },
  wine: { color: "#47111a", chip: "#6e2029" },
  camel: { color: "#8a5f38", chip: "#b4875a" },
} as const;
export type Lining = keyof typeof LININGS;

const CORNER = TRAY_CORNER;
const WALL = 1.25;

function roundedRect(target: THREE.Path, hx: number, hz: number, r: number): void {
  target.moveTo(-hx + r, -hz);
  target.lineTo(hx - r, -hz);
  target.absarc(hx - r, -hz + r, r, -Math.PI / 2, 0, false);
  target.lineTo(hx, hz - r);
  target.absarc(hx - r, hz - r, r, 0, Math.PI / 2, false);
  target.lineTo(-hx + r, hz);
  target.absarc(-hx + r, hz - r, r, Math.PI / 2, Math.PI, false);
  target.lineTo(-hx, -hz + r);
  target.absarc(-hx + r, -hz + r, r, Math.PI, Math.PI * 1.5, false);
}

/** 胡桃木边框 + 墨绿皮革内衬的托盘，尺寸随硬币数量变化。 */
export class TrayModel {
  readonly group = new THREE.Group();
  private readonly leather: THREE.MeshStandardMaterial;
  private readonly wood: THREE.MeshStandardMaterial;
  private readonly floor: THREE.Mesh;
  private readonly rim: THREE.Mesh;
  private key = "";

  constructor(maps: { leather: THREE.Texture; walnut: THREE.Texture }) {
    maps.leather.wrapS = maps.leather.wrapT = THREE.RepeatWrapping;
    maps.walnut.wrapS = maps.walnut.wrapT = THREE.RepeatWrapping;
    maps.leather.repeat.set(1 / 3.1, 1 / 3.1);
    maps.walnut.repeat.set(1 / 15, 1 / 4);
    this.leather = new THREE.MeshStandardMaterial({
      color: new THREE.Color(LININGS.ink.color),
      normalMap: maps.leather,
      normalScale: new THREE.Vector2(0.42, 0.42),
      roughness: 0.66,
      metalness: 0,
      envMapIntensity: 0.7,
      fog: false,
    });
    this.wood = new THREE.MeshStandardMaterial({ map: maps.walnut, roughness: 0.42, metalness: 0, envMapIntensity: 0.9, fog: false });
    this.floor = new THREE.Mesh(new THREE.BufferGeometry(), this.leather);
    this.rim = new THREE.Mesh(new THREE.BufferGeometry(), this.wood);
    this.floor.receiveShadow = true;
    this.rim.receiveShadow = true;
    this.rim.castShadow = true;
    this.group.add(this.floor, this.rim);
  }

  setLining(lining: Lining): void {
    this.leather.color.set(LININGS[lining].color);
  }

  resize(t: Tray): void {
    const key = `${t.hx},${t.hz}`;
    if (key === this.key) return;
    this.key = key;
    const inner = new THREE.Shape();
    roundedRect(inner, t.hx + 0.1, t.hz + 0.1, CORNER);
    this.floor.geometry.dispose();
    this.floor.geometry = new THREE.ShapeGeometry(inner, 10).rotateX(-Math.PI / 2);

    const bevel = 0.22;
    const outer = new THREE.Shape();
    roundedRect(outer, t.hx + WALL - bevel, t.hz + WALL - bevel, CORNER + WALL - bevel);
    const hole = new THREE.Path();
    roundedRect(hole, t.hx + bevel, t.hz + bevel, CORNER + bevel);
    outer.holes.push(hole);
    this.rim.geometry.dispose();
    const g = new THREE.ExtrudeGeometry(outer, {
      depth: t.rim + 0.5 - bevel,
      bevelEnabled: true,
      bevelThickness: bevel,
      bevelSize: bevel,
      bevelSegments: 5,
      curveSegments: 14,
    });
    g.rotateX(-Math.PI / 2).translate(0, -0.5, 0);
    alignGrain(g, t);
    this.rim.geometry = toCreasedNormals(g, 0.9);
    if (this.rim.geometry !== g) g.dispose();
  }
}

/** 让木纹沿着每条边的长度方向走，四角斜接。 */
function alignGrain(g: THREE.BufferGeometry, t: Tray): void {
  const p = g.getAttribute("position");
  const uv = g.getAttribute("uv");
  for (let i = 0; i < p.count; i += 3) {
    const cx = (p.getX(i) + p.getX(i + 1) + p.getX(i + 2)) / 3;
    const cz = (p.getZ(i) + p.getZ(i + 1) + p.getZ(i + 2)) / 3;
    const alongZ = Math.abs(cx) - t.hx > Math.abs(cz) - t.hz;
    for (let k = i; k < i + 3; k++) {
      const x = p.getX(k);
      const z = p.getZ(k);
      const y = p.getY(k);
      if (alongZ) uv.setXY(k, z + (cx > 0 ? 31 : 0), x + y);
      else uv.setXY(k, x + (cz > 0 ? 17 : 5), z + y);
    }
  }
}

import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { DIE, MAX_DICE } from "../core/spec.ts";

/**
 * 象牙白树脂骰子，一点和四点为红色。点数在着色器里按几何位置算出，
 * 放大多少都清晰，不占贴图。面的编号与 core/fair.ts 一致：+Y=1 −Y=6 +Z=2 −Z=5 +X=3 −X=4。
 */
function dieMaterial(): THREE.MeshStandardMaterial {
  const mat = new THREE.MeshStandardMaterial({ color: "#f1ebdd", roughness: 0.2, metalness: 0, envMapIntensity: 1.15, fog: false });
  mat.onBeforeCompile = (shader) => {
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vDie;\nvarying mat3 vBasis;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvDie = position;\nvBasis = normalMatrix * mat3(instanceMatrix);");
    shader.fragmentShader = shader.fragmentShader
      .replace(
        "#include <common>",
        `#include <common>
        varying vec3 vDie;
        varying mat3 vBasis;
        vec2 gPip;
        float gPipR;
        bool gRed;
        void pipNear(vec2 q, vec2 c) { if (dot(q - c, q - c) < dot(gPip, gPip)) gPip = q - c; }
        void findPip() {
          vec3 a = abs(vDie);
          int v; vec2 q;
          if (a.y >= a.x && a.y >= a.z) { v = vDie.y > 0.0 ? 1 : 6; q = vDie.xz; }
          else if (a.z >= a.x) { v = vDie.z > 0.0 ? 2 : 5; q = vDie.xy; }
          else { v = vDie.x > 0.0 ? 3 : 4; q = vDie.zy; }
          const float s = 0.40;
          gPip = vec2(9.0);
          gPipR = v == 1 ? 0.27 : 0.15;
          gRed = v == 1 || v == 4;
          if (v == 1 || v == 3 || v == 5) pipNear(q, vec2(0.0));
          if (v >= 2) { pipNear(q, vec2(s, s)); pipNear(q, vec2(-s, -s)); }
          if (v >= 4) { pipNear(q, vec2(-s, s)); pipNear(q, vec2(s, -s)); }
          if (v == 6) { pipNear(q, vec2(0.0, s)); pipNear(q, vec2(0.0, -s)); }
        }`,
      )
      .replace(
        "#include <map_fragment>",
        `#include <map_fragment>
        findPip();
        float pipD = length(gPip);
        float pipAA = max(fwidth(pipD), 0.004);
        // 相邻面交界处距离会跳变，fwidth 变大时按半径截断
        float pip = 1.0 - smoothstep(gPipR - min(pipAA, 0.05), gPipR + min(pipAA, 0.05), pipD);
        diffuseColor.rgb = mix(diffuseColor.rgb, gRed ? vec3(0.62, 0.035, 0.03) : vec3(0.018, 0.02, 0.024), pip);
        // 凹坑上沿的遮蔽
        diffuseColor.rgb *= 1.0 - 0.35 * pip * smoothstep(0.55, 1.0, pipD / gPipR);`,
      )
      .replace(
        "#include <normal_fragment_maps>",
        `#include <normal_fragment_maps>
        if (pip > 0.0) {
          vec3 a = abs(vDie);
          vec2 t = gPip / gPipR;
          vec3 inward = a.y >= a.x && a.y >= a.z ? vec3(t.x, 0.0, t.y) : a.z >= a.x ? vec3(t.x, t.y, 0.0) : vec3(0.0, t.y, t.x);
          normal = normalize(normal - normalize(vBasis[1]) * 0.0 - (vBasis * inward) * 0.85 * pip);
        }`,
      )
      .replace("#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, 0.34, pip);");
  };
  return mat;
}

export class DiceMeshes {
  readonly mesh: THREE.InstancedMesh;
  private readonly m = new THREE.Matrix4();
  private readonly p = new THREE.Vector3();
  private readonly q = new THREE.Quaternion();
  private readonly one = new THREE.Vector3(1, 1, 1);

  constructor() {
    const size = DIE.half * 2;
    this.mesh = new THREE.InstancedMesh(new RoundedBoxGeometry(size, size, size, 5, DIE.round), dieMaterial(), MAX_DICE);
    this.mesh.castShadow = true;
    this.mesh.receiveShadow = true;
    this.mesh.frustumCulled = false;
    this.mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.mesh.count = 0;
  }

  setCount(n: number): void {
    this.mesh.count = n;
    this.mesh.visible = n > 0;
  }

  /** pose 里从第 first 个物体开始是骰子 */
  update(pose: Float32Array, first: number): void {
    for (let i = 0; i < this.mesh.count; i++) {
      const o = (first + i) * 7;
      this.p.set(pose[o], pose[o + 1], pose[o + 2]);
      this.q.set(pose[o + 3], pose[o + 4], pose[o + 5], pose[o + 6]);
      this.mesh.setMatrixAt(i, this.m.compose(this.p, this.q, this.one));
    }
    this.mesh.instanceMatrix.needsUpdate = true;
  }
}

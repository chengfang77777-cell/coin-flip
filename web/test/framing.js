/** 逐帧检查飞行和落地时有没有物体跑出可见区域（顶栏与底部面板之间）。在开发页里用：await framing(硬币, 骰子, 次数) */
window.framing = async (coins, dice, rounds) => {
  const g = window.__game;
  const s = g.stage;
  const idle = () => new Promise((r) => setTimeout(r));
  cancelAnimationFrame(g.raf);
  g.raf = 1; // 占住循环，由这里手动推进
  const render = s.render;
  s.render = () => {};
  g.setItems(coins, dice, true);
  const n = coins + dice;
  const out = { coins, dice, frames: 0, outside: 0, throws: 0, worst: 0, zoom: [0, 0] };
  const tv = Math.tan((13 * Math.PI) / 180);
  for (let k = 0; k < rounds; k++) {
    g.press();
    for (let i = 0; i < 40; i++) g.frame(1 / 60);
    g.release(k / Math.max(1, rounds - 1));
    let bad = false;
    while (g.phase !== "idle") {
      if (g.phase === "flick" || !g.playback?.complete) await idle();
      g.frame(1 / 60);
      if (g.phase !== "fly") continue;
      out.frames++;
      const usable = (s.height - s.insetTop - s.insetBottom) / s.height;
      const { x, y, z, dist, pitch } = s.cam;
      const [sn, cs] = [Math.sin(pitch.value), Math.cos(pitch.value)];
      let over = 0;
      for (let i = 0; i < n; i++) {
        const [dx, dy, dz] = [g.pose[i * 7] - x.value, g.pose[i * 7 + 1] - y.value, g.pose[i * 7 + 2] - z.value];
        const depth = dist.value - dy * sn - dz * cs;
        const r = i < coins ? 1.25 : 1.1;
        over = Math.max(over, (Math.abs(dx) + r) / (depth * tv * s.camera.aspect), (Math.abs(dy * cs - dz * sn) + r) / (depth * tv * usable));
      }
      out.worst = Math.max(out.worst, over);
      if (over > 1) {
        out.outside++;
        bad = true;
      }
    }
    if (bad) out.throws++;
    for (let i = 0; i < 60; i++) g.frame(1 / 60);
  }
  s.render = render;
  g.raf = 0;
  g.wake();
  return out;
};

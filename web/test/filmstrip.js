// 在开发页面里执行：逐帧推进一次投掷，拼成连拍图。film(硬币数, 骰子数, 力度, 每格间隔帧, 格数)
window.film = async (n, dice, power, every, cells, cols = 6) => {
  const g = window.__game;
  cancelAnimationFrame(g.raf); g.raf = 1; // 停掉自动循环，手动推进
  const dt = 1 / 60;
  if (g.coins !== n || g.dice !== dice) { g.setItems(n, dice); for (let i = 0; i < 90; i++) g.frame(dt); }
  const src = document.getElementById('view');
  const w = 200, h = Math.round(w * src.height / src.width * 0.74);
  const out = document.createElement('canvas');
  out.width = w * cols; out.height = h * Math.ceil(cells / cols);
  const c = out.getContext('2d');
  const snap = (k) => c.drawImage(src, 0, 0, src.width, src.height * 0.74, (k % cols) * w, Math.floor(k / cols) * h, w - 2, h - 2);
  g.press(); g.release(power);
  const wait = () => new Promise(r => setTimeout(r, 0));
  let k = 0, f = 0, guard = 0; const cost = [];
  while (guard++ < 3000) {
    await wait();
    if (g.phase === 'flick' && g.playback && !g.playback.complete) { await new Promise(r => setTimeout(r, 30)); }
    const t = performance.now(); g.frame(dt); cost.push(performance.now() - t);
    if (f++ % every === 0 && k < cells - 1) snap(k++);
    if (g.phase === 'idle') break;
  }
  const seconds = f / 60;
  for (let i = 0; i < 90; i++) g.frame(dt);
  snap(k);
  out.style.cssText = 'position:fixed;inset:0;width:100%;z-index:99;background:#fff'; out.id = 'film';
  document.getElementById('film')?.remove(); document.body.append(out);
  g.raf = 0;
  cost.sort((a, b) => a - b);
  return { seconds, cpuMedian: cost[cost.length >> 1].toFixed(2), cpuP99: cost[Math.floor(cost.length * .99)].toFixed(2), values: g.values.join('') };
};

// 连投多次，核对画面与界面计数一致：verify(硬币数, 骰子数, 次数)
// 画面上的结果从模型的最终姿态独立推算，不经过 core/fair.ts
window.verify = async (n, dice, times) => {
  const g = window.__game;
  cancelAnimationFrame(g.raf); g.raf = 1;
  if (g.coins !== n || g.dice !== dice) { g.setItems(n, dice, true); g.frame(1 / 60); }
  let bad = 0, tilted = 0, stuck = 0, heads = 0; const pips = [0, 0, 0, 0, 0, 0];
  let shown; const emit = g.events.result; g.events.result = (c, d) => { shown = [...c, ...d]; emit(c, d); };
  for (let k = 0; k < times; k++) {
    g.press(); g.release(Math.random());
    for (let i = 0; i < 4000 && g.phase !== 'idle'; i++) { if (i % 3 === 0) await new Promise(r => setTimeout(r, 0)); g.frame(0.05); }
    if (g.phase !== 'idle') { stuck++; continue; }
    for (let i = 0; i < n + dice; i++) {
      const [x, y, z, w] = g.pose.slice(i * 7 + 3, i * 7 + 7);
      // 世界 +Y 在模型坐标里的方向，即朝上的是模型的哪一侧
      const u = [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)];
      let v;
      if (i < n) { v = u[1] > 0 ? 1 : 0; heads += v; }
      else { const a = u.map(Math.abs), m = a.indexOf(Math.max(...a)); v = [[3, 4], [1, 6], [2, 5]][m][u[m] > 0 ? 0 : 1]; pips[v - 1]++; if (a[m] < 0.9) tilted++; }
      if (v !== shown[i]) bad++;
    }
  }
  g.events.result = emit; g.raf = 0; g.wake();
  return { 硬币: n * times, 骰子: dice * times, 不一致: bad, 卡住: stuck, 斜靠骰子: tilted, heads, pips };
};

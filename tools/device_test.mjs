// 真机实测：经 USB 调试口只在应用页面内部驱动投掷，不向系统屏幕发送点击。
// 需要 -PwebDebug=true 的测试包。用法：node tools/device_test.mjs <输出目录> <硬币+骰子,...> [每组次数]，例如 1+0,10+5
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";

const ADB = process.env.ADB ?? "adb"; // 不在 PATH 里时用环境变量 ADB 指定
const adb = (...a) => execFileSync(ADB, a, { encoding: "utf8" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const focused = () => adb("shell", "dumpsys window 2>/dev/null | grep -m1 mCurrentFocus").includes("com.coinflip.app");
const guard = () => { if (!focused()) { console.log("前台已不是掷硬币，停止测试"); process.exit(2); } };

// 第 4 个参数可选画质：auto / high / low。截图要用 adb screencap，调试口截不到 WebGL 画面。
const [out, list = "1+0,10+5,100+30", times = "3", quality = ""] = process.argv.slice(2);
guard();
const pid = adb("shell", "pidof com.coinflip.app").trim();
adb("forward", "tcp:9333", `localabstract:webview_devtools_remote_${pid}`);
const [target] = await (await fetch("http://127.0.0.1:9333/json")).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
let id = 0;
const pending = new Map();
const logs = [];
ws.onmessage = (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { pending.get(m.id)(m.result ?? m.error); pending.delete(m.id); }
  else if (m.method === "Runtime.exceptionThrown") logs.push(m.params.exceptionDetails.text + " " + (m.params.exceptionDetails.exception?.description ?? ""));
  else if (m.method === "Runtime.consoleAPICalled" && ["error", "warning"].includes(m.params.type)) logs.push(m.params.args.map((a) => a.value).join(" "));
};
const send = (method, params = {}) => new Promise((r) => { pending.set(++id, r); ws.send(JSON.stringify({ id, method, params })); });
const run = async (expression) => (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.value;
await send("Runtime.enable");

console.log(await run(`(() => { const g = document.createElement('canvas').getContext('webgl2'); const e = g.getExtension('WEBGL_debug_renderer_info'); const v = document.getElementById('view');
  return JSON.stringify({ gpu: g.getParameter(e.UNMASKED_RENDERER_WEBGL), dpr: devicePixelRatio, css: innerWidth + 'x' + innerHeight, canvas: v.width + 'x' + v.height, host: typeof window.CoinHost, ready: document.body.className,
  top: getComputedStyle(document.documentElement).getPropertyValue('--inset-top'), bottom: getComputedStyle(document.documentElement).getPropertyValue('--inset-bottom') }); })()`));

const shot = (name) => { guard(); writeFileSync(`${out}/${name}.png`, execFileSync(ADB, ["exec-out", "screencap", "-p"], { maxBuffer: 1 << 26 })); };
if (quality) await run(`document.querySelector('#set-quality [data-v=${quality}]').click()`);
for (const n of list.split(",")) {
  const [coins, dice] = n.split("+").map(Number);
  guard();
  const set = (kind, v) => run(`(async () => { document.getElementById('${kind}').click(); await new Promise(r => setTimeout(r, 350));
    for (const c of '${v}') [...document.querySelectorAll('#keys button')].find(b => b.textContent === c).click();
    document.querySelector('#keys .ok').click(); await new Promise(r => setTimeout(r, 700)); })()`);
  // 两样至少留一个，先设大的那个
  for (const [kind, v] of [["coins", coins], ["dice", dice]].sort((a, b) => b[1] - a[1])) await set(kind, v);
  for (let k = 0; k < Number(times); k++) {
    guard();
    const hold = [80, 700, 1200][k % 3];
    await run(`(() => { window.__f = []; window.__slow = []; let last = 0; const t0 = performance.now(); const tick = t => { if (last) { __f.push(t - last); if (t - last > 20) __slow.push(Math.round(t - t0) + 'ms处' + Math.round(t - last) + 'ms ' + document.getElementById('toss-label').textContent); } last = t; window.__id = requestAnimationFrame(tick); }; requestAnimationFrame(tick); })()`);
    const r = JSON.parse(await run(`(() => { const b = document.getElementById('toss').getBoundingClientRect(); return JSON.stringify([b.x + b.width / 2, b.y + b.height / 2]); })()`));
    const t0 = Date.now();
    await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: r[0], y: r[1] }] });
    await sleep(hold);
    await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await run(`new Promise(r => { const b = document.getElementById('toss'); let seen = false; const t = setInterval(() => { const d = b.getAttribute('aria-disabled') === 'true'; if (d) seen = true; else if (seen) { clearInterval(t); r(); } }, 30); setTimeout(() => { clearInterval(t); r(); }, 15000); })`);
    const res = JSON.parse(await run(`(() => { cancelAnimationFrame(__id); const f = __f.slice().sort((a, b) => a - b); const s = f.reduce((a, b) => a + b, 0); const v = document.getElementById('view');
      return JSON.stringify({ fps: +(1000 * f.length / s).toFixed(1), 中位ms: +f[f.length >> 1].toFixed(1), p95: +f[Math.floor(f.length * .95)].toFixed(1), p99: +f[Math.floor(f.length * .99)].toFixed(1), 最差: +f.at(-1).toFixed(1), 慢帧: __slow, canvas: v.width + 'x' + v.height, 结果: document.getElementById('result').innerText.replace(/\\n/g, ' ') }); })()`));
    console.log(JSON.stringify({ 数量: n, 按住: hold, 秒: ((Date.now() - t0) / 1000).toFixed(1), ...res }));
  }
  await sleep(900);
  shot(`device-${n}`);
}
console.log("日志", JSON.stringify(logs.slice(0, 6)));
ws.close();
process.exit(0);

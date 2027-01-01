// 在手机页面里执行一段表达式并打印结果：node tools/device_eval.mjs "<表达式>"（需测试包在前台）
import { execFileSync } from "node:child_process";
const ADB = process.env.ADB ?? "adb"; // 不在 PATH 里时用环境变量 ADB 指定
const adb = (...a) => execFileSync(ADB, a, { encoding: "utf8" });
if (!adb("shell", "dumpsys window 2>/dev/null | grep -m1 mCurrentFocus").includes("com.coinflip.app")) { console.log("前台不是掷硬币，停止"); process.exit(2); }
adb("forward", "tcp:9333", `localabstract:webview_devtools_remote_${adb("shell", "pidof com.coinflip.app").trim()}`);
const [t] = await (await fetch("http://127.0.0.1:9333/json")).json();
const ws = new WebSocket(t.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
ws.onmessage = (e) => { const r = JSON.parse(e.data).result; console.log(r?.result?.value ?? JSON.stringify(r)); process.exit(0); };
ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression: process.argv[2], awaitPromise: true, returnByValue: true } }));

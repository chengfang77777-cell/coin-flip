import { lang, t } from "../i18n.ts";
import type { Stats, TossRecord } from "../stats.ts";
import { dieIcon } from "./die.ts";

const pct = (k: number, n: number): string => (n ? `${((k / n) * 100).toFixed(1)}%` : "—");
const num = (n: number): string => n.toLocaleString(lang);

/** 累计正面率曲线。灰带为公平硬币 95% 的正常波动范围（±2σ = ±1/√n）。 */
function curve(points: [number, number][]): string {
  const W = 340;
  const H = 168;
  const L = 34;
  const R = 8;
  const T = 26;
  const B = 20;
  const max = points[points.length - 1][0];
  const last = points[points.length - 1];
  const spread = Math.max(0.1, ...points.filter((p) => p[0] >= max * 0.1).map(([n, h]) => Math.abs(h / n - 0.5) * 1.25));
  const range = Math.min(0.5, Math.ceil(spread * 20) / 20);
  const x = (n: number): number => L + (n / max) * (W - L - R);
  const y = (v: number): number => T + (1 - (Math.min(0.5 + range, Math.max(0.5 - range, v)) - (0.5 - range)) / (2 * range)) * (H - T - B);
  const band: string[] = [];
  const back: string[] = [];
  for (let i = 0; i <= 60; i++) {
    const n = Math.max(0.5, (max * (i / 60) ** 2));
    band.push(`${x(n).toFixed(1)},${y(0.5 + 1 / Math.sqrt(n)).toFixed(1)}`);
    back.unshift(`${x(n).toFixed(1)},${y(0.5 - 1 / Math.sqrt(n)).toFixed(1)}`);
  }
  const line = points.map(([n, h]) => `${x(n).toFixed(1)},${y(h / n).toFixed(1)}`).join(" ");
  const grid = [0.5 + range, 0.5, 0.5 - range]
    .map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="${v === 0.5 ? "#8b9187" : "#d8d0bf"}"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${Math.round(v * 100)}%</text>`)
    .join("");
  return `<div class="plot" id="plot" data-l="${L}" data-r="${R}" data-w="${W}" data-max="${max}">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${t.curveLabel(pct(last[1], last[0]))}">
      <polygon points="${band.join(" ")} ${back.join(" ")}" fill="#e3dccb" stroke="none"/>${grid}
      <polyline points="${line}" stroke="#2f5aa8" stroke-width="2" stroke-linejoin="round"/>
      <circle cx="${x(last[0])}" cy="${y(last[1] / last[0])}" r="4" fill="#2f5aa8" stroke="#f6f2e9" stroke-width="2"/>
      <line id="cross" y1="${T}" y2="${H - B}" stroke="#171c26" visibility="hidden"/>
      <text x="${L}" y="${H - 4}">0</text><text x="${W - R}" y="${H - 4}" text-anchor="end">${t.coinCount(max)}</text>
    </svg><div class="tip" id="tip" hidden></div></div>
    <p>${t.curveNote}</p>`;
}

/** 点数分布：六根柱，悬停或点按看次数 */
function pips(counts: number[]): string {
  const total = counts.reduce((a, b) => a + b, 0);
  const top = Math.max(...counts, 1);
  const mean = (counts.reduce((sum, c, i) => sum + c * (i + 1), 0) / total).toFixed(2);
  return `<h3>${t.pipsTitle}</h3><p>${t.pipsNote(total, mean)}</p>
    <div class="bars">${counts
      .map((c, i) => `<div title="${t.pipTip(i + 1, c)}"><span>${num(c)}</span><div class="track"><i style="height:${(c / top) * 100}%"></i></div>${dieIcon(i + 1)}<span>${pct(c, total)}</span></div>`)
      .join("")}</div>`;
}

const diceText = (r: TossRecord): string => {
  if (!r.dice?.length) return "—";
  const sum = r.dice.reduce((a, b) => a + b, 0);
  return t.diceCell(r.dice.length, sum);
};

export function renderStats(root: HTMLElement, stats: Stats, onReset: () => void): void {
  const d = stats.data;
  const rolled = d.pips.some((c) => c > 0);
  if (d.coins === 0 && !rolled) {
    root.innerHTML = `<p>${t.statsEmpty}</p>`;
    return;
  }
  const tails = d.coins - d.heads;
  const time = new Intl.DateTimeFormat(lang, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
  root.innerHTML = `
    <div class="keep" id="keep"><span>${t.saved}</span><button id="reset">${t.reset}</button></div>
    ${d.coins ? `<div class="split stats-split"><i class="h" style="flex-grow:${d.heads}"${d.heads ? "" : " data-zero"}></i><i class="t" style="flex-grow:${tails}"${tails ? "" : " data-zero"}></i></div>
    <dl class="figures">
      <div><dt><i style="background:var(--heads)"></i>${t.heads}</dt><dd>${num(d.heads)}<small>${pct(d.heads, d.coins)}</small></dd></div>
      <div><dt><i style="background:var(--tails)"></i>${t.tails}</dt><dd>${num(tails)}<small>${pct(tails, d.coins)}</small></dd></div>
      <div><dt>${t.tosses}</dt><dd>${num(d.tosses)}<small>${t.ofCoins(d.coins)}</small></dd></div>
      <div><dt>${t.streak}</dt><dd>${d.longest.length}<small>${d.longest.face ? t.heads : t.tails}</small></dd></div>
    </dl>` : ""}
    ${rolled ? pips(d.pips) : ""}
    ${d.curve.length > 1 ? `<h3>${t.curve}</h3>${curve(d.curve)}` : ""}
    <h3>${t.recent}</h3>
    <table><thead><tr><th>${t.time}</th><th>${t.heads}</th><th>${t.tails}</th><th>${t.diceHead}</th></tr></thead><tbody>
    ${d.history.slice(0, 30).map((r) => `<tr><td>${time.format(r.at)}</td><td>${r.count ? r.heads : "—"}</td><td>${r.count ? r.count - r.heads : "—"}</td><td>${diceText(r)}</td></tr>`).join("")}
    </tbody></table>`;

  const keep = root.querySelector<HTMLElement>("#keep")!;
  root.querySelector("#reset")!.addEventListener("click", () => {
    keep.classList.add("ask");
    keep.innerHTML = `<span>${t.resetAsk}</span><div><button id="keep-no">${t.keep}</button><button id="keep-yes" class="danger">${t.clear}</button></div>`;
    keep.querySelector("#keep-no")!.addEventListener("click", () => renderStats(root, stats, onReset));
    keep.querySelector("#keep-yes")!.addEventListener("click", () => {
      stats.reset();
      onReset();
      renderStats(root, stats, onReset);
    });
    keep.querySelector<HTMLButtonElement>("#keep-no")!.focus({ preventScroll: true });
  });

  const plot = root.querySelector<HTMLElement>("#plot");
  if (!plot) return;
  const tip = plot.querySelector<HTMLElement>("#tip")!;
  const cross = plot.querySelector<SVGLineElement>("#cross")!;
  const { l, r, w, max } = plot.dataset;
  const move = (e: PointerEvent): void => {
    const box = plot.getBoundingClientRect();
    const sx = ((e.clientX - box.left) / box.width) * Number(w);
    const n = ((sx - Number(l)) / (Number(w) - Number(l) - Number(r))) * Number(max);
    const p = d.curve.reduce((a, b) => (Math.abs(b[0] - n) < Math.abs(a[0] - n) ? b : a));
    const px = Number(l) + (p[0] / Number(max)) * (Number(w) - Number(l) - Number(r));
    cross.setAttribute("x1", String(px));
    cross.setAttribute("x2", String(px));
    cross.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.textContent = t.curveTip(p[0], pct(p[1], p[0]));
    tip.style.left = `${Math.min(box.width - 62, Math.max(62, (px / Number(w)) * box.width))}px`;
  };
  plot.addEventListener("pointerdown", move);
  plot.addEventListener("pointermove", move);
  plot.addEventListener("pointerleave", () => {
    tip.hidden = true;
    cross.setAttribute("visibility", "hidden");
  });
}

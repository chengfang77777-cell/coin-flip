import type { Stats } from "../stats.ts";
import { t } from "../i18n.ts";
import { dieIcon } from "./die.ts";

const $ = (id: string): HTMLElement => document.getElementById(id)!;

export function showTotal(stats: Stats): void {
  const { coins, heads, pips } = stats.data;
  const dice = pips.reduce((a, b) => a + b, 0);
  $("total").textContent = coins || !dice ? t.coinCount(coins) : t.diceCount(dice);
  $("total-ratio").textContent = coins ? `${t.heads} ${((heads / coins) * 100).toFixed(1)}%` : "";
}

function setHeadline(html: string, pop = true): void {
  const headline = $("headline");
  headline.hidden = false;
  headline.innerHTML = html;
  headline.classList.remove("pop", "three");
  if (pop) {
    void headline.offsetWidth;
    headline.classList.add("pop");
  }
}

function clear(): void {
  $("split").hidden = true;
  $("dice-line").hidden = true;
  $("headline").hidden = true;
}

/** 切换语言时按新语言重画当前内容 */
let redraw = (): void => undefined;
export const redrawResult = (): void => redraw();

/** text 每次重画都重新取值，所以传函数 */
export function quiet(text: () => string): void {
  redraw = (): void => {
    clear();
    setHeadline(`<span class="quiet">${text()}</span>`, false);
  };
  redraw();
}

function showCoins(faces: Uint8Array, compact: boolean): void {
  const heads = faces.reduce((a, b) => a + b, 0);
  const tails = faces.length - heads;
  if (faces.length === 1) {
    const name = heads ? t.heads : t.tails;
    setHeadline(compact ? `<span class="side${heads ? "" : " t"}"><b>${name}</b></span>` : `<span class="big">${name}</span>`);
    return;
  }
  setHeadline(`<span class="side">${t.heads}<b>${heads}</b></span><span class="side t">${t.tails}<b>${tails}</b></span>`);
  const split = $("split");
  split.hidden = compact;
  const [left, right] = split.children as unknown as [HTMLElement, HTMLElement];
  left.style.flexGrow = String(heads);
  right.style.flexGrow = String(tails);
  left.toggleAttribute("data-zero", heads === 0);
  right.toggleAttribute("data-zero", tails === 0);
}

/** 8 颗以内逐颗显示，更多时按点数归并 */
function showDice(dice: Uint8Array, solo: boolean): void {
  const line = $("dice-line");
  const sum = dice.reduce((a, b) => a + b, 0);
  const few = dice.length <= 8;
  const html = few
    ? [...dice].map(dieIcon).join("")
    : [1, 2, 3, 4, 5, 6].map((v) => `${dieIcon(v)}<span class="times">${dice.filter((d) => d === v).length}</span>`).join("");
  line.classList.toggle("solo", solo && dice.length <= 4);
  line.classList.toggle("many", !few);
  line.innerHTML = !few ? html : dice.length === 1 ? `${html}<b>${sum}</b>${t.points}` : `${html}<span class="sum">${t.sum}</span><b>${sum}</b>`;
  line.hidden = false;
  if (!few) {
    const total = `<span class="side plain">${t.diceSum}<b>${sum}</b></span>`;
    if (solo) setHeadline(total);
    else {
      $("headline").insertAdjacentHTML("beforeend", total);
      $("headline").classList.add("three");
    }
  }
}

export function showResult(faces: Uint8Array, dice: Uint8Array): void {
  redraw = (): void => {
    clear();
    if (faces.length) showCoins(faces, dice.length > 0);
    if (dice.length) showDice(dice, faces.length === 0);
  };
  redraw();
}

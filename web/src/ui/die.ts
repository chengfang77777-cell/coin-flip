import { t } from "../i18n.ts";

const SPOTS: Record<number, [number, number][]> = {
  1: [[12, 12]],
  2: [[7.5, 7.5], [16.5, 16.5]],
  3: [[7, 7], [12, 12], [17, 17]],
  4: [[7.5, 7.5], [16.5, 7.5], [7.5, 16.5], [16.5, 16.5]],
  5: [[7, 7], [17, 7], [12, 12], [7, 17], [17, 17]],
  6: [[7.5, 6.5], [16.5, 6.5], [7.5, 12], [16.5, 12], [7.5, 17.5], [16.5, 17.5]],
};

/** 骰子图标，配色与 3D 模型一致：一点和四点为红色 */
export function dieIcon(value: number): string {
  const fill = value === 1 || value === 4 ? "#b3261e" : "#171c26";
  const r = value === 1 ? 3.4 : 2;
  const spots = SPOTS[value].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}"/>`).join("");
  return `<svg class="die" viewBox="0 0 24 24" role="img" aria-label="${t.pip(value)}"><rect x="1" y="1" width="22" height="22" rx="5" fill="#fff" stroke="#cfc7b6" stroke-width="1"/>${spots}</svg>`;
}

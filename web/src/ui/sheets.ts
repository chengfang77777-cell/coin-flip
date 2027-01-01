/** 底部弹层：遮罩点击、下拉手势、返回键都能关闭 */
const scrim = document.getElementById("scrim") as HTMLDivElement;
let current: HTMLElement | undefined;
let opener: HTMLElement | undefined;
let onClose: (() => void) | undefined;

export function openSheet(id: string, closed?: () => void): void {
  closeSheet();
  current = document.getElementById(id)!;
  opener = document.activeElement as HTMLElement;
  onClose = closed;
  current.inert = false;
  current.classList.add("on");
  scrim.classList.add("on");
  for (const el of document.querySelectorAll<HTMLElement>(".panel, .top")) el.inert = true;
}

export function closeSheet(): boolean {
  if (!current) return false;
  current.classList.remove("on", "dragging");
  current.inert = true;
  scrim.classList.remove("on");
  for (const el of document.querySelectorAll<HTMLElement>(".panel, .top")) el.inert = false;
  current = undefined;
  opener?.focus({ preventScroll: true });
  const callback = onClose;
  onClose = undefined;
  callback?.();
  return true;
}

scrim.addEventListener("click", closeSheet);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeSheet();
});

for (const sheet of document.querySelectorAll<HTMLElement>(".sheet")) {
  for (const handle of sheet.querySelectorAll<HTMLElement>(".grip, h2")) {
    let y0 = 0;
    let t0 = 0;
    handle.addEventListener("pointerdown", (e) => {
      handle.setPointerCapture(e.pointerId);
      y0 = e.clientY;
      t0 = e.timeStamp;
      sheet.classList.add("dragging");
    });
    handle.addEventListener("pointermove", (e) => {
      if (handle.hasPointerCapture(e.pointerId)) sheet.style.setProperty("--drag", `${Math.max(0, e.clientY - y0)}px`);
    });
    const end = (e: PointerEvent): void => {
      if (!sheet.classList.contains("dragging")) return;
      sheet.classList.remove("dragging");
      const dy = e.clientY - y0;
      const speed = dy / Math.max(1, e.timeStamp - t0);
      if (e.type === "pointerup" && (dy > sheet.offsetHeight * 0.3 || (speed > 0.5 && dy > 24))) closeSheet();
      sheet.style.removeProperty("--drag");
    };
    handle.addEventListener("pointerup", end);
    handle.addEventListener("pointercancel", end);
  }
}

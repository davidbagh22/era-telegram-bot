const MAX_DEG = 7;
const CARD = 'button.era-card, .era-card[role="button"]';

/** A pressed card leans towards the finger like a real slab; CSS does the easing. */
export function installPressTilt(): void {
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  let card: HTMLElement | null = null;
  const release = () => {
    card?.removeAttribute("data-tilt");
    card = null;
  };
  document.addEventListener("pointerdown", (event) => {
    release();
    if (reduced?.matches || !(event.target instanceof Element)) return;
    const next = event.target.closest<HTMLElement>(CARD);
    if (!next || (next as HTMLButtonElement).disabled) return;
    const box = next.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width - 0.5;
    const y = (event.clientY - box.top) / box.height - 0.5;
    next.style.setProperty("--tilt-x", `${(-y * 2 * MAX_DEG).toFixed(1)}deg`);
    // Wide cards need less yaw for the same visible depth.
    next.style.setProperty("--tilt-y", `${(x * MAX_DEG).toFixed(1)}deg`);
    next.setAttribute("data-tilt", "");
    card = next;
  }, { passive: true });
  for (const type of ["pointerup", "pointercancel", "scroll"]) {
    window.addEventListener(type, release, { passive: true, capture: true });
  }
}

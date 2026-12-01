// Idle costs nothing (City V3 part 9, ADR-120). When no real event has arrived, nobody has
// touched the screen and nothing is flying, the City stops drawing frames. A hidden tab
// also stops polling. The next event, tap or key brings it back at once.
export const IDLE_MS = 20_000;

export interface Activity {
  now: number; lastInput: number; lastEvent: number; hidden: boolean;
  effects: number; cameraBusy: boolean; replaying: boolean; walking: boolean;
}

export function isIdle(a: Activity): boolean {
  if (a.hidden) return true;
  if (a.effects > 0 || a.cameraBusy || a.replaying || a.walking) return false;
  return a.now - Math.max(a.lastInput, a.lastEvent) > IDLE_MS;
}

let lastInput = typeof performance !== "undefined" ? performance.now() : 0;
const wake = new Set<() => void>();
export function touched(): void { lastInput = performance.now(); wake.forEach((f) => f()); }
export function lastTouch(): number { return lastInput; }
export function onWake(f: () => void): () => void { wake.add(f); return () => { wake.delete(f); }; }

if (typeof window !== "undefined") {
  for (const e of ["pointerdown", "pointermove", "wheel", "keydown", "touchstart"] as const) {
    window.addEventListener(e, touched, { passive: true });
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) touched(); });
}

/** Polling helper: skip a refresh while the tab is hidden (it refreshes on return). */
export function visible(): boolean {
  return typeof document === "undefined" || !document.hidden;
}

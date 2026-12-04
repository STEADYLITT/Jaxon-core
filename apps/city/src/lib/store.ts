import { create } from "zustand";

import { TICKER_KEEP, admit, effectsFor, isFirstSale, type Effect } from "./effects";
import { followTarget } from "./follow";
import type { CityEvent, Snapshot } from "./types";

export type Focus =
  | { kind: "building"; id: string }
  | { kind: "floor"; deptId: string; floorId: string }
  | { kind: "agent"; id: string; from?: Focus | null }
  | { kind: "jaxon" }
  | { kind: "ceo" }
  | { kind: "trace"; runId: string }
  | { kind: "factory" }
  | { kind: "venture"; id: string }
  | { kind: "board" }
  | { kind: "readiness" }
  | { kind: "livedata" }
  | { kind: "activity" }
  | { kind: "safety" }
  | { kind: "brain" }
  | { kind: "hood"; id: string }
  | { kind: "farm" }
  | { kind: "letter"; eventId: number }
  | { kind: "follow"; id: string }
  | { kind: "monitor"; id: string; from?: Focus | null }
  | { kind: "company"; id: string; chief?: string; agent?: string }
  | null;

/** The key a label belongs to ("b:<dept id>", "factory", "board", "v:<venture id>"). */
export function focusKey(f: Focus): string | null {
  if (!f) return null;
  if (f.kind === "building") return `b:${f.id}`;
  if (f.kind === "floor") return `b:${f.deptId}`;
  if (f.kind === "venture") return `v:${f.id}`;
  if (f.kind === "company") return `c:${f.id}`;
  if (f.kind === "factory" || f.kind === "board" || f.kind === "ceo") return f.kind;
  return null;
}

/** ADR-103: what the Jarvis core is doing, from real activity only. */
export type JarvisState = "idle" | "listening" | "thinking" | "speaking";
export interface Jarvis { open: boolean; state: JarvisState; level: number }

const PERF_KEY = "city-perf";
function defaultPerf(): boolean {
  try {
    const v = localStorage.getItem(PERF_KEY);
    if (v === "on" || v === "off") return v === "on";
  } catch { /* private mode */ }
  return typeof window !== "undefined" && (window.matchMedia?.("(pointer: coarse)").matches
    || window.innerWidth < 600);
}

export interface Replay {
  events: CityEvent[];
  index: number;       // last event applied
  playing: boolean;
  speed: number;       // event-time ms per real ms
  clock: number;       // replay time (ms since epoch)
  t0: number;          // window start (ms): the day's local midnight, or now - 24h
  t1: number;          // window end (ms)
  day: string | null;  // "YYYY-MM-DD" (local) or null for the last 24 hours
  skipQuiet: boolean;  // jump over gaps with no events (ADR-109)
}

/** ADR-159: the first real sale on screen (from a verified event only). */
export interface Celebration { eventId: number; amountCents: number; source: string; at: string | null }
const SEEN_KEY = "city-first-sale-seen";
const RECENT_MS = 24 * 3600_000;
function seen(id: number): boolean {
  try { return localStorage.getItem(SEEN_KEY) === String(id); } catch { return false; }
}
function markSeen(id: number) {
  try { localStorage.setItem(SEEN_KEY, String(id)); } catch { /* private mode */ }
}
function fromEvent(e: CityEvent): Celebration {
  const p = e.payload as Record<string, unknown>;
  return { eventId: e.id, amountCents: Number(p["amount_cents"] ?? 0), source: String(p["source"]),
    at: e.ts ?? null };
}

export interface CityState {
  celebrate: Celebration | null;
  dismissCelebrate(): void;
  replay: Replay | null;
  setReplay(r: Replay | null): void;
  shareToken: string | null;
  focus: Focus;
  setFocus(f: Focus): void;
  snapshot: Snapshot | null;
  lastEventId: number;
  ticker: CityEvent[];
  active: Effect[];
  queue: Effect[];
  pulseAt: number;
  pulses: number[]; // event times in the last minute, for the orb's glow
  revenueTicks: number;
  flown: number; // envelopes sent and walks started since the page opened (real events only)
  listView: boolean;
  hover: string | null; // ADR-073: the label of what's under the cursor shows
  setHover(k: string | null): void;
  jarvis: Jarvis;
  setJarvis(j: Partial<Jarvis>): void;
  perf: boolean; // ADR-103: performance mode (phones): lighter effects, SVG orb
  setPerf(on: boolean): void;
  followAt: [number, number, number] | null; // ADR-116: where the follow cam looks
  walk: boolean; // street-level walk mode (ADR-060)
  setWalk(on: boolean): void;
  nearDesk: string | null; // ADR-144: the agent whose desk you've walked up to
  setNearDesk(id: string | null): void;
  setSnapshot(s: Snapshot): void;
  onEvent(e: CityEvent, now?: number): void;
  step(now: number): void;
  replayEvent(e: CityEvent, now?: number): void;
  toggleList(): void;
}

export const useCity = create<CityState>((set, get) => ({
  celebrate: null,
  dismissCelebrate() {
    const c = get().celebrate;
    if (c) markSeen(c.eventId);
    set({ celebrate: null });
  },
  replay: null,
  setReplay(r) { set({ replay: r, active: [], queue: [] }); },
  shareToken: null,
  focus: null,
  setFocus(f) { set({ focus: f, followAt: null }); },
  snapshot: null,
  lastEventId: 0,
  ticker: [],
  active: [],
  queue: [],
  pulseAt: 0,
  pulses: [],
  revenueTicks: 0,
  flown: 0,
  hover: null,
  setHover(k) { if (get().hover !== k) set({ hover: k }); },
  jarvis: { open: false, state: "idle", level: 0 },
  setJarvis(j) { set((st) => ({ jarvis: { ...st.jarvis, ...j } })); },
  perf: defaultPerf(),
  setPerf(on) {
    try { localStorage.setItem(PERF_KEY, on ? "on" : "off"); } catch { /* private mode */ }
    set({ perf: on });
  },
  followAt: null,
  walk: false,
  // ADR-144: walking from inside a floor keeps you in that floor (walk up to a desk)
  setWalk(on) {
    const f = get().focus;
    const inside = f?.kind === "floor" ? f : f?.kind === "agent" && f.from?.kind === "floor" ? f.from : null;
    set({ walk: on, focus: on ? inside : f, nearDesk: null });
  },
  nearDesk: null,
  setNearDesk(id) { if (get().nearDesk !== id) set({ nearDesk: id }); },
  listView: false,
  setSnapshot(s) {
    // The stream cursor is set from the first snapshot only; after that only streamed
    // events move it, so no event between a refetch and the stream is ever skipped.
    const first = get().snapshot === null;
    set((st) => st.snapshot === null
      ? { snapshot: s, lastEventId: s.last_event_id, ticker: s.ticker.slice(0, TICKER_KEEP) }
      : { snapshot: s });
    // ADR-159: opened the City within a day of the first real sale and haven't seen it yet
    const fs = s.first_sale;
    if (first && fs && !s.client && !seen(fs.event_id) && fs.at
        && Date.now() - new Date(fs.at).getTime() < RECENT_MS) {
      set({ celebrate: { eventId: fs.event_id, amountCents: fs.amount_cents, source: fs.source,
        at: fs.at } });
    }
  },
  onEvent(e, now = performance.now()) {
    const st = get();
    if (st.ticker.some((t) => t.id === e.id)) return; // already shown
    const fx = st.snapshot ? effectsFor(e, st.snapshot, now) : [];
    const f = st.focus;
    const at = f?.kind === "follow" && st.snapshot ? followTarget(st.snapshot, f.id, e) : null;
    if (at) set({ followAt: at });
    set({
      lastEventId: Math.max(st.lastEventId, e.id),
      ticker: [e, ...st.ticker.filter((t) => t.id !== e.id)].slice(0, TICKER_KEEP),
      queue: [...st.queue, ...fx],
      pulseAt: now,
      pulses: [...st.pulses.filter((t) => now - t < 60_000), now],
      revenueTicks: st.revenueTicks + (e.type === "revenue.recorded" ? 1 : 0),
      flown: st.flown + fx.filter((x) => x.kind === "envelope" || x.kind === "walker").length,
      ...(isFirstSale(e) && !st.snapshot?.client ? { celebrate: fromEvent(e) } : {}),
    });
  },
  step(now) {
    const st = get();
    if (!st.queue.length && !st.active.length) return;
    const next = admit(st.active, st.queue, now);
    const same = next.queue.length === st.queue.length && next.active.length === st.active.length &&
      next.active.every((e, i) => e === st.active[i]);
    if (!same) set(next);
  },
  replayEvent(e, now = performance.now()) {
    // Replay only animates: the live stream cursor and ticker are left alone.
    const st = get();
    const fx = st.snapshot ? effectsFor(e, st.snapshot, now) : [];
    set({ queue: [...st.queue, ...fx], pulseAt: now,
      pulses: [...st.pulses.filter((t) => now - t < 60_000), now],
      ...(isFirstSale(e) ? { celebrate: fromEvent(e) } : {}) }); // replays show it again
  },
  toggleList() { set((st) => ({ listView: !st.listView })); },
}));

/** ADR-144: you've walked up to a desk; open that agent's screen (its real feed). */
export function lookAtDesk(): boolean {
  const st = useCity.getState();
  const f = st.focus;
  const fl = f?.kind === "floor" ? f : f?.kind === "agent" && f.from?.kind === "floor" ? f.from : null;
  if (!st.walk || !st.nearDesk || !fl || st.shareToken) return false;
  st.setFocus({ kind: "agent", id: st.nearDesk, from: fl });
  return true;
}

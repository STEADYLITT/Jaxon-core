// Replay: rebuild each agent's status at any moment of any day from real events.
import type { AgentStatus, CityEvent } from "./types";

const STATUS_OF: Record<string, AgentStatus> = {
  "task.started": "working", "task.completed": "done", "task.failed": "failed",
  "approval.requested": "waiting", "agent.paused": "paused", "agent.resumed": "idle",
  "agent.killed": "killed", "agent.offline": "offline",
};

export interface PastStatus { status: AgentStatus; at: string }

/** Agent statuses (and when each began) after applying events[0..upto], in order. */
export function statusesAt(events: CityEvent[], upto: number): Map<string, PastStatus> {
  const out = new Map<string, PastStatus>();
  for (let i = 0; i <= upto && i < events.length; i++) {
    const e = events[i]!;
    if (!e.agent_id) continue;
    if (e.type === "agent.heartbeat" && e.payload["back_online"]) {
      out.set(e.agent_id, { status: "idle", at: e.ts }); continue;
    }
    const st = STATUS_OF[e.type];
    if (st) out.set(e.agent_id, { status: st, at: e.ts });
  }
  return out;
}

/** Index of the last event at or before time t (ms), or -1. */
export function indexAt(events: CityEvent[], t: number): number {
  let lo = 0, hi = events.length - 1, ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (Date.parse(events[mid]!.ts) <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

const DAY = 24 * 3600 * 1000;
/** Replay speeds (ADR-109): event-time ms per real ms. */
export const SPEEDS = [1, 4, 16, 60];

/** A timestamp's local calendar day as "YYYY-MM-DD". */
export function localDay(t: number): string {
  const d = new Date(t);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** [start, end) of a local calendar day (never past now), or the last 24 hours (day null). */
export function windowFor(day: string | null, now = Date.now()): [number, number] {
  if (!day) return [now - DAY, now];
  const [y, m, d] = day.split("-").map(Number);
  const start = new Date(y!, (m ?? 1) - 1, d ?? 1).getTime();
  return [start, Math.min(start + DAY, now)];
}

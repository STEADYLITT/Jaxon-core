// Turns a real event into what the City draws. No event, no animation.
import { BUILDING_W, CEO_TOP, TOWER_W, anchor, buildingPos, extraLots, factoryPos, facing,
  roof, type Vec3 } from "./layout";
import { streetPath } from "./walk";
import type { CityEvent, Snapshot } from "./types";

export const MAX_ENVELOPES = 60;
export const ENVELOPE_MS = 2600;
export const BEAM_MS = 2200;
export const WALK_MS = 7000; // ADR-130: a walk across town
/** `?fxslow` stretches every effect 8x so a slow screenshot renderer can capture it.
 *  Effects still come only from real events; only their speed changes. */
const SLOW = typeof location !== "undefined" && new URLSearchParams(location.search).has("fxslow")
  ? 8 : 1;
export const envelopeMs = () => ENVELOPE_MS * SLOW;
export const beamMs = () => BEAM_MS * SLOW;
export const walkMs = () => WALK_MS * SLOW;
export const slowFactor = () => SLOW;

export const ENVELOPE_COLOR: Record<string, string> = {
  command: "#00e5ff", task: "#ff3df2", report: "#39ff88", failed: "#ff3355",
  approval: "#ff2244", decision: "#ffd166", hire: "#f0b040",
};

export interface Envelope {
  kind: "envelope"; eventId: number; from: Vec3; to: Vec3; color: string;
  sealed: boolean; start: number; label: string; runId?: string | null;
}
export interface Beam { kind: "beam"; eventId: number; at: Vec3; color: string; start: number }
/** ADR-121: a shockwave ring on the ground where a real decision or join landed. */
export interface Ring { kind: "ring"; eventId: number; at: Vec3; color: string; start: number }
/** ADR-130: an agent walking the streets (a real hire: Factory -> its building's door). */
export interface Walker {
  kind: "walker"; eventId: number; agentId: string; name: string; path: Vec3[];
  color: string; start: number;
  /** ADR-220: what a courier carries: a memo (work, a question) or a medal (work done). */
  carry?: "memo" | "medal";
}
export type Effect = Envelope | Beam | Ring | Walker;
export const lifeMs = (e: Effect) =>
  e.kind === "envelope" ? envelopeMs() : e.kind === "walker" ? walkMs() : beamMs();
export const RING_COLOR = { approved: "#39ff88", rejected: "#8a97ab", joined: "#ffd166" } as const;

/** ADR-159: only a provider-verified sale (with its reference) that the server marked as
 *  the workspace's first can set off the first-sale celebration. Never a TEST sale. */
export const VERIFIED_SALE = ["whop", "shopify", "stripe"];
export function isFirstSale(ev: CityEvent): boolean {
  const p = ev.payload as Record<string, unknown>;
  return ev.type === "revenue.recorded" && p["first_sale"] === true
    && VERIFIED_SALE.includes(String(p["source"])) && typeof p["reference"] === "string"
    && (p["reference"] as string).length > 0;
}

// --- ADR-220: the City feels alive, from real events only ------------------------------
/** At most this many couriers walk at once (phones and reduced motion: fewer, or none). */
export const MAX_WALKERS = 10;
export const MAX_WALKERS_LOW = 4;
let walkerCap = MAX_WALKERS;
export function setWalkerCap(n: number): void { walkerCap = Math.max(0, n); }
export const walkerLimit = () => walkerCap;
/** Jackson's tower stands at the plaza's centre; couriers use its front door. */
export const TOWER_DOOR: Vec3 = [0, 0, TOWER_W / 2 + 1.2];
export const COURIER_COLOR = { memo: "#00e5ff", medal: "#39ff88", failed: "#ff3355",
  approval: "#ff2244", runner: "#ffd166" } as const;

function doorOf(s: Snapshot, depId: string | null | undefined): Vec3 | null {
  const dep = s.departments.find((d) => d.id === depId);
  if (!dep) return null;
  const [bx, , bz] = buildingPos(dep, s.departments.length);
  const r = facing(dep, s.departments.length);
  return [bx + Math.sin(r) * (BUILDING_W / 2 + 0.8), 0, bz + Math.cos(r) * (BUILDING_W / 2 + 0.8)];
}

/** Which building a real event belongs to: its own department, or its agent's. */
function deptOf(ev: CityEvent, s: Snapshot): string | null {
  for (const e of [ev.to, ev.from]) if (e?.kind === "department") return e.id;
  return s.agents.find((a) => a.id === ev.agent_id)?.department_id ?? null;
}

/** A real event in a building sends its agent across the street to Jackson's tower with a
 *  memo (started, failed, a question for Steady) or a medal (done). Steady's yes sends a
 *  runner from the tower to the building that will do the work. No event, no walk. */
export function couriers(ev: CityEvent, s: Snapshot, now: number): Walker[] {
  const toTower: Record<string, { carry: "memo" | "medal"; color: string }> = {
    "task.started": { carry: "memo", color: COURIER_COLOR.memo },
    "task.completed": { carry: "medal", color: COURIER_COLOR.medal },
    "task.failed": { carry: "memo", color: COURIER_COLOR.failed },
    "approval.requested": { carry: "memo", color: COURIER_COLOR.approval },
  };
  const agent = s.agents.find((a) => a.id === ev.agent_id);
  const door = doorOf(s, deptOf(ev, s));
  if (!door) return [];
  const t = toTower[ev.type];
  if (t && ev.agent_id) {
    return [{ kind: "walker", eventId: ev.id, agentId: ev.agent_id, name: agent?.name ?? "agent",
      path: streetPath(door, TOWER_DOOR), color: t.color, start: now, carry: t.carry }];
  }
  if (ev.type === "approval.decided"
      && (ev.payload as Record<string, unknown>)["decision"] === "approved") {
    return [{ kind: "walker", eventId: ev.id, agentId: `runner-${ev.id}`, name: "Jackson's runner",
      path: streetPath(TOWER_DOOR, door), color: COURIER_COLOR.runner, start: now, carry: "memo" }];
  }
  return [];
}

export function effectsFor(ev: CityEvent, s: Snapshot, now: number): Effect[] {
  const env = (style: string, sealed = false): Envelope | null => {
    const from = anchor(s, ev.from?.kind, ev.from?.id, ev.agent_id);
    const to = anchor(s, ev.to?.kind, ev.to?.id, ev.agent_id);
    if (!from || !to) return null;
    return { kind: "envelope", eventId: ev.id, from, to, color: ENVELOPE_COLOR[style] ?? "#fff",
      sealed, start: now, label: ev.type, runId: ev.run_id };
  };
  const agent = s.agents.find((a) => a.id === ev.agent_id);
  // Beams rise from a department's roof; Jaxon's own tasks show as the orb's pulse.
  const beamAt = agent?.department_id ? roof(s, agent.department_id) : null;
  const beam = (color: string): Beam | null =>
    beamAt ? { kind: "beam", eventId: ev.id, at: beamAt, color, start: now } : null;
  const out: (Effect | null)[] = [];
  switch (ev.type) {
    case "command.issued": out.push(env("command")); break;
    case "task.created": out.push(env("task")); break;
    case "task.completed":
      out.push(env("report"));
      out.push(beam("#39ff88"));
      break;
    case "task.failed":
      out.push(env("failed"));
      out.push(beam("#ff3355"));
      break;
    case "approval.requested": out.push(env("approval", true)); break;
    case "alert.raised": out.push(env("approval", true)); break; // a red letter to Steady
    case "approval.decided": {
      out.push(env("decision"));
      const ok = (ev.payload as Record<string, unknown>)["decision"] === "approved";
      out.push({ kind: "ring", eventId: ev.id, at: [0, 0.4, 0], start: now,
        color: ok ? RING_COLOR.approved : RING_COLOR.rejected });
      break;
    }
    case "member.joined": // a real new member: a gold ring round the plaza
      out.push({ kind: "ring", eventId: ev.id, at: [0, 0.4, 0], color: RING_COLOR.joined, start: now });
      break;
    case "agent.hired": { // ADR-130: the new agent walks from the Factory to its building
      const p = ev.payload as Record<string, unknown>;
      const dep = s.departments.find((d) => d.id === (ev.to?.kind === "department" ? ev.to.id
        : agent?.department_id));
      if (dep && ev.agent_id) {
        const [fx, , fz] = factoryPos(s.departments.length, extraLots(s));
        const [bx, , bz] = buildingPos(dep, s.departments.length);
        const r = facing(dep, s.departments.length);
        const door: Vec3 = [bx + Math.sin(r) * (BUILDING_W / 2 + 0.8), 0,
          bz + Math.cos(r) * (BUILDING_W / 2 + 0.8)];
        out.push({ kind: "walker", eventId: ev.id, agentId: ev.agent_id,
          name: typeof p["name"] === "string" ? p["name"] : "new agent",
          path: streetPath([fx, 0, fz + 6], door), color: ENVELOPE_COLOR.hire!, start: now });
      } else out.push(env("hire"));
      break;
    }
    case "command.routed": out.push(env("command", true)); break; // ADR-130: the sealed letter
    case "revenue.recorded":
      out.push({ kind: "beam", eventId: ev.id, at: CEO_TOP, color: "#ffd166", start: now });
      if (isFirstSale(ev)) // ADR-159: the first real sale also rings the plaza in gold
        out.push({ kind: "ring", eventId: ev.id, at: [0, 0.4, 0], color: RING_COLOR.joined, start: now });
      break;
    case "sale.rehearsal": // ADR-152: a TEST sale: a grey beam, never counted as revenue
      out.push({ kind: "beam", eventId: ev.id, at: CEO_TOP, color: "#c8d2e1", start: now });
      break;
    default: break; // logs, tool calls, heartbeats: the orb pulses, nothing flies
  }
  if (walkerCap > 0) out.push(...couriers(ev, s, now)); // ADR-220
  return out.filter((e): e is Effect => e !== null);
}

/** At most MAX_ENVELOPES fly at once; the rest wait their turn (FIFO). */
export function admit(active: Effect[], queue: Effect[], now: number): { active: Effect[]; queue: Effect[] } {
  const alive = active.filter((e) => now - e.start < lifeMs(e));
  if (alive.length === active.length && !queue.length) return { active, queue };
  const q = [...queue];
  let flying = alive.filter((e) => e.kind === "envelope").length;
  const walking = new Set(alive.flatMap((e) => (e.kind === "walker" ? [e.agentId] : [])));
  while (q.length && (q[0]!.kind !== "envelope" || flying < MAX_ENVELOPES)) {
    const e = q.shift()!;
    if (e.kind === "envelope") flying += 1;
    if (e.kind === "walker") { // ADR-220: capped; one walk per agent at a time; a walk
      // that can't start now is dropped (its event still shows as a letter and a line)
      if (walking.size >= walkerCap || walking.has(e.agentId)) continue;
      walking.add(e.agentId);
    }
    alive.push({ ...e, start: now });
  }
  return { active: alive, queue: q };
}

export function describe(ev: CityEvent): string {
  const p = ev.payload as Record<string, unknown>;
  const t = (k: string) => (typeof p[k] === "string" ? (p[k] as string) : "");
  switch (ev.type) {
    case "command.issued": return `Steady → Jaxon: ${t("text")}`;
    case "command.routed": return `Jaxon → ${t("agent")}: ${t("reason")}`;
    case "task.created": return `Task: ${t("title")}`;
    case "task.started": return `Started: ${t("title")}`;
    case "task.completed": return `Done: ${t("title")}`;
    case "task.failed": return `Failed: ${t("title")} — ${t("error")}`;
    case "approval.requested": return `Needs approval: ${headline(t("question") || t("title"))}`;
    case "approval.decided": return `Steady ${t("decision")} an approval`;
    case "tool.called": return `Tool: ${t("tool")}${p["model"] ? ` (${t("model")})` : ""}`;
    case "agent.log": return t("line");
    case "cost.recorded": return `Cost $${Number(p["usd"] ?? 0).toFixed(4)}`;
    case "revenue.recorded": return (isFirstSale(ev) ? "FIRST REAL SALE " : "") +
      `Revenue $${(Number(p["amount_cents"] ?? 0) / 100).toFixed(2)}` +
      (p["source"] === "whop" ? " (Whop)" : "");
    case "test.stopped": return `Stopped by the stop rule: ${t("name")}`;
    case "sale.rehearsal": return `TEST sale $${(Number(p["amount_cents"] ?? 0) / 100).toFixed(2)} (rehearsal, not real)`;
    case "member.joined": return `New member: ${t("name") || "someone"}${p["product"] ? ` → ${t("product")}` : ""}`;
    case "agent.offline": return "Agent went offline";
    case "agent.hired": return `New agent: ${t("name")}${p["floor"] ? ` → ${t("floor")}` : ""}` +
      (p["desk"] ? `, desk ${String(p["desk"])}` : "");
    case "alert.raised": return `⚠ ${t("message")}`;
    case "agent.paused": return p["reason"] ? `Paused by the ${t("reason")}` : "Agent paused";
    case "agent.resumed": return "Agent resumed";
    case "agent.killed": return `Agent killed (${t("stopped")})`;
    case "agent.heartbeat": return p["back_online"] ? "Agent back online" : `Working: ${t("task")}`;
    default: return ev.type;
  }
}

/** One ticker line. When the worker stops, every agent reports "offline" at once; dozens of
 *  identical lines would push every real event off the ring road. Runs of the same
 *  status event collapse into one line with a count (each still a real event). */
export type TickerItem = { e: CityEvent; n: number };

function groupKey(e: CityEvent): string | null {
  if (e.type === "agent.offline") return "offline";
  if (e.type === "agent.heartbeat" && e.payload["back_online"]) return "back";
  return null;
}

export function collapse(events: CityEvent[], max = 20): TickerItem[] {
  const out: TickerItem[] = [];
  for (const e of events) {
    const k = groupKey(e);
    const last = out[out.length - 1];
    if (k && last && groupKey(last.e) === k) last.n += 1;
    else {
      if (out.length === max) break;
      out.push({ e, n: 1 });
    }
  }
  return out;
}

export function describeItem(it: TickerItem): string {
  if (it.n > 1 && groupKey(it.e) === "offline") return `${it.n} agents went offline`;
  if (it.n > 1 && groupKey(it.e) === "back") return `${it.n} agents back online`;
  return describe(it.e);
}

/** How many raw events the live ticker keeps, so a burst of status events can't evict real
 *  work before it is collapsed for display. */
export const TICKER_KEEP = 150;


/** ADR-173: one short line of an approval's text (its first line), for lists and the
 * ticker. The whole text stays in the inbox, where Steady approves it. */
export function headline(text: string, max = 140): string {
  const first = (text.split("\n").find((l) => l.trim()) ?? "").trim();
  const more = first.length > max || text.trim() !== first;
  const cut = first.length > max ? first.slice(0, max - 1).trimEnd() : first;
  return more ? `${cut}…` : cut;
}

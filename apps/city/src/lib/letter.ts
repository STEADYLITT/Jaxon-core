// The mail letter (City V3 part 4, ADR-115): an envelope opened. Every field is read from
// the real event; nothing is written in. Ids, keys and tokens are never shown.
import { describe } from "./effects";
import type { CityEvent, Snapshot } from "./types";

export interface Letter {
  from: string; to: string; when: string; subject: string;
  lines: [string, string][]; runId: string | null; approval: boolean; sealed: boolean;
}

const HIDE = /(^|_)(id|ids|key|token|secret|hash|sha|url_signed)$/i;
const LABEL: Record<string, string> = {
  text: "Message", title: "Task", error: "Error", question: "Question", reason: "Why",
  decision: "Decision", amount_cents: "Amount", tool: "Tool", model: "Model", line: "Log",
  message: "Message", source: "Source", product: "Product", name: "Name", usd: "Cost",
};

function who(s: Snapshot | null, ep: CityEvent["from"], agentId: string | null): string {
  if (!ep) return agentId ? s?.agents.find((a) => a.id === agentId)?.name ?? "an agent" : "Jackson";
  const k = ep.kind;
  if (k === "steady" || k === "ceo") return "Steady";
  if (k === "jaxon") return "Jaxon";
  if (k === "agent") return s?.agents.find((a) => a.id === ep.id)?.name ?? "an agent";
  if (k === "department") return s?.departments.find((d) => d.id === ep.id)?.name ?? "a department";
  if (k === "factory") return "Agent Factory";
  return k.replace(/_/g, " ");
}

const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i;

function shown(v: unknown): boolean {
  if (v === null || v === undefined || v === "") return false;
  if (typeof v === "string" && UUID.test(v)) return false; // an id is not a message
  if (Array.isArray(v)) return v.length > 0 && v.every((x) => typeof x !== "object");
  return typeof v !== "object";
}

function fmt(k: string, v: unknown): string {
  if (k === "amount_cents" && typeof v === "number") return `$${(v / 100).toFixed(2)}`;
  if (k === "usd" && typeof v === "number") return `$${v.toFixed(4)}`;
  if (Array.isArray(v)) return v.join(", ");
  return String(v);
}

export function letterOf(ev: CityEvent, s: Snapshot | null): Letter {
  const p = (ev.payload ?? {}) as Record<string, unknown>;
  const lines = Object.entries(p)
    .filter(([k, v]) => !HIDE.test(k) && shown(v))
    .slice(0, 10)
    .map(([k, v]) => [LABEL[k] ?? k.replace(/_/g, " "), fmt(k, v).slice(0, 600)] as [string, string]);
  return {
    from: who(s, ev.from, ev.agent_id), to: who(s, ev.to, null),
    when: new Date(ev.ts).toLocaleString(), subject: describe(ev),
    lines, runId: ev.run_id, approval: ev.type === "approval.requested",
    sealed: ev.type === "approval.requested" || ev.type === "alert.raised",
  };
}

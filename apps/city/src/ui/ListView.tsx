import { useState } from "react";

import { collapse, describeItem, headline } from "../lib/effects";
import { windowState } from "../lib/layout";
import { HOODS, hoodOf } from "../lib/nav";
import { useCity } from "../lib/store";
import type { Agent, Snapshot } from "../lib/types";

const LABEL: Record<string, string> = {
  working: "working", just_done: "just finished", done: "done", waiting: "waiting for approval",
  failed: "failed", offline: "offline", paused: "paused", killed: "killed", idle: "idle",
};

export type ListFilter = "all" | "working" | "waiting" | "failed";
const FILTERS: [ListFilter, string][] = [["all", "All"], ["working", "Working"],
  ["waiting", "Waiting on you"], ["failed", "Failed"]];

/** Does this agent belong in the list under the chosen filter and search? */
export function keep(a: Agent, f: ListFilter, q: string, now = Date.now()): boolean {
  const st = windowState(a, now);
  if (f === "working" && st !== "working") return false;
  if (f === "waiting" && st !== "waiting") return false;
  if (f === "failed" && st !== "failed") return false;
  const t = q.trim().toLowerCase();
  return !t || a.name.toLowerCase().includes(t) || (a.current_task?.title ?? "").toLowerCase().includes(t);
}

/** "3 working · 1 waiting on you" for a department's agents (real statuses only). */
export function counts(agents: Agent[], now = Date.now()): string {
  const by = (s: string) => agents.filter((a) => windowState(a, now) === s).length;
  const parts = [`${agents.length} agent${agents.length === 1 ? "" : "s"}`];
  if (by("working")) parts.push(`${by("working")} working`);
  if (by("waiting")) parts.push(`${by("waiting")} waiting on you`);
  if (by("failed")) parts.push(`${by("failed")} failed`);
  return parts.join(" · ");
}

function agentsOf(s: Snapshot, deptId: string): Agent[] {
  return s.agents.filter((a) => a.department_id === deptId);
}

/** The same live data as the 3D city, as a list: phones, no WebGL, or by choice (ADR-119). */
export function ListView() {
  const s = useCity((st) => st.snapshot);
  const setFocus = useCity((st) => st.setFocus);
  const ticker = useCity((st) => st.ticker);
  const listView = useCity((st) => st.listView);
  const toggle = useCity((st) => st.toggleList);
  const [filter, setFilter] = useState<ListFilter>("all");
  const [q, setQ] = useState("");
  if (!s) return null;
  const now = Date.now();
  const n = s.departments.length;
  const jaxon = s.agents.filter((a) => !a.department_id && keep(a, filter, q, now));
  const showIn = (f: Parameters<typeof setFocus>[0]) => { if (listView) toggle(); setFocus(f); };
  const meetings = s.meetings ?? [];
  const name = (id: string) => s.agents.find((a) => a.id === id)?.name ?? "an agent";
  return (
    <main className="list" aria-label="City as a list">
      <div className="list-tools">
        <div className="chips" role="group" aria-label="Filter agents">
          {FILTERS.map(([k, label]) => (
            <button key={k} type="button" className={`chip${filter === k ? " on" : ""}`} data-filter={k}
              aria-pressed={filter === k} onClick={() => setFilter(k)}>{label}</button>
          ))}
        </div>
        <input type="search" placeholder="Find an agent or task" value={q} aria-label="Find an agent or task"
          onChange={(e) => setQ(e.target.value)} />
      </div>
      <section>
        <h2>Steady's inbox <button className="link" id="open-inbox" onClick={() => setFocus({ kind: "ceo" })}>open</button></h2>
        {s.inbox.approvals.length === 0 ? <p className="muted">Nothing waiting for you.</p> : (
          <ul>{s.inbox.approvals.map((a) => (
            <li key={a.id} className="sealed">{headline(a.question)}{a.amount_cents ? ` ($${(a.amount_cents / 100).toFixed(2)})` : ""}</li>
          ))}</ul>
        )}
      </section>
      {meetings.length > 0 && (
        <section className="list-meetings">
          <h2>Meetings now</h2>
          <ul>{meetings.map((m) => (
            <li key={m.run_id} data-meeting-row={m.run_id}>
              <button className="link" onClick={() => setFocus({ kind: "trace", runId: m.run_id })}>{m.topic}</button>
              <small> · {m.agents.map(name).join(", ")}</small>
            </li>
          ))}</ul>
        </section>
      )}
      <section>
        <h2>Jaxon <button className="link" onClick={() => setFocus({ kind: "jaxon" })}>routing</button></h2>
        <p className="muted">{s.jaxon.events_per_minute} events/min</p>
        <ul>{jaxon.map((a) => <li key={a.id} data-state={windowState(a, now)}>{a.name} · {LABEL[windowState(a, now)]}</li>)}</ul>
      </section>
      {HOODS.map((h) => {
        const depts = s.departments.filter((d) => hoodOf(d, n).id === h.id && (filter === "all" && !q
          || agentsOf(s, d.id).some((a) => keep(a, filter, q, now))));
        if (!depts.length) return null;
        return (
          <section key={h.id} className="hood-group" data-hood-list={h.id}>
            <h2 className="hood-h" style={{ color: h.color }}>{h.name}
              <button className="link" onClick={() => showIn({ kind: "hood", id: h.id })}>show in City</button></h2>
            {depts.map((d) => {
              const all = agentsOf(s, d.id);
              const shown = all.filter((a) => keep(a, filter, q, now));
              if (filter !== "all" || q) { if (!shown.length) return null; }
              const busy = all.some((a) => ["working", "waiting", "failed"].includes(windowState(a, now)));
              return (
                <details key={d.id} className="dept-row" open={busy || filter !== "all" || !!q} data-dept={d.key}>
                  <summary>
                    <span className="dname" style={{ color: d.color }}>{d.name}{d.staffed ? "" : " — not staffed"}</span>
                    <small>{counts(all, now)}</small>
                  </summary>
                  {d.floors.filter((f) => f.agents.length).map((f) => {
                    const people = f.agents.map((id) => s.agents.find((a) => a.id === id))
                      .filter((a): a is Agent => !!a && keep(a, filter, q, now));
                    if (!people.length) return null;
                    return (
                      <div key={f.id}>
                        <h3>{f.name}</h3>
                        <ul>{people.map((a) => (
                          <li key={a.id} data-state={windowState(a, now)}>
                            <span className="dot" /><button className="link agent-link" data-agent={a.id}
                              onClick={() => setFocus({ kind: "agent", id: a.id })}>{a.name}</button> · {LABEL[windowState(a, now)]}
                            {a.current_task ? ` — ${a.current_task.title}` : ""}
                          </li>
                        ))}</ul>
                      </div>
                    );
                  })}
                  <button className="link show-in" onClick={() => showIn({ kind: "building", id: d.id })}>Show in City →</button>
                </details>
              );
            })}
          </section>
        );
      })}
      <section>
        <h2>Live feed</h2>
        <ol className="feed">{collapse(ticker).map((it) => <li key={it.e.id}>{describeItem(it)}</li>)}</ol>
      </section>
    </main>
  );
}

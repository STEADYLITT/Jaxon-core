// Side panels: a building's floors, one agent (with real controls), Jaxon's routing brain,
// and Steady's inbox in the CEO tower. Everything is fetched from the API; buttons call the
// real endpoints and the panel refreshes from the database afterwards.
import { useEffect, useMemo, useState } from "react";

import { api, post } from "../lib/api";
import { describe } from "../lib/effects";
import { visible } from "../lib/idle";
import { windowState } from "../lib/layout";
import { SecondBrain } from "./SecondBrain";
import { letterOf } from "../lib/letter";
import { ask } from "../lib/ask";
import { useCity, type Focus } from "../lib/store";
import type { DraftAgent,
  AgentDesk, AgentDetail, BoardIdea, CityEvent, CompanyToday, CompanyView, CourseSummary, Fix, JaxonView,
  LineView,
  Readiness, TraceView,
} from "../lib/types";

const money = (c: number) => `$${(c / 100).toFixed(2)}`;
const STATE: Record<string, string> = {
  working: "working", just_done: "just finished", done: "done", waiting: "waiting for approval",
  failed: "failed", offline: "offline", paused: "paused", killed: "killed", idle: "idle",
};

function useEvery<T>(load: () => Promise<T>, deps: unknown[], ms = 2500): [T | null, () => void] {
  const [data, setData] = useState<T | null>(null);
  const lastEvent = useCity((st) => st.lastEventId);
  const reload = () => { if (visible()) load().then(setData).catch(() => undefined); };
  useEffect(() => {
    reload();
    const t = window.setInterval(reload, ms);
    return () => window.clearInterval(t);
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { reload(); }, [lastEvent]); // eslint-disable-line react-hooks/exhaustive-deps
  return [data, reload];
}

function Shell({ title, onClose, children, label }: {
  title: string; onClose: () => void; children: React.ReactNode; label: string;
}) {
  return (
    <aside className="panel-side" aria-label={label} data-panel={label}>
      <header>
        <h2>{title}</h2>
        <button className="close" onClick={onClose} aria-label="Close">×</button>
      </header>
      <div className="panel-body">{children}</div>
    </aside>
  );
}

function fmtKpi(k: LineView["kpis"][number]): string {
  if (k.value === null) return `not measured: ${k.note ?? "no data source yet"}`;
  if (k.unit === "USD") return `$${k.value.toFixed(2)}`;
  return k.unit ? `${k.value} ${k.unit}` : String(k.value);
}

/** The business line behind a building: real KPIs, connectors, agents, playbook, launch. */
function LineDetail({ lineKey }: { lineKey: string }) {
  const [v] = useEvery(() => api<LineView>(`/lines/${lineKey}`), [lineKey], 10_000);
  if (!v) return <p className="muted">Loading the line...</p>;
  return (
    <div className="line-detail" data-line={v.key}>
      <p>{v.summary}</p>
      {v.businesses.length > 0 && <p className="muted">Business: {v.businesses.map((b) => b.name).join(", ")}</p>}
      <h3>KPIs (real data only)</h3>
      <dl className="kpis">{v.kpis.map((k) => (
        <div key={k.name} data-measured={k.value !== null}><dt>{k.name}</dt><dd>{fmtKpi(k)}</dd></div>
      ))}</dl>
      <h3>Connections</h3>
      <ul className="conn">{v.connectors.map((c) => (
        <li key={c.id}><span className={`badge ${c.mode.toLowerCase()}`}>{c.mode}</span> {c.name}
          {c.missing.length > 0 && <span className="muted"> (needs {c.missing.join(" + ")})</span>}</li>
      ))}</ul>
      {v.proposed_agents.length > 0 && (<>
        <h3>Proposed agents (waiting for your approval)</h3>
        <ul className="proposed">{v.proposed_agents.map((p) => <li key={p.id}><strong>{p.name}</strong>: {p.role}</li>)}</ul>
      </>)}
      <h3>Playbook v{v.playbook.version}</h3>
      <ol>{(v.playbook.steps ?? []).map((x, i) => <li key={i}>{x}</li>)}</ol>
      <ul className="rules">{(v.playbook.rules ?? []).map((x, i) => <li key={i}>{x}</li>)}</ul>
      <h3>Budget</h3>
      <p>${v.budget.spent_this_month_usd.toFixed(2)} spent this month of ${(v.budget.monthly_cents / 100).toFixed(2)}</p>
      <h3>Launches</h3>
      <p className="muted">{v.launch.how}</p>
      <p>{v.launch.active} active</p>
      {v.key === "courses" && <CourseList />}
    </div>
  );
}

function fmtPrice(p: string | null): string {
  return p ? "$" + p : "not set";
}

/** Course Factory builds (ADR-040): what was drafted, whether its pages passed their checks,
 *  and the launch waiting for Steady's approval. */
function CourseList() {
  const [list] = useEvery(() => api<CourseSummary[]>("/courses"), [], 10_000);
  if (!list) return null;
  return (
    <div className="courses">
      <h3>Courses built</h3>
      {list.length === 0 && <p className="muted">None yet. Try: "AI trading course is trending, build it".</p>}
      <ul>{list.map((c) => (
        <li key={c.id} data-course={c.id}>
          <strong>{c.title}</strong>{c.mode === "mock" && <span className="badge mock"> MOCK</span>}
          <br /><span className="muted">{c.modules} modules · {c.lessons} lessons · price {fmtPrice(c.price)}</span>
          <br />Student platform: {c.platform_passed ? "passed its checks" : "needs fixes"} · Sales page: {c.sales_passed ? "passed its checks" : "needs fixes"}
          {c.launch && <><br />Launch: <strong>{c.launch.status === "proposed" ? "waiting for your approval" : c.launch.status}</strong></>}
        </li>
      ))}</ul>
    </div>
  );
}

function BuildingPanel({ id }: { id: string }) {
  const s = useCity((st) => st.snapshot);
  const share = useCity((st) => st.shareToken);
  const setFocus = useCity((st) => st.setFocus);
  const d = s?.departments.find((x) => x.id === id);
  if (!s || !d) return null;
  return (
    <Shell title={d.name} label="building" onClose={() => setFocus(null)}>
      {!d.staffed && <p className="muted">Not staffed: no active agent does this work yet.</p>}
      <ol className="floors">
        {d.floors.map((f) => {
          const agents = f.agents.map((aid) => s.agents.find((a) => a.id === aid)).filter((a) => !!a);
          return (
            <li key={f.id}>
              <button className="floor" disabled={!agents.length}
                onClick={() => setFocus({ kind: "floor", deptId: d.id, floorId: f.id })}>
                <span>Floor {f.level} · {f.name}</span>
                <span className="muted">{agents.length ? `${agents.length} agent${agents.length > 1 ? "s" : ""}` : "empty"}</span>
              </button>
              <ul className="mini">{agents.map((a) => (
                <li key={a!.id} data-state={windowState(a!)}><span className="dot" />{a!.name} · {STATE[windowState(a!)]}</li>
              ))}</ul>
            </li>
          );
        })}
      </ol>
      {!share && <LineDetail lineKey={d.key} />}
    </Shell>
  );
}

export function AgentPanel({ id }: { id: string }) {
  const setFocus = useCity((st) => st.setFocus);
  const focus = useCity((st) => st.focus);
  const all = useCity((st) => st.snapshot?.agents); // stable reference; derive below
  const others = useMemo(() => (all ?? []).filter((a) => a.key.startsWith("spec:") && a.id !== id),
    [all, id]);
  const [d, reload] = useEvery(() => api<AgentDetail>(`/city/agents/${id}`), [id]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [to, setTo] = useState("");
  const back = focus && focus.kind === "agent" ? (focus.from ?? null) : null;
  async function act(action: string, body?: unknown) {
    if (action === "kill" && !(await ask("Kill this agent?", "Its running task is stopped now.", "Kill"))) return;
    setBusy(action); setMsg("");
    try {
      const r = await post<{ status: string; pending_stop: boolean }>(`/city/agents/${id}/${action}`, body);
      setMsg(r.pending_stop ? "Stopping its process…" : `Now ${r.status}.`);
    } catch (e) { setMsg((e as Error).message); }
    setBusy(""); reload();
  }
  if (!d) return <Shell title="Agent" label="agent" onClose={() => setFocus(back)}><p className="muted">Loading…</p></Shell>;
  const st = windowState(d);
  return (
    <Shell title={d.name} label="agent" onClose={() => setFocus(back)}>
      <p className="role">{d.role}</p>
      {!useCity.getState().shareToken && (
        <span className="agent-links">
          <button type="button" className="follow-btn" id="follow-agent"
            onClick={() => setFocus({ kind: "follow", id })}>Follow {d.name} →</button>
          <button type="button" className="follow-btn" id="open-monitor"
            onClick={() => setFocus({ kind: "monitor", id, from: focus })}>Monitor →</button>
        </span>
      )}
      <p data-state={st} className="state"><span className="dot" />{STATE[st]}{d.model ? ` · ${d.model}` : ""}</p>
      <dl className="stats">
        <div><dt>Cost today</dt><dd>${d.cost_today_usd.toFixed(4)}</dd></div>
        <div><dt>Done today</dt><dd>{d.done_today}</dd></div>
        <div><dt>Failed today</dt><dd>{d.failed_today}</dd></div>
        <div><dt>Success (7d)</dt><dd>{d.success_rate_7d === null ? "no data" : `${Math.round(d.success_rate_7d * 100)}%`}</dd></div>
      </dl>
      <section>
        <h3>Current task</h3>
        {d.current_task ? (
          <>
            <p>{d.current_task.title}</p>
            {d.time_on_task_s !== null && <p className="muted">on it for {d.time_on_task_s}s</p>}
            <ol className="trace" aria-label="Trace back to Steady's command">
              {d.trace.map((t, i) => <li key={i}>{t.command ? `Steady: “${t.command}”` : `${t.title} (${t.status})`}</li>)}
            </ol>
          </>
        ) : <p className="muted">No task right now.</p>}
      </section>
      <div className="controls">
        <button disabled={!d.controls.pause || !!busy} onClick={() => act("pause")}>Pause</button>
        <button disabled={!d.controls.resume || !!busy} onClick={() => act("resume")}>Resume</button>
        <button className="danger" disabled={!d.controls.kill || !!busy} onClick={() => act("kill")}>Kill</button>
      </div>
      {d.controls.reassign && (
        <div className="controls">
          <select value={to} onChange={(e) => setTo(e.target.value)} aria-label="Reassign to">
            <option value="">Reassign to…</option>
            {others.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </select>
          <button disabled={!to || !!busy} onClick={() => act("reassign", { to_agent_id: to })}>Reassign</button>
        </div>
      )}
      {msg && <p className="msg" role="status">{msg}</p>}
      <LimitEditor id={id} limit={d.daily_limit_usd ?? 0} spent={d.cost_today_usd} onSaved={reload} />
      <section>
        <h3>Live log</h3>
        {d.log.length ? <ol className="log">{d.log.map((e) => <li key={e.id}>{String(e.payload["line"] ?? "")}</li>)}</ol>
          : <p className="muted">No log lines yet.</p>}
      </section>
      <section>
        <h3>Tools called</h3>
        {d.tools.length ? <ul className="log">{d.tools.map((e) => <li key={e.id}>{describe(e)}</li>)}</ul>
          : <p className="muted">None yet.</p>}
      </section>
    </Shell>
  );
}

function LimitEditor({ id, limit, spent, onSaved }: {
  id: string; limit: number; spent: number; onSaved: () => void;
}) {
  const [v, setV] = useState(String(limit));
  const [msg, setMsg] = useState("");
  useEffect(() => { setV(String(limit)); }, [limit]);
  async function save() {
    setMsg("");
    try {
      await api(`/city/agents/${id}`, { method: "PATCH", body: JSON.stringify({ daily_limit_usd: Number(v) }) });
      setMsg("Saved."); onSaved();
    } catch (e) { setMsg((e as Error).message); }
  }
  return (
    <section>
      <h3>Cost guard</h3>
      <p className="muted">Spent ${spent.toFixed(2)} of ${limit.toFixed(2)} today. Over the limit it pauses and sends you a red letter.</p>
      <div className="controls">
        <label className="limit">Daily limit $ <input type="number" min={0} step={0.5} value={v}
          onChange={(e) => setV(e.target.value)} aria-label="Daily limit in dollars" /></label>
        <button onClick={save}>Save</button>
      </div>
      {msg && <p className="msg" role="status">{msg}</p>}
    </section>
  );
}

function TracePanel({ runId }: { runId: string }) {
  const setFocus = useCity((st) => st.setFocus);
  const [t] = useEvery(() => api<TraceView>(`/city/trace/${runId}`), [runId], 4000);
  return (
    <Shell title="Trace" label="trace" onClose={() => setFocus(null)}>
      {!t ? <p className="muted">Loading…</p> : (
        <ol className="trace-steps">
          <li><strong>Steady:</strong> “{t.command.text}” <span className="muted">· {t.command.status}</span></li>
          {t.routing.map((r) => (
            <li key={r.id}><strong>Jaxon routed it</strong> → {String(r.payload["agent"])}: {String(r.payload["reason"])}</li>
          ))}
          {t.tasks.map((x) => (
            <li key={x.task_id}>
              <button className="link" onClick={() => setFocus({ kind: "agent", id: x.agent_id, from: { kind: "trace", runId } })}>
                {x.agent}</button>: {x.title} <span className="muted">({x.status})</span>
              {x.error && <p className="err">{x.error}</p>}
              {x.result && <p className="muted">{Object.entries(x.result).slice(0, 4).map(([k, v]) => `${k}: ${String(v)}`).join(" · ")}</p>}
            </li>
          ))}
          {t.approvals.map((a) => <li key={a.id}>{describe(a)}</li>)}
          <li className="muted">Cost of this command: ${t.cost_usd.toFixed(4)}</li>
        </ol>
      )}
    </Shell>
  );
}

function ClientLinks() {
  const [biz, setBiz] = useState<{ id: string; name: string }[]>([]);
  const [shares, setShares] = useState<{ id: string; label: string; expires_at: string; revoked: boolean }[]>([]);
  const [pick, setPick] = useState("");
  const [made, setMade] = useState("");
  const load = () => {
    api<{ id: string; name: string }[]>("/businesses").then(setBiz).catch(() => undefined);
    api<typeof shares>("/city/shares").then(setShares).catch(() => undefined);
  };
  useEffect(load, []);
  async function create() {
    const r = await post<{ url: string }>("/city/shares", { business_id: pick, days: 7 });
    setMade(r.url); load();
  }
  return (
    <section>
      <h3>Client view links</h3>
      <p className="muted">A read-only city showing only that client's work. Expires in 7 days; revoke any time.</p>
      <div className="controls">
        <select value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Client">
          <option value="">Choose a client…</option>
          {biz.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </select>
        <button disabled={!pick} onClick={create}>Create link</button>
      </div>
      {made && <p className="share-url"><input readOnly value={made} aria-label="Share link" onFocus={(e) => e.currentTarget.select()} /></p>}
      <ul>{shares.map((x) => (
        <li key={x.id}>{x.label} · {x.revoked ? "revoked" : `until ${new Date(x.expires_at).toLocaleDateString()}`}
          {!x.revoked && <button className="link" onClick={async () => { await post(`/city/shares/${x.id}/revoke`); load(); }}> revoke</button>}
        </li>
      ))}</ul>
    </section>
  );
}

function JaxonPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const [v] = useEvery(() => api<JaxonView>("/city/jaxon"), []);
  return (
    <Shell title="Jaxon · routing" label="jaxon" onClose={() => setFocus(null)}>
      {!v ? <p className="muted">Loading…</p> : !v.commands.length
        ? <p className="muted">No commands yet. Type one in the command bar.</p> : (
        <ol className="commands">{v.commands.map((c) => (
          <li key={c.run_id}>
            <p><strong>“{c.command}”</strong> <span className="muted">· {c.status}</span></p>
            <ul>{c.routed_to.map((r, i) => (
              <li key={i}><button className="link" onClick={() => setFocus({ kind: "agent", id: r.agent_id, from: { kind: "jaxon" } })}>
                {r.department} → {r.agent}</button>: {r.task} <span className="muted">({r.status})</span></li>
            ))}</ul>
            {c.routing_reasons.map((e) => <p key={e.id} className="muted">why: {String(e.payload["reason"] ?? "")}</p>)}
            {c.memory.filter((m) => m.offered !== null).map((m, i) => (
              <p key={i} className="muted">memory: {m.offered} looked up, {(m.cited ?? []).length} cited</p>
            ))}
          </li>
        ))}</ol>
      )}
    </Shell>
  );
}

export function InboxPanel() {
  const s = useCity((st) => st.snapshot);
  const setFocus = useCity((st) => st.setFocus);
  const [msg, setMsg] = useState("");
  async function decide(id: string, decision: "approve" | "reject") {
    const a = s?.inbox.approvals.find((x) => x.id === id);
    if (!(await ask(decision === "approve" ? "Approve this?" : "Deny this?", a?.question ?? "",
      decision === "approve" ? "Approve" : "Deny"))) return;
    setMsg(decision === "approve" ? "Approving…" : "Denying…");
    try {
      await post(`/approvals/${id}/decision`, { decision });
      setMsg(decision === "approve" ? "Approved: the agent continues." : "Denied: the task stops.");
    } catch (e) { setMsg((e as Error).message); }
  }
  if (!s) return null;
  return (
    <Shell title="Steady's inbox" label="inbox" onClose={() => setFocus(null)}>
      <section>
        <h3>Approvals</h3>
        {!s.inbox.approvals.length ? <p className="muted">Nothing waiting for you.</p> : (
          <ul className="approvals">{s.inbox.approvals.map((a) => (
            <li key={a.id} className="sealed" data-approval={a.id}>
              <p>{a.question}{a.amount_cents ? <strong> {money(a.amount_cents)}</strong> : null}</p>
              <p className="muted">{a.reason}</p>
              <div className="controls">
                <button onClick={() => decide(a.id, "approve")}>Approve</button>
                <button className="danger" onClick={() => decide(a.id, "reject")}>Deny</button>
              </div>
            </li>
          ))}</ul>
        )}
      </section>
      {msg && <p className="msg" role="status">{msg}</p>}
      <section>
        <h3>Red letters</h3>
        {!(s.inbox.letters ?? []).length ? <p className="muted">None in the last 24 hours.</p> : (
          <ul className="approvals">{(s.inbox.letters ?? []).map((e) => (
            <li key={e.id} className="sealed letter" data-letter={String(e.payload["kind"])}>
              <p>{String(e.payload["message"] ?? "")}</p>
              <p className="muted">{new Date(e.ts).toLocaleTimeString()}</p>
            </li>
          ))}</ul>
        )}
      </section>
      <section>
        <h3>Alerts</h3>
        {!s.inbox.alerts.length ? <p className="muted">No alerts.</p> : (
          <ul>{s.inbox.alerts.map((a, i) => <li key={i} data-level={a.level}>{a.message ?? a.kind}</li>)}</ul>
        )}
      </section>
      <ClientLinks />
    </Shell>
  );
}

function FloorPanel({ deptId, floorId }: { deptId: string; floorId: string }) {
  const s = useCity((st) => st.snapshot);
  const setFocus = useCity((st) => st.setFocus);
  const d = s?.departments.find((x) => x.id === deptId);
  const f = d?.floors.find((x) => x.id === floorId);
  if (!d || !f) return null;
  return (
    <div className="floor-bar">
      <button className="link" onClick={() => setFocus({ kind: "building", id: deptId })}>← {d.name}</button>
      <span>Floor {f.level} · {f.name}</span>
      <span className="muted">tap a robot for its controls</span>
    </div>
  );
}

/** The Agent Factory (ADR-062): proposed agents wait here for Steady. Evaluate runs the
 *  spec's sandbox tests; Approve (owner only, after a passing evaluation, within the cap,
 *  with only tools Steady has granted) sends the agent to its department's floor. */
function FactoryPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const f = useCity((st) => st.snapshot?.factory);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<Record<string, string>>({});
  // ADR-145: one tap. The server tests it first if needed, and only switches it on when
  // the test passes and every gate holds; the card says what happened, in plain words.
  async function approve(d: DraftAgent) {
    setBusy(d.id);
    try {
      const r = await post<{ status: string; message: string }>(`/agents/${d.id}/approve`);
      setMsg((m) => ({ ...m, [d.id]: r.message }));
    } catch (e) { setMsg((m) => ({ ...m, [d.id]: (e as Error).message })); }
    setBusy("");
  }
  const drafts = f?.drafts ?? [];
  return (
    <Shell title="Agent Factory" label="factory" onClose={() => setFocus(null)}>
      <p className="muted">{drafts.length} proposed · {f?.active ?? "—"} of {f?.cap ?? "—"} agents on.
        Only you approve. Agents can only ever make drafts.</p>
      {drafts.length === 0 && <p className="muted">No proposals waiting.</p>}
      <ol className="drafts proposals">
        {drafts.map((d) => {
          const c = d.card;
          const can = !busy && c && !["testing", "blocked", "approved"].includes(c.state);
          return (
            <li key={d.id} data-draft={d.name} data-state={c?.state}>
              <div className="pc-head"><b>{d.role || d.name}</b>
                {c && <span className={`badge risk-${c.risk.level}`}>{c.risk.level} risk</span>}</div>
              <div className="muted">{d.name} · v{d.version}{d.upgrade ? " (update)" : ""} · goes to {d.line}
                {c ? ` · from ${c.source}` : ""}</div>
              {c ? (
                <dl className="pc">
                  <dt>What it would do</dt><dd>{c.what} It makes {c.makes}; it {c.reads.join(" and ")}.</dd>
                  <dt>Cost</dt><dd data-cost={c.cost.basis}>{c.cost.words}{c.cost.test_words ? `; ${c.cost.test_words}` : ""}</dd>
                  <dt>Risk</dt><dd>{c.risk.why}</dd>
                  {c.blockers.length > 0 && <><dt>Before it can start</dt>
                    <dd className="pc-block">{c.blockers.join("; ")}</dd></>}
                </dl>
              ) : <div className="muted">tools: {d.tools.length ? d.tools.join(", ") : "none"}</div>}
              <div className="controls">
                <button className="go" disabled={!can} onClick={() => approve(d)}>
                  {busy === d.id ? "…" : c?.state === "test_failed" ? "Test again & approve" : "Approve"}</button>
                <span className="pc-state">{msg[d.id] ?? c?.state_words ?? (d.evaluated ? "sandbox test passed" : "")}</span>
              </div>
            </li>
          );
        })}
      </ol>
    </Shell>
  );
}

/** The Opportunities board (ADR-061, ADR-075): Jackson's top sourced ideas with one-click
 *  Simulate and Plan (real /commands runs) and Propose Launch (a proposed venture that still
 *  waits for Steady's one approval: nothing is spent, sent or published from here). */
function BoardPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const ideas = useCity((st) => st.snapshot?.ideas) ?? [];
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [scans, setScans] = useState<ScanRow[] | null>(null);
  useEffect(() => {  // ADR-091: the last scans, refreshed while the board is open
    let live = true;
    const load = () => api<{ scans: ScanRow[] }>("/ideas/scans")
      .then((r) => { if (live) setScans(r.scans); }).catch(() => undefined);
    load();
    const t = window.setInterval(load, 15000);
    return () => { live = false; window.clearInterval(t); };
  }, []);
  async function scanNow() {
    setBusy("scan"); setMsg("");
    try {
      await post("/ideas/scan", { idempotency_key: `scan-${Date.now()}`, web_search: true });
      setMsg("Scan started: YouTube trends + Claude now; Google search asks your OK first.");
    } catch (e) { setMsg((e as Error).message); }
    setBusy("");
  }
  async function run(i: BoardIdea, type: "SIMULATE" | "PLAN") {
    setBusy(i.id + type); setMsg("");
    const verb = type === "SIMULATE" ? "Simulate" : "Plan";
    const objective = `${verb} idea: ${i.title}. ${i.thesis ?? ""} Sources: ${(i.evidence ?? []).join(", ")}`;
    try {
      const r = await post<{ run_id?: string; id?: string }>("/commands", {
        type, objective: objective.slice(0, 1900), route: true,
        idempotency_key: `${type}-${i.id}-${Date.now()}` });
      setMsg(`${verb} started (run ${String(r.run_id ?? r.id ?? "").slice(0, 8)}).`);
    } catch (e) { setMsg((e as Error).message); }
    setBusy("");
  }
  async function propose(i: BoardIdea) {
    setBusy(i.id + "P"); setMsg("");
    try {
      await post(`/ideas/${i.id}/propose`, {});
      setMsg(`Proposed: "${i.title.slice(0, 50)}" now waits for your OK on the board.`);
    } catch (e) { setMsg((e as Error).message); }
    setBusy("");
  }
  return (
    <Shell title="Opportunities" label="board" onClose={() => setFocus(null)}>
      <p className="muted">Jackson's top sourced ideas. Simulate and Plan start real runs;
        Propose Launch only proposes: you still approve its scope and budget.</p>
      <div className="scans" data-scans>
        <button disabled={!!busy} onClick={scanNow}>Scan now</button>
        {scans === null ? <span className="muted"> loading scans…</span>
          : scans.length === 0 ? <span className="muted"> no scan has run yet</span>
          : <ol>{scans.map((s) => (
            <li key={s.id} data-status={s.status}>
              <b>{s.apify_step ? "Google search step" : "Scan"}</b> · {timeAgo(s.at)} · {s.summary}
              {Object.keys(s.sources).length ? <div className="muted">sources: {Object.entries(s.sources).map(([k, n]) => `${k} ${n}`).join(", ")}</div> : null}
              {s.cost ? <div className="muted">cost ${s.cost.total_usd.toFixed(4)}{s.cost.apify_usd_max ? ` (Apify up to $${s.cost.apify_usd_max.toFixed(2)})` : ""}</div> : null}
            </li>))}</ol>}
      </div>
      {ideas.length === 0 && <p className="muted">No sourced ideas yet. Run a scan from Jackson's home.</p>}
      <ol className="drafts ideas">
        {ideas.map((i) => (
          <li key={i.id} data-idea={i.id}>
            <b>{i.title}</b>
            <div className="muted">est. {Math.round(i.probability * 100)}% (model estimate) · {i.sources} source{i.sources === 1 ? "" : "s"}
              {i.monthly_profit_usd != null ? ` · est. $${Math.round(i.monthly_profit_usd).toLocaleString()}/mo` : ""}</div>
            {i.thesis ? <p className="thesis">{i.thesis}</p> : null}
            {(i.evidence ?? []).map((u) => (
              <a key={u} className="evidence" href={u} target="_blank" rel="noreferrer noopener">{shortUrl(u)}</a>
            ))}
            <div className="controls">
              <button disabled={!!busy} onClick={() => run(i, "SIMULATE")}>Simulate</button>
              <button disabled={!!busy} onClick={() => run(i, "PLAN")}>Plan</button>
              {i.research_only ? <span className="muted"> research only</span>
                : i.has_plan
                  ? <button className="go" disabled={!!busy} onClick={() => propose(i)}>Propose Launch</button>
                  : <a className="go" href="/console#jk-h">Propose in console</a>}
            </div>
          </li>
        ))}
      </ol>
      {msg && <p className="msg" role="status">{msg}</p>}
    </Shell>
  );
}

interface ScanRow {
  id: string; status: string; apify_step: boolean; at: string; summary: string;
  ideas: number; sources: Record<string, number>;
  cost: { model_usd: number; apify_usd_max: number; total_usd: number } | null;
}

function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  return s < 90 ? "just now" : s < 5400 ? `${Math.round(s / 60)} min ago`
    : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`;
}

function shortUrl(u: string): string {
  return u.replace("https://", "").replace("http://", "").slice(0, 60);
}

/** ADR-089: the company's one-screen daily page: came in, went out, numbers, waiting on
 *  yes. Real rows only; MOCK stand-ins are shown apart, never counted. */
function TodayBrief({ id }: { id: string }) {
  const [t, setT] = useState<CompanyToday | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api<CompanyToday>(`/companies/${id}/today`).then(setT).catch((e) => setErr((e as Error).message));
  }, [id]);
  if (err) return <p className="msg">{err}</p>;
  if (!t) return <p className="muted">Loading today…</p>;
  const ci = t.came_in, wo = t.went_out, nb = t.numbers;
  const num = (k: { value: number | null; note: string }, usd = false) =>
    k.value === null ? `— (${k.note || "no data"})` : usd ? `$${k.value.toLocaleString()}` : k.value.toLocaleString();
  return (
    <div className="today" data-today={t.date}>
      <h3>Today · {t.date}</h3>
      <dl>
        <dt>Came in</dt><dd data-f="in">${ci.sales_usd.toFixed(2)} sales · {ci.new_leads} new leads · {ci.tickets} tickets</dd>
        <dt>Went out</dt><dd data-f="out">{wo.posts} posts · {wo.emails} emails · {wo.tasks_done} tasks done
          {wo.posts_mock || wo.emails_mock ? <span className="badge mock">MOCK not counted: {wo.posts_mock} posts, {wo.emails_mock} emails</span> : null}
          {wo.drafts_waiting ? <div className="muted">{wo.drafts_waiting} drafts waiting for review</div> : null}</dd>
        <dt>Numbers</dt><dd data-f="nums">Revenue 30d {num(nb.revenue_30d, true)} · members {num(nb.members_active)}</dd>
        <dt>Waiting on your yes</dt><dd data-f="yes">{t.waiting_on_yes}
          {t.interrupts.length ? <ul>{t.interrupts.slice(0, 4).map((x) => <li key={x}>{x}</li>)}</ul> : null}</dd>
      </dl>
    </div>
  );
}

/** A company (ADR-078): the Brain and its four chiefs' 12 agents each. Click any agent
 *  for its desk. A chief tower opens this panel at that chief. */
function CompanyPanel({ id, chief }: { id: string; chief?: string }) {
  const setFocus = useCity((st) => st.setFocus);
  const [c, setC] = useState<CompanyView | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    api<CompanyView>(`/companies/${id}`).then(setC).catch((e) => setErr((e as Error).message));
  }, [id]);
  useEffect(() => { // bring the chosen chief into view
    if (c && chief) document.querySelector(`[data-chief=${chief}]`)?.scrollIntoView({ block: "start" });
  }, [c, chief]);
  const open = (key: string) => setFocus({ kind: "company", id, agent: key, chief });
  return (
    <Shell title={c ? c.name : "Company"} label="company" onClose={() => setFocus(null)}>
      {err && <p className="msg">{err}</p>}
      {!c && !err && <p className="muted">Loading…</p>}
      {c && (
        <>
          <TodayBrief id={id} />
          <p className="muted">The Brain and 4 chiefs × 12 agents. Click any agent for its desk.</p>
          <button className="agent-row" data-agent={c.brain.key} onClick={() => open(c.brain.key)}>
            <b>{c.brain.name}</b> <span className={`st st-${c.brain.status.replace(" ", "-")}`}>{c.brain.status}</span>
          </button>
          {c.chiefs.map((ch) => (
            <section key={ch.key} data-chief={ch.key} className={chief === ch.key ? "chief on" : "chief"}>
              <h3>{ch.title} <span className="muted">· {ch.focus}</span></h3>
              {ch.agents.map((a) => (
                <button key={a.key} className="agent-row" data-agent={a.key} onClick={() => open(a.key)}>
                  <b>{a.name}</b> <span className={`st st-${a.status.replace(" ", "-")}`}>{a.status}</span>
                </button>
              ))}
            </section>
          ))}
        </>
      )}
    </Shell>
  );
}

/** One agent's desk (ADR-078): role, playbook, hands with LIVE/MOCK, triggers, KPIs from
 *  real rows (no data: "—" with the reason), escalation rule and autonomy. */
function DeskPanel({ id, agent, chief }: { id: string; agent: string; chief?: string }) {
  const setFocus = useCity((st) => st.setFocus);
  const [d, setD] = useState<AgentDesk | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setD(null);
    api<AgentDesk>(`/companies/${id}/agents/${agent}`).then(setD)
      .catch((e) => setErr((e as Error).message));
  }, [id, agent]);
  const back = () => setFocus({ kind: "company", id, chief });
  return (
    <Shell title={d ? d.name : "Agent"} label="desk" onClose={() => setFocus(null)}>
      <button className="back" onClick={back}>← {d ? d.company : "Company"}</button>
      {err && <p className="msg">{err}</p>}
      {d && (
        <div className="desk" data-desk={d.key}>
          <p className="muted">{d.chief_title} · {d.company} · <span className={`st st-${d.status.replace(" ", "-")}`}>{d.status}</span></p>
          <dl>
            <dt>Role</dt><dd data-f="role">{d.role}</dd>
            <dt>Playbook</dt><dd data-f="playbook"><ol>{d.playbook.map((p) => <li key={p}>{p}</li>)}</ol></dd>
            <dt>Hands</dt><dd data-f="hands">{d.hands.map((h) => (
              <div key={h.id} className="hand"><span className={`badge ${h.mode.toLowerCase()}`}>{h.mode}</span> {h.name}
                {h.missing.length ? <span className="muted"> · needs {h.missing.join(" + ")}</span> : null}</div>
            ))}</dd>
            <dt>Triggers</dt><dd data-f="triggers">{d.triggers.join(" · ")}</dd>
            <dt>KPIs</dt><dd data-f="kpis">{d.kpis.map((k) => (
              <div key={k.label} className="kpi"><span>{k.label}</span>
                <b>{k.value === null ? "—" : `${k.unit === "USD" ? "$" : ""}${k.value.toLocaleString()}`}</b>
                {k.value === null && k.note ? <span className="muted"> ({k.note})</span> : null}</div>
            ))}</dd>
            <dt>Escalation</dt><dd data-f="escalation">{d.escalation}
              {d.escalates.length ? <div className="muted">Raises: {d.escalates.join(", ")}</div> : null}</dd>
            <dt>Autonomy</dt><dd data-f="autonomy">Level {d.autonomy}: {d.autonomy_label}
              {d.effective_standing < d.autonomy ? <span className="muted"> (capped at {d.effective_standing} by the business)</span> : null}</dd>
          </dl>
          {d.gap ? <p className="muted gap">Not built yet: {d.gap}</p> : null}
        </div>
      )}
    </Shell>
  );
}

function FixList({ fixes }: { fixes: Fix[] }) {
  return (
    <>
      {fixes.map((f) => (
        <div key={f.connector} className="rd-fix">
          {f.variables.length ? <code>{f.variables.join(" + ")}</code> : null}
          <ol>{f.instructions.map((x) => <li key={x}>{x}</li>)}</ol>
        </div>
      ))}
    </>
  );
}

/** Launch readiness (ADR-084): every step and connection, LIVE or MOCK, the variable that
 *  unblocks it and three plain steps. Read-only: Steady adds variables in Railway. */
function ReadinessPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const [r, setR] = useState<Readiness | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api<Readiness>("/readiness").then(setR).catch((e) => setErr((e as Error).message)); }, []);
  return (
    <Shell title="Launch readiness" label="readiness" onClose={() => setFocus(null)}>
      {err && <p className="msg">{err}</p>}
      {r && (
        <>
          <p className="muted">Steps: {r.summary.steps_ready} ready · {r.summary.steps_drafts_only} drafts
            only · {r.summary.steps_blocked} blocked. Connections: {r.summary.live} LIVE · {r.summary.mock} MOCK
            · {r.summary.error} ERROR.</p>
          <ol className="drafts rd">
            {r.steps.map((s) => (
              <li key={s.kind} data-step={s.kind}>
                <span className={`badge ${s.state.toLowerCase().replace(/\s+/g, "-")}`}>{s.state}</span>{" "}
                <b>{s.kind.replace(/_/g, " ")}</b> <span className="muted">{s.why}</span>
                <FixList fixes={s.fix} />
              </li>
            ))}
          </ol>
          <h3>Connections</h3>
          <ol className="drafts rd">
            {r.connectors.map((c) => (
              <li key={c.id} data-conn={c.id}>
                <span className={`badge ${c.mode.toLowerCase()}`}>{c.mode}</span> <b>{c.name}</b>
                {c.instructions.length ? <FixList fixes={[{ connector: c.id, variables: c.missing, instructions: c.instructions }]} /> : null}
              </li>
            ))}
          </ol>
        </>
      )}
    </Shell>
  );
}

interface LiveTile {
  key: string; label: string; state: string; note: string; source: string;
  updated_at: string | null; values: { label: string; value: number | null; unit: string }[];
}

/** Live data (ADR-092): real reads from every LIVE connector, each with when it was read. */
interface WebhookLog {
  secret_set: boolean;
  receipts: { at: string; event_type: string | null; signature_ok: boolean; status_code: number;
    reason: string | null; result: string | null; test: boolean }[];
}

/** ADR-099: the Whop webhook's last calls (signature OK or refused, and why). */
function WebhookBlock() {
  const [w, setW] = useState<WebhookLog | null>(null);
  const [msg, setMsg] = useState("");
  const load = () => api<WebhookLog>("/webhooks/whop").then(setW).catch(() => undefined);
  useEffect(() => { load(); const i = window.setInterval(load, 5000); return () => window.clearInterval(i); }, []);
  async function test() {
    try {
      const r = await post<{ ok: boolean; reason: string }>("/webhooks/whop/test", {});
      setMsg(r.ok ? "Test event: signature OK. Nothing changed." : `Refused: ${r.reason}`);
    } catch (e) { setMsg((e as Error).message); }
    load();
  }
  if (!w) return null;
  const last = w.receipts[0];
  return (
    <div className="lt-card wh" data-webhook>
      <div className="lt-top"><b>Whop webhook</b>
        <span className={`badge ${w.secret_set ? "live" : "mock"}`}>{w.secret_set ? "SECRET SET" : "NO SECRET"}</span></div>
      <p className="muted note">{last ? `Last call ${timeAgo(last.at)}: ${last.signature_ok ? "signature OK" : "refused"}` : "No call received yet."}
        <button className="mini" onClick={test}>Send a test event</button></p>
      <ol className="wh-log">{w.receipts.slice(0, 5).map((x, i) => (
        <li key={i} className={x.signature_ok ? "" : "warn"}>{timeAgo(x.at)} · {x.test ? "TEST · " : ""}{x.event_type ?? "(no type)"} · {x.signature_ok ? (x.result ?? "OK") : x.reason}</li>))}</ol>
      {msg && <p className="msg">{msg}</p>}
    </div>
  );
}

function LiveDataPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const [t, setT] = useState<LiveTile[] | null>(null);
  const [err, setErr] = useState("");
  const load = (refresh: boolean) => api<{ tiles: LiveTile[] }>(`/tiles${refresh ? "?refresh=true" : ""}`)
    .then((r) => { setT(r.tiles); setErr(""); }).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(false); const i = window.setInterval(() => load(false), 60000); return () => window.clearInterval(i); }, []);
  const fmt = (v: LiveTile["values"][number]) => v.value === null ? "—"
    : v.unit === "cents" ? `$${(v.value / 100).toFixed(2)}`
    : v.value >= 100000 ? new Intl.NumberFormat(undefined, { notation: "compact",
      maximumFractionDigits: 2 }).format(v.value)
    : v.value.toLocaleString();
  return (
    <Shell title="Live data" label="livedata" onClose={() => setFocus(null)}>
      <p className="muted">Real numbers from every LIVE connection (read only).
        <button className="mini" onClick={() => load(true)}>Refresh</button></p>
      {err && <p className="msg">{err}</p>}
      {t === null && !err && <p className="muted">Reading…</p>}
      <div className="lt-grid">
        <WebhookBlock />
        {(t ?? []).map((x) => (
          <div key={x.key} className={`lt-card ${x.state.toLowerCase()}`} data-tile={x.key}>
            <div className="lt-top"><b>{x.label}</b><span className={`badge ${x.state.toLowerCase()}`}>{x.state}</span></div>
            {x.values.length ? <dl>{x.values.map((v) => (
              <div key={v.label}><dd>{fmt(v)}</dd><dt>{v.label}</dt></div>))}</dl> : null}
            {x.note ? <p className="muted note">{x.note}</p> : null}
            <p className="when">{x.updated_at ? `updated ${timeAgo(x.updated_at)}` : x.state === "MOCK" ? "not connected" : "no reading yet"}</p>
          </div>
        ))}
      </div>
    </Shell>
  );
}

interface WorkRow {
  task_id: string; title: string; status: string; agent: string; started_at: string | null;
  seconds: number | null; tools: { tool: string; detail: string; ok: boolean }[];
  cost_usd: number; logs: string[]; outcome: string;
}

/** The work timeline (ADR-093): what each agent actually did, live (every 5 seconds). */
function ActivityPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const [r, setR] = useState<{ rows: WorkRow[]; running: number; waiting: number; cost_usd: number } | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let live = true;
    const load = () => api<{ rows: WorkRow[]; running: number; waiting: number; cost_usd: number }>("/activity?limit=25")
      .then((x) => { if (live) { setR(x); setErr(""); } }).catch((e) => setErr((e as Error).message));
    load();
    const t = window.setInterval(load, 5000);
    return () => { live = false; window.clearInterval(t); };
  }, []);
  return (
    <Shell title="Work timeline" label="activity" onClose={() => setFocus(null)}>
      {err && <p className="msg">{err}</p>}
      {r && <p className="muted">{r.running} running · {r.waiting} waiting for your yes · ${r.cost_usd.toFixed(4)} on these tasks</p>}
      {r && r.rows.length === 0 && <p className="muted">No work yet.</p>}
      <ol className="wk">
        {(r?.rows ?? []).map((x) => (
          <li key={x.task_id} className={`wk-row ${x.status}`} data-task={x.task_id}>
            <div className="wk-top"><span className={`wk-dot ${x.status}`} /><b>{x.agent}</b>
              <span className="muted">{x.started_at ? `${timeAgo(x.started_at)}${x.seconds != null ? ` · ${x.seconds}s` : ""}` : "not started"}</span></div>
            <div className="wk-title">{x.title}</div>
            {x.tools.length ? <div className="wk-tools">{x.tools.map((c, i) => (
              <span key={i} className={`wk-tool${c.ok ? "" : " bad"}`}>{c.tool}: {c.detail}</span>))}</div> : null}
            {x.logs.map((l, i) => <div key={i} className="wk-log">{l}</div>)}
            <div className="wk-out">{x.outcome}{x.cost_usd ? ` · $${x.cost_usd.toFixed(4)}` : ""}</div>
          </li>
        ))}
      </ol>
    </Shell>
  );
}

interface SafetyReport {
  failed: { kind: string; error: string; count: number; fix: string; retryable: boolean; task_ids: string[] }[];
  keys: { id: string; name: string; days: number | null; rotate: boolean; note: string }[];
  backup: { ok: boolean; checks: { check: string; ok: boolean; detail: string }[]; railway_backups: string };
  weekly: { spend: { month_usd: number; budget_usd: number | null };
    went_out: { posts: number; posts_mock: number; emails: number; emails_mock: number };
    approvals: { approved: number; rejected: number; waiting: number };
    connection_changes: { connector: string; to: string }[]; unexpected_restarts: number; failed_tasks: number };
}

/** Safety (ADR-095): failed work by cause, key ages, the backup check and the week.
 *  Internal only: nothing here sends, spends or publishes. */
function SafetyPanel() {
  const setFocus = useCity((st) => st.setFocus);
  const [r, setR] = useState<SafetyReport | null>(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { api<SafetyReport>("/safety").then(setR).catch((e) => setErr((e as Error).message)); }, []);
  async function retry(id: string) {
    try { await post(`/safety/retry/${id}`, {}); setMsg("Retry started."); } catch (e) { setMsg((e as Error).message); }
  }
  const w = r?.weekly;
  return (
    <Shell title="Safety" label="safety" onClose={() => setFocus(null)}>
      {err && <p className="msg">{err}</p>}
      {r && w && (
        <div className="sf">
          <h3>Failed work (14 days)</h3>
          {r.failed.length === 0 ? <p className="muted">No failed work.</p> : <ol className="drafts">{r.failed.map((g, i) => (
            <li key={i}><b>{g.count}× {g.kind.replace(/_/g, " ")}</b> <span className="muted">{g.error.slice(0, 120)}</span>
              <div>{g.fix} {g.retryable ? <button className="mini" onClick={() => retry(g.task_ids[0] ?? "")}>Retry</button> : null}</div></li>))}</ol>}
          <h3>Key ages</h3>
          <ol className="drafts">{r.keys.map((k) => (
            <li key={k.id} className={k.rotate ? "warn" : ""}><b>{k.name}</b> <span className="muted">{k.days == null ? "not tested yet" : `${k.days} days`} · {k.note}</span></li>))}</ol>
          <h3>Backup check {r.backup.ok ? <span className="badge live">OK</span> : <span className="badge error">PROBLEM</span>}</h3>
          <ol className="drafts">{r.backup.checks.map((c) => (
            <li key={c.check} className={c.ok ? "" : "warn"}>{c.ok ? "OK" : "PROBLEM"} · {c.detail}</li>))}
            <li className="muted">Railway backups: {r.backup.railway_backups}</li></ol>
          <h3>This week</h3>
          <ol className="drafts">
            <li>AI spend ${w.spend.month_usd.toFixed(2)} this month{w.spend.budget_usd ? ` of $${w.spend.budget_usd.toFixed(0)}` : ""}</li>
            <li>Went out: {w.went_out.posts} posts, {w.went_out.emails} emails{w.went_out.posts_mock || w.went_out.emails_mock ? ` (MOCK not counted: ${w.went_out.posts_mock} posts, ${w.went_out.emails_mock} emails)` : ""}</li>
            <li>Approvals: {w.approvals.approved} approved, {w.approvals.rejected} rejected, {w.approvals.waiting} waiting</li>
            <li>Connections changed: {w.connection_changes.length ? w.connection_changes.map((c) => `${c.connector} → ${c.to}`).join(", ") : "none"}</li>
            <li>Unexpected restarts {w.unexpected_restarts} · failed tasks {w.failed_tasks}</li>
          </ol>
        </div>
      )}
      {msg && <p className="msg" role="status">{msg}</p>}
    </Shell>
  );
}

/** ADR-117: an agent's monitor, big. Cancel never cancels: it files an approval. */
function MonitorPanel({ id }: { id: string }) {
  const setFocus = useCity((st) => st.setFocus);
  const focus = useCity((st) => st.focus);
  const [d] = useEvery(() => api<AgentDetail>(`/city/agents/${id}`), [id], 3000);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const back = focus && focus.kind === "monitor" ? (focus.from ?? null) : null;
  async function cancel() {
    if (!d?.current_task) return;
    if (!(await ask(`Ask to cancel "${d.current_task.title}"?`, "This files an approval in your " +
      "inbox. Nothing stops until you approve it there.", "File the request"))) return;
    setBusy(true); setMsg("");
    try {
      await post(`/city/agents/${id}/cancel-request`, {});
      setMsg("Filed. It's in your inbox, waiting for your yes; nothing has stopped yet.");
    } catch (e) { setMsg((e as Error).message); }
    setBusy(false);
  }
  if (!d) return <Shell title="Monitor" label="monitor" onClose={() => setFocus(back)}><p className="muted">Loading…</p></Shell>;
  const log = d.log.slice(0, 12).reverse();
  return (
    <Shell title={`${d.name} · monitor`} label="monitor" onClose={() => setFocus(back)}>
      <div className="big-screen" data-monitor={id}>
        <div className="task">{d.current_task ? d.current_task.title : "no task right now"}
          {d.time_on_task_s != null ? <small> · {d.time_on_task_s}s on it</small> : null}</div>
        <ol className="lines">{log.length ? log.map((e) => <li key={e.id}>{String(e.payload["line"] ?? describe(e))}</li>)
          : <li className="muted">No log lines yet.</li>}</ol>
        {d.tools.length > 0 && <p className="tools">{d.tools.slice(0, 5).map((e) => describe(e)).join(" · ")}</p>}
      </div>
      {d.current_task && (
        <button type="button" className="cancel-ask" id="monitor-cancel" disabled={busy} onClick={cancel}>
          Cancel this task (asks your approval)</button>
      )}
      {msg && <p className="muted" role="status" id="monitor-msg">{msg}</p>}
    </Shell>
  );
}

/** ADR-115: an envelope, opened: the real event as a letter. */
function LetterPanel({ eventId }: { eventId: number }) {
  const setFocus = useCity((st) => st.setFocus);
  const snap = useCity((st) => st.snapshot);
  const known = useCity((st) => st.ticker.find((e) => e.id === eventId)
    ?? st.replay?.events.find((e) => e.id === eventId));
  const [ev, setEv] = useState<CityEvent | null>(known ?? null);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (ev) return;
    api<CityEvent[]>(`/city/events?since=${eventId - 1}&limit=1`)
      .then((r) => (r[0]?.id === eventId ? setEv(r[0]) : setErr("This letter is no longer in the log.")))
      .catch((e) => setErr((e as Error).message));
  }, [eventId, ev]);
  const l = ev ? letterOf(ev, snap) : null;
  return (
    <Shell title="Letter" label="letter" onClose={() => setFocus(null)}>
      {err && <p className="muted">{err}</p>}
      {!l && !err && <p className="muted">Opening…</p>}
      {l && (
        <article className={`letter-paper${l.sealed ? " sealed" : ""}`} data-letter={eventId}>
          <dl className="letter-head">
            <dt>From</dt><dd>{l.from}</dd>
            <dt>To</dt><dd>{l.to}</dd>
            <dt>When</dt><dd>{l.when}</dd>
          </dl>
          <h3>{l.subject}</h3>
          {l.lines.length > 0 && (
            <dl className="letter-body">
              {l.lines.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
            </dl>
          )}
          <div className="letter-actions">
            {l.runId && <button type="button" onClick={() => setFocus({ kind: "trace", runId: l.runId! })}>Open the run →</button>}
            {l.approval && <button type="button" onClick={() => setFocus({ kind: "ceo" })}>Review in your inbox →</button>}
          </div>
          <small className="muted">Read from the event log, word for word. Nothing here is sent anywhere.</small>
        </article>
      )}
    </Shell>
  );
}

export function Panels() {
  const focus: Focus = useCity((st) => st.focus);
  const share = useCity((st) => st.shareToken);
  const walk = useCity((st) => st.walk);
  if (!focus) return null;
  if (share && !["building", "floor"].includes(focus.kind)) return null; // client view: read-only
  switch (focus.kind) {
    case "building": return <BuildingPanel id={focus.id} />;
    case "floor": if (walk) return null; // walking the floor: the desks are the list (ADR-144)
      return <FloorPanel deptId={focus.deptId} floorId={focus.floorId} />;
    case "agent": return <AgentPanel id={focus.id} />;
    case "jaxon": return <JaxonPanel />;
    case "ceo": return <InboxPanel />;
    case "trace": return <TracePanel runId={focus.runId} />;
    case "factory": return <FactoryPanel />;
    case "board": return <BoardPanel />;
    case "readiness": return <ReadinessPanel />;
    case "livedata": return <LiveDataPanel />;
    case "activity": return <ActivityPanel />;
    case "safety": return <SafetyPanel />;
    case "brain": return <SecondBrain />;
    case "letter": return <LetterPanel eventId={focus.eventId} />;
    case "monitor": return <MonitorPanel id={focus.id} />;
    case "company": return focus.agent
      ? <DeskPanel id={focus.id} agent={focus.agent} chief={focus.chief} />
      : <CompanyPanel id={focus.id} chief={focus.chief} />;
    default: return null;
  }
}

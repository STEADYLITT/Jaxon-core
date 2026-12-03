// Run history (ADR-143), the Hermes "session search" pattern inside the Second Brain: every
// run Jackson did, newest first, each with a summary built from its real rows. Searching
// matches every word against the goal, the company, the steps, their results and errors.
import { useEffect, useState } from "react";

import { api } from "../lib/api";

interface Step { title: string; status: string; said: string | null; error: string | null }
interface Run {
  id: string; objective: string; status: string; status_words: string; company: string | null;
  at: string | null; summary: string; steps: Step[];
}
interface History { q: string; runs: Run[]; count: number }

export function RunHistory() {
  const [q, setQ] = useState("");
  const [h, setH] = useState<History | null>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    const t = setTimeout(() => {
      api<History>(`/app/history?limit=20&q=${encodeURIComponent(q)}`)
        .then((x) => { setH(x); setErr(""); })
        .catch((e) => setErr((e as Error).message));
    }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <section className="run-history" aria-label="Run history">
      <h3>RUN HISTORY</h3>
      <input type="search" className="rh-q" placeholder="Search everything Jackson did…"
        aria-label="Search run history" value={q} onChange={(e) => setQ(e.target.value)} />
      {err && <p className="muted">Couldn't search ({err}).</p>}
      {h && <p className="muted rh-count">{h.count === 0 ? (q ? "Nothing matches." : "No runs yet.")
        : `${h.count} run(s)${q ? ` matching “${q}”` : ", newest first"}`}</p>}
      <ul className="rh-list">
        {h?.runs.map((r) => (
          <li key={r.id} className={`rh-run s-${r.status}`} data-run={r.id}>
            <button type="button" className="rh-head" aria-expanded={open === r.id}
              onClick={() => setOpen(open === r.id ? null : r.id)}>
              <b>{r.objective}</b>
              <small>{r.status_words}{r.company ? ` · ${r.company}` : ""}
                {r.at ? ` · ${new Date(r.at).toLocaleString()}` : ""}</small>
            </button>
            <p className="rh-sum">{r.summary}</p>
            {open === r.id && (
              <ol className="rh-steps">
                {r.steps.map((s, i) => (
                  <li key={i} className={`s-${s.status}`}>
                    {s.title} <small>({s.status})</small>
                    {s.said && <div className="muted">{s.said}</div>}
                    {s.error && <div className="rh-err">{s.error}</div>}
                  </li>))}
              </ol>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

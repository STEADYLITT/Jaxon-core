// The JARVIS overlay (ADR-073): thin arcs in the corners, a slow scanning sweep, small corner
// readouts and the always-visible "waiting on your yes" ring. Pure decoration around real
// numbers: every figure shown comes from the City snapshot (Rule Zero).
import { useEffect, useState } from "react";

import { useCity } from "../lib/store";

function Arc({ className }: { className: string }) {
  return (
    <svg className={`jv-arc ${className}`} viewBox="0 0 120 120" aria-hidden="true">
      <path d="M8 60 A52 52 0 0 1 60 8" />
      <path d="M20 60 A40 40 0 0 1 60 20" className="thin" />
      <circle cx="60" cy="60" r="2" />
    </svg>
  );
}

export function JarvisHud({ listShown = false }: { listShown?: boolean }) {
  const s = useCity((st) => st.snapshot);
  const share = useCity((st) => st.shareToken);
  const [clock, setClock] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setClock(new Date()), 30_000);
    return () => clearInterval(t);
  }, []);
  if (!s) return null;
  const yes = s.hud.waiting_on_yes;
  return (
    <div className="jv-hud" aria-hidden={false}>
      <Arc className="tl" /><Arc className="tr" /><Arc className="bl" /><Arc className="br" />
      <div className="jv-sweep" aria-hidden="true" />
      {!share && yes !== undefined && (
        <button type="button" className={`jv-yes${yes ? " hot" : ""}`} data-stat="yes"
          aria-label={`${yes} waiting on your yes`}
          onClick={() => useCity.getState().setFocus({ kind: "ceo" })}>
          <svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="28" /></svg>
          <b className="v">{yes}</b><span className="k">waiting on your yes</span>
        </button>
      )}
      {!share && !listShown && s.next_action && (
        <a className={`jv-next who-${s.next_action.who}`} href={s.next_action.url}
          data-next={s.next_action.key}
          title={s.next_action.where ? `Opens ${s.next_action.where} in the Console` : undefined}>
          <span className="k">{s.next_action.who === "steady" ? "DO THIS NEXT"
            : s.next_action.who === "jackson" ? "NOTHING FOR YOU YET" : "NOTHING TO DO"}
            {s.next_action.total ? ` · ${s.next_action.done}/${s.next_action.total}` : ""}</span>
          <span className="t">{s.next_action.text}</span>
        </a>
      )}
      {!share && s.connected && (
        <details className="live-drawer" id="live-drawer" data-live={s.connected.map((c) => c.id).join(",")}>
          <summary aria-label="Live connections and tools">
            <i className={`dot${!s.system?.alive || s.system?.unexpected ? " warn" : ""}`} />
            <b>LIVE</b> <span>{s.connected.length}</span>
            {s.ai_spend?.guard_on ? <em className="hot">AI paused</em> : null}
          </summary>
          <div className="ld-body">
            <p className="ld-row">{s.connected.length ? s.connected.map((c) => (
              <span key={c.id} className="ld-chip">{c.name}</span>)) : <span className="none">nothing connected yet</span>}</p>
            {s.system && (
              <p className={`ld-row jv-sys${!s.system.alive || s.system.unexpected ? " warn" : ""}`} data-sys="1">
                {s.system.commit ? `deploy ${s.system.commit.slice(0, 7)} · ` : ""}
                {s.system.alive ? "worker alive" : "worker offline"}
                {s.system.unexpected ? " · restarted unexpectedly" : ""}
              </p>
            )}
            {s.ai_spend && (
              <p className={`ld-row jv-ai${s.ai_spend.guard_on ? " hot" : ""}`} data-ai="1">
                AI ${s.ai_spend.today_usd.toFixed(2)} today · ${s.ai_spend.month_usd.toFixed(2)}
                {s.ai_spend.budget_usd ? ` of $${s.ai_spend.budget_usd.toFixed(0)}` : ""} this month
                {s.ai_spend.guard_on ? " · non-essential paused" : ""}
              </p>
            )}
            <nav className="ld-links">
              {s.ai_spend && <a id="ai-spend-link" href="/console#spend">What did I spend on?</a>}
              <button type="button" id="activity-open"
                onClick={() => useCity.getState().setFocus({ kind: "activity" })}>Work timeline</button>
              <button type="button" id="livedata-open"
                onClick={() => useCity.getState().setFocus({ kind: "livedata" })}>Live data</button>
              <button type="button" id="safety-open"
                onClick={() => useCity.getState().setFocus({ kind: "safety" })}>Safety</button>
              <button type="button" id="readiness-open"
                onClick={() => useCity.getState().setFocus({ kind: "readiness" })}>Launch readiness</button>
            </nav>
          </div>
        </details>
      )}
      <div className="jv-read br-read" aria-label="City time">
        {clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
        <span>{s.hud.tasks_in_flight} in flight</span>
        <span className="idle-note" id="idle-note">idle: drawing paused until something happens</span>
      </div>
    </div>
  );
}

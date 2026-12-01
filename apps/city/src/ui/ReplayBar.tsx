// Replay any day from the events table (ADR-109). Statuses are rebuilt from the events;
// letters and beams fly again as the clock passes them; the desks list shows what each
// agent was really doing at that moment. Nothing is invented: an empty day stays empty.
import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "../lib/api";
import { describe } from "../lib/effects";
import { SPEEDS, indexAt, localDay, statusesAt, windowFor } from "../lib/replay";
import { useCity } from "../lib/store";
import type { CityEvent } from "../lib/types";

const QUIET_MS = 1500; // with "skip quiet", never wait more than this for the next event

async function load(t0: number, t1: number): Promise<CityEvent[]> {
  const out: CityEvent[] = [];
  let after = 0;
  const qs = `since_ts=${encodeURIComponent(new Date(t0).toISOString())}` +
    `&until_ts=${encodeURIComponent(new Date(t1).toISOString())}`;
  for (let page = 0; page < 50; page++) {
    const batch = await api<CityEvent[]>(`/city/events?since=${after}&${qs}&limit=1000`);
    out.push(...batch);
    if (batch.length < 1000) break;
    after = batch[batch.length - 1]!.id;
  }
  return out;
}

function Desks() {
  const replay = useCity((st) => st.replay);
  const agents = useCity((st) => st.snapshot?.agents);
  const rows = useMemo(() => {
    if (!replay || !agents) return [];
    const st = statusesAt(replay.events, replay.index);
    const last = new Map<string, CityEvent>();
    for (let i = 0; i <= replay.index && i < replay.events.length; i++) {
      const e = replay.events[i]!;
      if (e.agent_id && e.type !== "agent.heartbeat") last.set(e.agent_id, e);
    }
    return agents.filter((a) => last.has(a.id)).map((a) => ({
      id: a.id, name: a.name, status: st.get(a.id)?.status ?? "idle", event: last.get(a.id)!,
    })).sort((x, y) => Date.parse(y.event.ts) - Date.parse(x.event.ts)).slice(0, 8);
  }, [replay?.index, replay?.events, agents]);
  if (!replay) return null;
  return (
    <aside className="replay-desks" aria-label="Agents at their desks">
      <b>AT THEIR DESKS</b>
      {!rows.length && <p className="muted">No agent had done anything yet at this time.</p>}
      {rows.map((r) => (
        <div key={r.id} className={`desk st-${r.status}`} data-agent={r.id}>
          <span className="dot" />
          <span className="who">{r.name}</span>
          <span className="what">{describe(r.event)}</span>
          <time>{new Date(r.event.ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time>
        </div>
      ))}
    </aside>
  );
}

export function ReplayBar() {
  const replay = useCity((st) => st.replay);
  const setReplay = useCity((st) => st.setReplay);
  const [loading, setLoading] = useState(false);
  const raf = useRef(0);

  useEffect(() => {
    if (!replay?.playing) return;
    let last = performance.now();
    const tick = (now: number) => {
      const r = useCity.getState().replay;
      if (!r || !r.playing) return;
      let clock = Math.min(r.clock + (now - last) * r.speed, r.t1);
      last = now;
      const next = r.events[r.index + 1];
      if (r.skipQuiet && next) {
        const wait = (Date.parse(next.ts) - clock) / r.speed;
        if (wait > QUIET_MS) clock = Date.parse(next.ts) - QUIET_MS * r.speed;
      }
      const idx = indexAt(r.events, clock);
      for (let i = r.index + 1; i <= idx; i++) useCity.getState().replayEvent(r.events[i]!);
      const done = clock >= r.t1 || (!r.skipQuiet ? false : idx >= r.events.length - 1);
      useCity.setState({ replay: { ...r, clock, index: idx, playing: !done && r.playing } });
      if (!done) raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [replay?.playing]);

  async function open(day: string | null, speed = 60) {
    setLoading(true);
    try {
      const [t0, t1] = windowFor(day);
      const events = await load(t0, t1);
      const first = events.length ? Date.parse(events[0]!.ts) - 1000 : t0;
      setReplay({ events, index: -1, playing: events.length > 0, speed, clock: first, t0, t1,
        day, skipQuiet: true });
    } finally { setLoading(false); }
  }

  if (!replay) {
    return <button className="replay-open" id="replay" onClick={() => open(null)} disabled={loading}>
      {loading ? "Loading…" : "Replay"}</button>;
  }
  const span = Math.max(replay.t1 - replay.t0, 1);
  return (
    <>
      <Desks />
      <div className="replay-bar" role="group" aria-label="Replay">
        <span className="replay-tag">REPLAY</span>
        <input type="date" id="replay-day" aria-label="Day to replay" max={localDay(Date.now())}
          value={replay.day ?? ""} onChange={(e) => { if (e.target.value) open(e.target.value, replay.speed); }} />
        <button id="replay-play" onClick={() => setReplay({ ...replay, playing: !replay.playing })}
          aria-label={replay.playing ? "Pause replay" : "Play replay"}>{replay.playing ? "❚❚" : "▶"}</button>
        <input type="range" min={0} max={1000} aria-label="Replay time" id="replay-scrub"
          value={Math.round(((replay.clock - replay.t0) / span) * 1000)}
          onChange={(e) => {
            const clock = replay.t0 + (Number(e.target.value) / 1000) * span;
            setReplay({ ...replay, clock, index: indexAt(replay.events, clock), playing: false });
          }} />
        <time>{new Date(replay.clock).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</time>
        <span className="muted">{replay.events.length ? `${replay.index + 1}/${replay.events.length} events` : "no events this day"}</span>
        <span className="speeds" role="group" aria-label="Speed">
          {SPEEDS.map((s) => (
            <button key={s} data-speed={s} aria-pressed={replay.speed === s}
              onClick={() => setReplay({ ...replay, speed: s })}>{s}×</button>
          ))}
        </span>
        <label className="skip"><input type="checkbox" checked={replay.skipQuiet}
          onChange={(e) => setReplay({ ...replay, skipQuiet: e.target.checked })} /> skip quiet</label>
        <button onClick={() => setReplay(null)}>Live</button>
      </div>
    </>
  );
}

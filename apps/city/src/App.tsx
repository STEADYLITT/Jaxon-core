import { lazy, Suspense, useEffect, useRef, useState } from "react";

import { follow, getSharedState, getState, manualSignIn, startAuth, type SignIn } from "./lib/api";
import { windowState } from "./lib/layout";
import { pickMode, type Mode } from "./lib/mode";
import { visible } from "./lib/idle";
import { useCity } from "./lib/store";
import { Hud } from "./ui/Hud";
import { ListView } from "./ui/ListView";
import { Breadcrumb } from "./ui/Breadcrumb";
import { FollowBar } from "./ui/FollowBar";
import { EdgeGauges } from "./ui/EdgeGauges";
import { JarvisHud } from "./ui/JarvisHud";
import { JarvisCore } from "./ui/JarvisCore";
import { JarvisPanel } from "./ui/JarvisPanel";
import { Panels } from "./ui/Panels";
import { ReplayBar } from "./ui/ReplayBar";
import { Ticker } from "./ui/Ticker";

const City = lazy(() => import("./scene/City"));

declare global { interface Window { __city?: Record<string, unknown> } }

function useLive(ready: boolean) {
  const refetch = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!ready) return;
    let stopped = false;
    const load = () => getState().then((s) => useCity.getState().setSnapshot(s)).catch(() => undefined);
    load().then(() => follow(() => useCity.getState().lastEventId, (e) => {
      useCity.getState().onEvent(e);
      // statuses and numbers always come back from the database, never guessed
      window.clearTimeout(refetch.current);
      refetch.current = window.setTimeout(load, 700);
    }, () => stopped));
    const every = window.setInterval(() => { if (visible()) load(); }, 15_000); // ADR-120
    return () => { stopped = true; window.clearInterval(every); };
  }, [ready]);
}

function useShared(token: string | null, setErr: (m: string) => void) {
  useEffect(() => {
    if (!token) return;
    const load = () => getSharedState(token).then((s) => useCity.getState().setSnapshot(s))
      .catch((e: Error) => setErr(e.message));
    load();
    const t = window.setInterval(() => { if (visible()) load(); }, 5000); // read-only refresh
    return () => window.clearInterval(t);
  }, [token, setErr]);
}

function useDebugHook(mode: Mode) {
  // Read by the acceptance tests: everything here is derived from the store.
  useEffect(() => useCity.subscribe((st) => {
    const s = st.snapshot;
    const states: Record<string, number> = {};
    s?.agents.filter((a) => a.department_id).forEach((a) => {
      const k = windowState(a); states[k] = (states[k] ?? 0) + 1;
    });
    window.__city = {
      mode, lastEventId: st.lastEventId, windows: states,
      envelopes: st.active.filter((e) => e.kind === "envelope").length, flown: st.flown,
      queued: st.queue.length, beams: st.active.filter((e) => e.kind === "beam").length,
      rings: st.active.filter((e) => e.kind === "ring").length,
      walkers: st.active.filter((e) => e.kind === "walker").length, // ADR-130
      walkerIds: st.active.flatMap((e) => (e.kind === "walker" ? [e.agentId] : [])),
      staffed: s?.departments.filter((d) => d.staffed).map((d) => d.key) ?? [],
      inbox: s?.inbox.approvals.length ?? 0, demo: s?.demo ?? false,
    };
  }), [mode]);
}

export function App() {
  const [auth, setAuth] = useState<SignIn | null>(null);
  const [mode] = useState<Mode>(() => pickMode());
  const listView = useCity((st) => st.listView);
  const toggle = useCity((st) => st.toggleList);
  const demo = useCity((st) => st.snapshot?.demo ?? false);
  const has = useCity((st) => !!st.snapshot);
  const signInEl = useRef<HTMLDivElement>(null);
  const [share] = useState<string | null>(() => new URLSearchParams(location.search).get("share"));
  const [shareErr, setShareErr] = useState("");
  const replaying = useCity((st) => !!st.replay);
  const replayDay = useCity((st) => st.replay?.day ?? null);
  const client = useCity((st) => st.snapshot?.client);
  useEffect(() => { useCity.setState({ shareToken: share }); }, [share]);
  useShared(share, setShareErr);
  useEffect(() => {
    if (share) return; // client view: no sign-in
    startAuth(() => signInEl.current).then(setAuth)
      .catch((e: Error) => setAuth({ kind: "error", message: `Sign-in couldn't start (${e.message}).` }));
  }, []);
  useLive(!share && auth?.kind === "ready");
  useDebugHook(mode);
  const showList = mode === "list" || listView;

  if (share && shareErr) {
    return <div className="signin"><h1>JAXON OS</h1><p className="err" role="alert">{shareErr}</p></div>;
  }
  if (!share && auth?.kind !== "ready") {
    return (
      <div className="signin">
        <h1>JAXON OS</h1>
        <div ref={signInEl} />
        {auth?.kind === "error" && <p className="err" role="alert">{auth.message}</p>}
        {auth?.kind === "manual" && (
          <form onSubmit={(e) => {
            e.preventDefault();
            const f = new FormData(e.currentTarget);
            manualSignIn(String(f.get("token")), String(f.get("tenant")));
            setAuth({ kind: "ready" });
          }}>
            <label>Token <input name="token" id="token" autoComplete="off" /></label>
            <label>Tenant <input name="tenant" id="tenant" autoComplete="off" /></label>
            <button id="go" type="submit">Enter the city</button>
          </form>
        )}
      </div>
    );
  }
  return (
    <div className={`app mode-${mode}`} data-mode={mode} data-list={showList ? "1" : undefined}>
      {demo && <div className="demo-banner" role="alert">DEMO DATA — not real activity</div>}
      {client && <div className="client-banner" role="note">CLIENT VIEW · {client.label || client.business} · read only</div>}
      {replaying && <div className="replay-banner" role="status">REPLAY · {replayDay ? new Date(`${replayDay}T12:00:00`).toLocaleDateString([], { weekday: "long", month: "short", day: "numeric" }) : "past 24 hours"} from the event log</div>}
      <Hud />
      {!showList && <EdgeGauges />}
      {!showList && !share && <Breadcrumb />}
      {!showList && !share && <FollowBar />}
      {mode !== "list" && (
        <button className="toggle" id="list-toggle" onClick={toggle} aria-pressed={listView}>
          {listView ? "City" : "List"}
        </button>
      )}
      {mode !== "list" && !showList && <WalkToggle />}
      {!has && <p className="loading">Loading the city…</p>}
      {has && showList && <ListView />}
      {has && mode !== "list" && (
        // stays mounted while the list is shown: no WebGL rebuild, no lost state
        <div className="stage" hidden={showList}>
          <Suspense fallback={<p className="loading">Building the city…</p>}><City mode={mode} /></Suspense>
        </div>
      )}
      {!showList && !share && <a className="nav-console" href="/console">Classic console</a>}
      <Panels />
      <JarvisHud />
      {!share && !replaying && <JarvisCore />}
      {!share && !replaying && <JarvisPanel />}
      {!share && !showList && <ReplayBar />}
      <Ticker />
    </div>
  );
}

/** Street level: glide down the avenues (arrow keys / WASD, or swipe on a phone). */
function WalkToggle() {
  const walk = useCity((st) => st.walk);
  const setWalk = useCity((st) => st.setWalk);
  return (
    <>
      <button className="toggle walk-toggle" id="walk-toggle" aria-pressed={walk}
        onClick={() => setWalk(!walk)}>{walk ? "Fly" : "Walk"}</button>
      {walk && <p className="walk-hint" role="note">↑ ↓ walk · ← → turn at a crossing · swipe on a phone</p>}
    </>
  );
}


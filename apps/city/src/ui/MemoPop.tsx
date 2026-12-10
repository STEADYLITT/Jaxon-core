// ADR-220: a new approval pops up as a memo for Steady; his yes shows Jackson's runner
// carrying it to the building that will do the work. Only real events from the log: the
// memo is the newest approval.requested, the delivery the newest approved decision.
import { useEffect, useState } from "react";

import { headline, setWalkerCap, MAX_WALKERS, MAX_WALKERS_LOW } from "../lib/effects";
import { useCity } from "../lib/store";
import type { CityEvent } from "../lib/types";

export const MEMO_MS = 120_000;
export const DELIVERED_MS = 9_000;
const KEY = "city-calm";

export function calmSaved(): boolean {
  try { return localStorage.getItem(KEY) === "1"; } catch { return false; }
}

/** Couriers allowed at once for this screen: none with reduced motion, few on phones. */
export function courierCap(mode: string, calm: boolean): number {
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (calm || reduced) return 0;
  return mode === "high" ? MAX_WALKERS : MAX_WALKERS_LOW;
}

export function latest(ticker: CityEvent[], now: number): { memo: CityEvent | null; done: CityEvent | null } {
  const fresh = (e: CityEvent, ms: number) => now - new Date(e.ts).getTime() < ms;
  const memo = ticker.find((e) => e.type === "approval.requested" && fresh(e, MEMO_MS)) ?? null;
  const done = ticker.find((e) => e.type === "approval.decided" && fresh(e, DELIVERED_MS)
    && (e.payload as Record<string, unknown>)["decision"] === "approved") ?? null;
  // a memo already answered (its decision came later) isn't shown again
  return { memo: memo && done && done.id > memo.id ? null : memo, done };
}

export function MemoPop({ mode }: { mode: string }) {
  const ticker = useCity((st) => st.ticker);
  const [now, setNow] = useState(() => Date.now());
  const [hidden, setHidden] = useState<number | null>(null);
  const [calm, setCalm] = useState(calmSaved);
  useEffect(() => { setWalkerCap(courierCap(mode, calm)); }, [mode, calm]);
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 3000); return () => window.clearInterval(t); }, []);
  const { memo, done } = latest(ticker, now);
  const p = (e: CityEvent) => e.payload as Record<string, unknown>;
  const str = (e: CityEvent, k: string) => (typeof p(e)[k] === "string" ? (p(e)[k] as string) : "");
  const toggle = () => {
    const v = !calm;
    try { localStorage.setItem(KEY, v ? "1" : "0"); } catch { /* not saved: this visit only */ }
    setCalm(v);
  };
  return (
    <>
      <button className="calm-toggle" id="calm-toggle" aria-pressed={calm} onClick={toggle}
        title="Reduce motion: no walking couriers">{calm ? "Motion: calm" : "Motion: on"}</button>
      {memo && hidden !== memo.id && (
        <div className="memo-pop" id="memo-pop" role="alert" data-event={memo.id}>
          <p className="mp-k">NEW MEMO FOR YOU</p>
          <p className="mp-t">{headline(str(memo, "question") || str(memo, "title") || "Jackson needs your yes")}</p>
          <div className="mp-row">
            <a className="mp-go" href="/console#approvals">Open approvals</a>
            <button className="mp-x" onClick={() => setHidden(memo.id)}>Later</button>
          </div>
        </div>
      )}
      {done && !memo && (
        <div className="memo-pop delivered" id="memo-delivered" role="status" data-event={done.id}>
          <p className="mp-k">APPROVED</p>
          <p className="mp-t">Jackson's runner is taking it to the building that does the work. Its job status updates as it runs.</p>
        </div>
      )}
    </>
  );
}

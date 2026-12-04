import { useEffect, useMemo, useState } from "react";

import { useCity } from "../lib/store";

/** ADR-159: the first real sale, from a verified event only (a provider-verified
 *  `revenue.recorded` marked first_sale by the server). Confetti and the amount; no sound,
 *  ever. Reduced motion: the banner without the confetti. */
const COLORS = ["#ffd166", "#39ff88", "#00e5ff", "#ff3df2", "#ffffff"];
const PIECES = 90;
const SHOW_MS = 20_000; // paused while the pointer is on it

const SOURCE: Record<string, string> = { whop: "Whop", shopify: "Shopify", stripe: "Stripe" };

export function FirstSale() {
  const c = useCity((st) => st.celebrate);
  const dismiss = useCity((st) => st.dismissCelebrate);
  const [hold, setHold] = useState(false);
  useEffect(() => {
    if (!c) return;
    const t = hold ? 0 : window.setTimeout(dismiss, SHOW_MS);
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") dismiss(); };
    window.addEventListener("keydown", key);
    return () => { window.clearTimeout(t); window.removeEventListener("keydown", key); };
  }, [c, dismiss, hold]);
  // deterministic from the event id: the same sale always draws the same confetti
  const pieces = useMemo(() => {
    if (!c) return [];
    let seed = c.eventId * 9301 + 49297;
    const rnd = () => { seed = (seed * 9301 + 49297) % 233280; return seed / 233280; };
    return Array.from({ length: PIECES }, (_, i) => ({
      i, left: rnd() * 100, delay: rnd() * 1.6, dur: 2.6 + rnd() * 2.4,
      drift: (rnd() - 0.5) * 30, rot: rnd() * 720, color: COLORS[i % COLORS.length]!,
      w: 6 + rnd() * 6,
    }));
  }, [c]);
  if (!c) return null;
  const amount = `$${(c.amountCents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  return (
    <div className="first-sale" id="first-sale" role="status" aria-live="polite"
      data-event={c.eventId} data-source={c.source} onClick={dismiss}
      onPointerEnter={() => setHold(true)} onPointerLeave={() => setHold(false)}>
      <div className="fs-confetti" aria-hidden="true">
        {pieces.map((p) => (
          <i key={p.i} style={{ left: `${p.left}%`, background: p.color, width: p.w,
            height: p.w * 0.45, animationDelay: `${p.delay}s`, animationDuration: `${p.dur}s`,
            ["--drift" as string]: `${p.drift}vw`, ["--rot" as string]: `${p.rot}deg` }} />
        ))}
      </div>
      <div className="fs-card">
        <p className="fs-k">FIRST REAL SALE</p>
        <p className="fs-amt">{amount}</p>
        <p className="fs-src">
          Verified by {SOURCE[c.source] ?? c.source}
          {c.at ? ` · ${new Date(c.at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}` : ""}
        </p>
        <p className="fs-hint">Tap to close</p>
      </div>
    </div>
  );
}

/** The HUD badge: once there is a first real sale, it stays on screen. */
export function FirstSaleBadge() {
  const fs = useCity((st) => st.snapshot?.first_sale ?? null);
  if (!fs) return null;
  return (
    <div className="fs-badge" id="fs-badge" title="Your first real sale, from a verified event">
      First real sale: ${(fs.amount_cents / 100).toFixed(2)}
      {fs.at ? ` · ${new Date(fs.at).toLocaleDateString([], { month: "short", day: "numeric" })}` : ""}
    </div>
  );
}

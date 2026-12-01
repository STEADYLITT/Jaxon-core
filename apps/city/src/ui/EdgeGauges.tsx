// Edge telemetry (ADR-111): thin gauges along the screen edges, each one a real number from
// the snapshot. Cyan = normal, amber = needs attention, green = good, red only for failures.
import { useCity } from "../lib/store";

interface Gauge { key: string; label: string; value: string; pct: number; tone: "cyan" | "amber" | "green" | "red" }

export function gauges(s: NonNullable<ReturnType<typeof useCity.getState>["snapshot"]>): Gauge[] {
  const h = s.hud;
  const out: Gauge[] = [];
  const online = h.agents_total ? h.agents_online / h.agents_total : 0;
  out.push({ key: "online", label: "AGENTS ONLINE", value: `${h.agents_online}/${h.agents_total}`,
    pct: online, tone: online >= 0.9 ? "cyan" : "amber" });
  const finished = h.done_today + h.failed_today;
  out.push({ key: "success", label: "TASKS OK TODAY",
    value: finished ? `${h.done_today}/${finished}` : "none yet",
    pct: finished ? h.done_today / finished : 0,
    tone: h.failed_today > 0 ? "red" : finished ? "green" : "cyan" });
  const ai = s.ai_spend;
  if (ai && ai.budget_usd) {
    const p = Math.min(1, ai.month_usd / ai.budget_usd);
    out.push({ key: "ai", label: "AI BUDGET USED", value: `${Math.round(p * 100)}%`, pct: p,
      tone: ai.guard_on ? "amber" : "cyan" });
  }
  if (h.waiting_on_yes !== undefined) {
    out.push({ key: "yes", label: "WAITING ON YOU", value: String(h.waiting_on_yes),
      pct: Math.min(1, h.waiting_on_yes / 10), tone: h.waiting_on_yes ? "amber" : "cyan" });
  }
  return out;
}

export function EdgeGauges() {
  const s = useCity((st) => st.snapshot);
  const share = useCity((st) => st.shareToken);
  if (!s || share) return null;
  const g = gauges(s);
  return (
    <div className="edge-gauges" aria-label="Telemetry">
      {g.map((x, i) => (
        <div key={x.key} className={`eg eg-${i % 2 ? "r" : "l"} tone-${x.tone}`} data-gauge={x.key}
          style={{ top: `${32 + Math.floor(i / 2) * 18}%` }}>
          <span className="eg-bar"><span style={{ height: `${Math.round(x.pct * 100)}%` }} /></span>
          <span className="eg-txt"><b>{x.value}</b><small>{x.label}</small></span>
        </div>
      ))}
    </div>
  );
}

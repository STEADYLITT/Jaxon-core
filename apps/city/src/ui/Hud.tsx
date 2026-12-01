import { useCity } from "../lib/store";

const usd = (n: number) => `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export function Hud() {
  const s = useCity((st) => st.snapshot);
  if (!s) return null;
  const h = s.hud;
  const items: [string, string, string][] = [
    ["online", "Agents online", `${h.agents_online}/${h.agents_total}`],
    ["flight", "Tasks in flight", String(h.tasks_in_flight)],
    ["done", "Done today", String(h.done_today)],
    ["failed", "Failed today", String(h.failed_today)],
    ["spend", "Spend today", usd(h.spend_today_usd)],
  ];
  if (h.revenue_today_usd !== null) items.push(["revenue", "Revenue today", usd(h.revenue_today_usd)]);
  const ai = s.ai_spend; // ADR-087: real model spend vs MODEL_MONTHLY_BUDGET_USD
  if (ai) items.push(["ai", ai.guard_on ? "AI budget 80%: paused" : "AI today · month",
    `${usd(ai.today_usd)} · ${usd(ai.month_usd)}${ai.budget_usd ? `/${usd(ai.budget_usd)}` : ""}`]);
  return (
    <header className="hud" aria-label="City status">
      {items.map(([k, label, v]) => (
        <div key={k} className={`stat ${k}${k === "ai" && ai?.guard_on ? " hot" : ""}${k === "failed" && h.failed_today === 0 ? " zero" : ""}`} data-stat={k}>
          <span className="v">{v}</span><span className="k">{label}</span>
          {k === "ai" && (
            <a className="spend-link" id="hud-spend-link" href="/console#spend">What did I spend on? →</a>
          )}
        </div>
      ))}
    </header>
  );
}

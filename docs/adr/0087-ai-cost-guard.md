# ADR-087: Daily AI cost guard

## Context
Steady wants:
- today's and month-to-date AI spend against `MODEL_MONTHLY_BUDGET_USD`, shown in the City HUD and on the morning page;
- non-essential agents paused automatically at 80% of that budget, with an alert.

## Decision
- **Spend.** Spend comes only from real `ModelUsage` rows: today (from UTC midnight) and this month, against `MODEL_MONTHLY_BUDGET_USD` (default 20, as before).
  - **City HUD:** an "AI today · month" tile (`$x · $y/$budget`), shown under the LIVE list on the phone. It turns amber and reads "AI budget 80%: paused" once the guard is on.
  - **Morning page and email:** an "AI SPEND: today … · this month … of … (n%)" line, plus a note when the guard is on.
- **At 80%, non-essential work is held.**
  - **What counts as non-essential:** idea scans, research, content, video, voice, ad drafts, the weekly plan, the Agent Factory, store/site/course builds, offer drafts, follower snapshots. Their tasks wait in the queue.
  - **What keeps running:** Steady's own commands, money and customer work (Whop sales, receipts, invoices, refunds, interrupts), and approved Launch steps.
  - One alert per month (ticker and red letters) says how many agents are paused and how to lift it.
- **It lifts by itself.** The hold is applied where the worker picks up tasks, so it ends when spend drops back under 80% (a new month, or Steady raising the budget).
  - Agents' own status is never changed. The database only lets the owner resume a paused agent, and that rule stays.
  - Anything Steady paused himself stays paused.
- **It doesn't replace the 100% stop.** The existing hard stop on the monthly model budget is unchanged.

## Consequences
- Screenshots: `docs/city-shots/33-cost-guard/`.

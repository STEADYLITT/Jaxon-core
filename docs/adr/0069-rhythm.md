# ADR-069: Rhythm — the Brain's week, the morning page, top stats (operating model, phase 3)

## Context
Steady's spec (§5):
- Weekly, each company's CEO assigns tasks to each chief.
- Every morning, an emailed page covers what came in, what went out, the numbers, and what is waiting on Steady.
- Top stats per business: revenue, humans, AI agents, and items waiting on Steady's yes.

## Decision
- **Weekly plan** (`weekly_plan`, City: The Brain). It is turned on from Companies, runs at once, then every Monday at 07:00 UTC. For each active company the Brain gets that week's **real** numbers:
  - KPIs: revenue, refunds, spend, model spend, leads, pipeline, posts, members, churn, open tickets, overdue invoices, tasks, launches, interrupts;
  - a 30-day P&L from real rows (null when there are no sales);
  - the company's knowledge pages.

  It writes 1–3 goals and 1–3 measurable tasks per chief, stored in `weekly_plans` (migration 0032, one per company per week).
  - **Only the live model plans.** With a MOCK model the week is stored as *skipped* with the reason. No invented goals (Rule Zero).
  - Each task has **Start**: a plan run for that company, governed by policy like any other run.
- **SOP Writer** adds one `/operations` page per finished venture, "How we ran: …". It lists each real step with its status, reasons for skipped or failed steps, and no model.
- **Morning page.** The morning brief (ADR-061) now opens with each company's page:
  - came in: sales, new leads, tickets (24h);
  - went out: posts, emails, tasks done;
  - numbers: revenue over 30 days;
  - waiting on your yes, with the open interrupts.

  The console shows the same page under Companies.
- **Tax Prep**: a per-company, month-by-month CSV of real revenue, refunds, tool/ad spend and AI model spend. It is an export for the accountant, never a filing.
- **Top stats** (from phase 1) show on every company card.
- **Agents now built**: the Brain (weekly), Finance Manager (weekly P&L), SOP Writer, Tax Prep, and Morning Reporter (daily brief).
- **Still not built**, and they say so: Help Center and Chat Agent replies, Call Booker (needs a calendar), Proposal Writer records, Upsell Spotter's offer ladder, Cash Forecaster (needs plan prices), Vendor Coordinator (a Human Handoff).

## Consequences
- Each company has a real week and a real morning. Steady sees the plan, can start any task with one click, and gets one page per company each morning.
- Plans exist only when a real model wrote them from real numbers.

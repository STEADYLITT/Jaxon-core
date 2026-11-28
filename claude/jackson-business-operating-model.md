# Jackson business operating model (Steady's spec)

How Jackson runs EACH business. It is layered on top of what exists, filling any missing
step. Every agent is built out with its role, playbook, hands, triggers, real-data KPIs,
escalation and autonomy level. Phased, with one PR per phase and screenshots.

The structure comes from a reel Steady sent ("53 AI agents running a zero human company").
The reel is only an illustrative example; its numbers are fake.

## 1. Every business is its own company in the City
Steady Trades University, Replay Trainer, CSW Trades, Steady Ventures, Atom Labs, SHRED 90,
and every new business Jackson launches.
- **The Brain (AI CEO)** owns weekly goals, company strategy, what matters, handing work
  out, and the numbers.
- **Four chiefs**, with 12 named agents each.
- **The Boss (Steady)** sits above and only appears via Human Handoff.
- **Shared services.** The existing 15 departments become the holding company / shared
  services every business uses.

## 2. The four chiefs
- **AI CMO** (content, brand, ads, growth): Content Manager, Trend Researcher, Writer,
  Video Maker, Voiceover, Publisher, Growth Manager, Ad Writer, Ad Creative, Media Buyer,
  Budget Guard, Lead Capture.
- **AI CRO** (sales, outreach, customer success): Sales Manager, Speed Responder,
  Call Booker, Voice Agent, Follow-Up, Proposal Writer, Success Manager, Onboarding,
  Check-Ins, Upsell Spotter, Review Requester, Win-Back.
- **AI COO** (delivery, operations, support): Operations Manager, Job Starter,
  Project Tracker, Vendor Coordinator, Quality Check, SOP Writer, Support Manager,
  Chat Agent, Phone Support, Ticket Router, Help Center, Escalation.
- **AI CFO** (billing, collections, finance, analytics): Billing Manager, Invoicer,
  Reminder, Payment Matcher, Refund Desk, Subscriptions, Finance Manager, Bookkeeper,
  Expense Watcher, Cash Forecaster, Tax Prep, Morning Reporter.

## 3. Shared layers for each business
- **System of record:** customers.db and knowledge.db.
- **Knowledge layer:** /company /brand /offer /sales /operations /finance /compliance
  /reporting.
- **Servers:**
  - Signal: leads, payments, tickets.
  - Content: videos, voice, ads.
  - Sales: calls, proposals, follow-ups.
  - Agent: heads, workflows, traces.
- **Tests & errors:** usage, scores, approvals.
- **Data & observability:** a trace for every action.
- **Human handoff:** You (the boss), Customers, Vendors.

## 4. What interrupts the loop and escalates
A hot lead replies, an angry customer, an invoice 30 days late, a weird payment, a refund
over the limit, AI credits running low. Everything else runs without Steady.

## 5. Rhythm
- **Weekly:** the CEO assigns tasks to each chief, e.g. CMO "3 before/after reels",
  CRO "call 14 new leads", COO "start job #215", CFO "chase 2 late invoices".
- **Every morning:** an emailed page covering what came in, what went out, the numbers,
  and what's waiting on Steady.
- **Top stats per business:** revenue, human employees, AI agents, and items waiting on
  Steady's yes.

## 6. City display
- Each business is a district: its CEO tower is surrounded by 4 chief towers, and floors
  stack with agents.
- The Jackson Vale holding company sits at the center plaza.
- Glowing lines show work flowing between buildings.
- The "waiting on your yes" counter is always visible.

## Rules
Rule Zero (no fake numbers). Approvals and Launch scopes stay. Agents can't create agents.
No impersonation or fake engagement.

## Queued after: an optional "cheap model lane"
- Claude stays the brain: CEO decisions, plans, and anything customer-facing.
- A model router sends low-stakes bulk tasks (lead sorting/tagging, clip tagging,
  summaries, first drafts) to an OpenAI-compatible endpoint running an open-source model
  (Ollama / Hermes).
- Configured by `LOCAL_MODEL_BASE_URL` + `LOCAL_MODEL_NAME`, plus optional
  `LOCAL_MODEL_API_KEY`.
- If the endpoint is unset or unreachable, it falls back to Claude automatically and logs
  it.
- Per task, Finance shows which model ran and the cost saved.
- A Test button on Connections.
- Steady's Ollama runs on his PC, so it is only available while the PC is on. Document how
  to expose it safely (e.g. a tunnel with an API key), or run it on a small GPU host later.

## Build phases
| Phase | What | ADR |
|---|---|---|
| 1 | Companies, the org (Brain, 4 chiefs × 12 agents) with role, playbook, hands, triggers, real KPIs, escalation and autonomy (enforced by policy); knowledge layer; servers; Human Handoff; console Companies page | 067 |
| 2 | Signal server (support tickets, invoices, refund requests) and the six interrupts, feeding the "waiting on your yes" counter | 068 |
| 3 | Rhythm: the Brain's weekly assignments to each chief, the per-business morning page, top stats | 069 |
| 4 | City districts: a CEO tower plus 4 chief towers per company, Jackson Vale plaza, work-flow lines, the yes counter | 070 |
| 5 | Cheap model lane | 071 |

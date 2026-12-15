# ADR-240: Jackson as CEO: one board, and hands that check themselves

## Context
Dec 15, Steady (voice): Jackson should act as his CEO and CFO. It should find
opportunities, pitch them the Jarvis way ("Hey Steady, I found ..."), give one list of every
hand an idea needs, then run the business with its own agents and report weekly. He also
wants one simple screen that shows the work as a live workflow. His complaint: "we ran a
test, I hit approve, and then that's it. Nothing happens."

Most of this was already built: the daily idea scan (ADR-061/091), Idea to Launch with a
Needs List (ADR-215), the influencer playbook (ADR-216), approvals as jobs (ADR-217), the
setup wizard (ADR-218), one standing approval per launch (ADR-219), and the company org of
a Brain plus 48 agents (ADR-067-071).

Production logs since Dec 9 show why it stalled. Steady pressed EXECUTE on an idea on
Dec 11. That gave a standing approval and a launch kit whose setup rows wait for a Done tap.
No Done was ever tapped (zero POSTs to /app/kits), although most of the keys those rows
check were already set in Railway. The launch waited for taps nobody knew were needed.

The same logs were unreadable for a second reason: every request printed about 60 lines of
"--- Logging error --- cannot unpack non-iterable NoneType object". The secret filter
(ADR-148) set `record.args = None`, and uvicorn's access formatter unpacks those args.

## Decision
1. **Hands check themselves.** A kit sweep runs in the API process every
   `KIT_SWEEP_SECONDS` (600). It uses the app role, the same rights as a Done tap: the
   worker's role can't write kits or start launches, by design. It skips stopped tenants.
   - It runs the same read-only check as Done on rows Jackson can check (connector checks
     in the read-only set, the Upload-Post profile link), but only when every Railway
     variable the row names is set.
   - A failed check is retried at most every 30 minutes. A row Steady never touched stays
     "not started" when its check fails, with the reason kept.
   - When the last required row turns green under a standing approval, the kit starts or
     resumes its launch through the same `_settle` path. Audit events carry `auto: true`.
   - Rows only Steady can do (an account, a link, a purchase) still wait for him.
2. **The CEO board** (`GET /tenants/{t}/app/ceo`, members read; console tab "CEO"):
   - **Pitches**, ranked by the scan's own odds. BEST is the top idea at 60% or more (only
     one); GOOD is 40% or more; SKIP is under 40%; UNSCORED has no odds yet. An idea with
     a kit shows IN PROGRESS. Real-estate BUYs from the daily run are pitched too.
   - **Hands**: every connection, LIVE / MOCK / ERROR, with what stops without it. Names
     only.
   - **What I need from you**: every open required row across open kits, once each, with
     its steps and Railway names. Rows Jackson checks himself are marked.
   - **Businesses as workflows**: Idea -> Hands x/y -> Approved -> Running (jobs in the
     last 24h) -> Results (the launch ledger's real sales, revenue, spend and posts). It
     also shows the company agents that ran the work this week and the latest jobs.
     Published posts show their platform and post id; no link is made up.
   - The count waiting on Steady's yes, and whether the daily scan is on.
3. **Logging fixed.** The filter redacts the message and each argument in place and keeps
   the args' shape. It never collapses `uvicorn.access` records.

## Not changed (on purpose)
- Posting still goes through the weekly Preview (ADR-219). Spend still needs his yes and
  stays inside the caps. Accounts on social platforms and accepting terms are his.
  Outreach stays targeted and compliant.
- "Agents can't create agents" (operating model): Jackson staffs a business from the
  48-role catalog. He does not write new agent code.

## Next (proposed, not built)
- A per-launch "auto-post what passes every rule" switch, off by default, that only
  Steady can turn on.
- A marketing loop for his existing businesses (notary, contracting, AI services, Steady
  University), with opt-outs and Do-Not-Call checks.
- One real opportunity run end to end on the board.

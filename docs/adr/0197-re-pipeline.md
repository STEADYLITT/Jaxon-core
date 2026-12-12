# ADR-197: Real Estate daily pipeline run and stage board

## Context
Steady wants Jackson to work as a real estate team that buys houses, with one pipeline from a
list to a contract that he can see stage by stage. Each stage should show real counts and real
costs. The pieces exist on their own: the Lead Hub (ADR-192), the analyzer and comps
(ADR-186/190), the trace queue (ADR-193), outreach drafts (ADR-194) and the Deal Desk
(ADR-188).

## Decision
`re_pipeline.py`, three routes under `/app/re/pipeline`, and a **Real Estate Pipeline**
card on Home placed right after the morning brief.

**Stages.** There are 13 columns:
1. Leads in
2. Unique addresses
3. Analyzed
4. Scored 50+
5. Skip traced
6. Passed compliance
7. Outreach queued
8. Approved
9. Sent
10. Replied
11. Appointments
12. Offers
13. Contracts

Each count is a real row:
- a lead;
- a traced contact;
- a seller draft (by its Preview status);
- an outcome a person logged, with each lead counted once per stage.

Each column also shows the money actually spent at that stage. Costs come from a cost
ledger (`re:cost:`) that only a paid step writes. No paid step exists yet, so every column
shows $0. Cost per lead and cost per contract appear only when there is spending to divide.

**Daily run.** `POST /pipeline/run` runs it when Run is pressed. It also runs automatically
once a day: the first time an owner or admin opens Home with leads, the card sends
`{"auto": true}`. It runs in the API, not the background worker, because the worker's
database role may add memory rows but never rewrite them, and the run updates leads. It does
the free steps only, and records what each one did (`re:run:<date>`):
- counts what came in today and the stacked leads;
- proposes ARV from public sold comps (Philadelphia), with a note when the public site
  doesn't answer;
- re-scores every lead;
- puts up to 5 leads scoring 50 or more on the manual trace queue;
- checks traced contacts against the contact rules;
- drafts up to 10 letters into Preview, for contacts with a mailing address of record;
- counts the drafts waiting for Steady's yes.

The run never buys data, never runs a paid provider, and never sends, calls or mails.
Global Stop blocks it.

**Outcomes.** `POST /pipeline/outcome` records sent, replied, appointment, offer, contract
or dead for one lead. Each outcome has a channel and a date; dates in the future are refused.
Offers and contracts on the Deal Desk are shown beside the board, not added into it, so
nothing is counted twice.

Viewers can read the board; only owners and admins run it or log outcomes. Both actions are
audited.

## Consequences
- The board starts at zero everywhere and fills only from real work.
- ADR-198 (paid data with a cap) writes to the cost ledger. ADR-199 (compliance gate)
  replaces the contact-rules check behind "Passed compliance". ADR-200 to 202 add sent and
  reply events from email, text, calls and mail.

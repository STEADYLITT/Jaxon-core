# ADR-204: Real Estate outcomes dashboard

## Context
Steady asked for one place that says whether the Real Estate Team is working: leads,
contacted, replied, appointments, offers, contracts, deals closed, cost per lead and per
deal, and the $250k fund tracker, with real numbers only.

## Decision
`re_outcomes.dashboard()` and `GET /app/re/outcomes` (any member). A Home card
"REAL ESTATE OUTCOMES" sits under the pipeline board (ADR-197).

- **Funnel:** leads (unique, not dismissed, from the Lead Hub), contacted (a "sent"
  outcome: mailed, emailed, texted or called, written by ADR-200 to ADR-202 or logged by a
  person), replied, appointment, offer, contract (logged outcomes), closed (Flip Deal Desk
  deals in "sold"). Each lead counts once per stage; each step shows its % of the one before.
- **Money:** pipeline costs from paid steps (ADR-198, ADR-202) plus marketing spend Steady
  recorded after paying (ADR-188, ADR-203). Cost per lead, contact, appointment, contract
  and closed deal is `None` (shown "—") until the count is at least 1. Profit on closed
  deals is only sale minus buy minus rehab from the actuals entered on the Deal Desk.
- **Channels:** contacted, replied, appointments and reply rate per channel; a channel with
  nothing logged has no row.
- **Lists:** per Lead Hub list type, its leads and how many were contacted, replied, set an
  appointment and went under contract. A lead on several lists counts for each.
- **Last 8 weeks:** leads by the day they were added; contacted, replied, appointment and
  contract by the first day each happened for that lead.
- **Fund:** the Deal Desk fund (ADR-188): made available, committed, deployed, available,
  returned, over-committed. "$0 everywhere" until the amount is entered.

## Consequences
- Read-only: nothing is sent, bought or changed by this page.
- No estimates or projections anywhere; empty means 0 and blanks mean "not enough yet".
- Test: `tests/test_re_outcomes.py`. Screenshots: `docs/console-shots/204-re-outcomes/`.

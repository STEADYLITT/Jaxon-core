# ADR-205: The Real Estate Team as proposed agents, and the "make it real" checklist

## Context
Steady asked for Real Estate agents in the Agent Factory (Deal Finder, Skip Tracer,
Analyst, Outreach, Call Coach, Closer/TC) proposed for his approval, and, at the end of the
Real Estate Team build, a checklist of every key, account and registration needed to make
it real: who does it and the rough cost.

## Decision
`re_agents.py`, a Home card "REAL ESTATE TEAM", and the routes `GET /app/re/team`,
`POST /app/re/team/propose` (owner only) and `PUT /app/re/team/checklist` (owner only).

**The six agents** are DRAFT AgentSpecs (`created_by` "proposal", source "Real Estate Team
(ADR-205)"), proposed once per name; an agent Steady already has is never touched. They
are also proposed at deploy alongside the agency proposals (ADR-137), still as drafts.
- Each works inside the pages already built (Lead Hub, skip trace, analyzer, outreach,
  email, mail, call sheet, Deal Desk) and inherits their gates. Their instructions carry
  Rule Zero (no invented comps, owner data, numbers), drafts only, the compliance gate, and
  "[BRACKETS] for the lawyer".
- They appear as ADR-145 cards in More → Proposed agents with the Real Estate source.
  Outreach, Call Coach, Skip Tracer and Closer/TC are medium risk with the reason
  (homeowners, personal data, AI voice under the TCPA, contracts).
- Nothing runs until Steady taps approve: the sandbox test, tool grants and the active-agent
  cap still apply.

**The checklist** groups: data and skip trace, compliance, email, texts and calls, mail and
marketing, people. Each item has what, who does it, a rough cost and the Railway variable
names it needs.
- "Done" is read only from whether each variable is set (names, never values) and Steady's
  saved settings (data cap, A2P campaign, AI-voice sign-off, postal address, form live,
  marketing budget, agents on).
- What Jackson can't see (DNC registry access, the PA check, the lawyer review, the mail
  vendor) is ticked by the owner; each tick is a new version, the old one superseded.
- The same list, in words, is `docs/RE-MAKE-IT-REAL.md`.

## Consequences
- Nothing is bought, registered, signed or switched on by Jackson; costs are rough and
  marked as such.
- Test: `tests/test_re_team.py`. Screenshots: `docs/console-shots/205-re-team/`.

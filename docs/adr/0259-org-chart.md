# ADR-259: Jackson's org chart, one job per agent

Status: accepted (Dec 19 2026). Steady said on the Dec 18 11:03-11:07 PM call to build it
while he's away and to merge and keep going.

## Context

Steady, Dec 18 (voice): "you have Jackson as the CEO, then you have a marketing team, you
have a marketing manager that manages ... sub managers, and then you have a content manager
that manages those four ... who makes the videos? Who approves the videos, and then where do
the videos go after that? ... There should be at least 100 and some agents." His loop, from
the whiteboard: Offer → Research → Marketing → Sales → Delivery → Data → Retention → back to
Offer, with Budget watching all of them. An agency research pass (Dec 19) added a lead
response desk, positioning, a creative testing lab, search, engagement, tracking,
deliverability, past-customer win-back, referrals, a traffic desk (Jackson HQ) and a
Compliance gate as the last check before anything goes out (Steady OK'd the gate on the
call: "that can be at the end").

## Decision

`org_chart.py` is the one source for the chart:

- Jackson (CEO) → 10 leg heads (the 7 loop legs + Compliance, Jackson HQ and Budget) →
  39 department managers → 6 team leads (big departments only) → 189 workers.
  **245 in all.** 30 workers are checkers (AI checks); 29 have a live action (post, send,
  spend, publish, grant access); 42 reuse an agent already built in a leg module.
- Every department has Where / How / What and a workflow row read from its workers' stages.
- Every worker has one job, what it makes, who approves it (the next checker in its
  department) and where its work goes next (the next worker, or another department).
  Results loop back (e.g. Content results → Research ideas).
- A checker always comes before anything that would go out, and every live action passes
  the Compliance gate last (tests enforce both).

`org_work.py` runs a worker for one offer: Claude does the job when the thinking model is
connected and inside the monthly AI budget and `ORG_DAILY_RUNS` (default 300 a day);
otherwise a template that says so. Checkers run fixed checks (house rules, the risk line on
trading offers, the offer link). The Compliance gate (`gate()`) adds brand (no Base44),
email law (unsubscribe line) and the FTC rule on AI people shown as real customers. Each
piece is a memory row `org:work:<offer>:<worker>`. Nothing posts, sends, publishes, books,
charges or spends.

Marketing-only (ADR-258) still holds: Offer, Research, Marketing, Compliance, HQ and Budget
run; Sales, Delivery, Data and Retention are built and shown but parked until
`JACKSON_MODE=full`. Veo defaults to 15-second videos (two a day = $12, inside the $15 cap;
two 20-second videos would be $16).

The console's Org chart view (`#org`, linked from the Marketing screen) shows the whole
chart, lets Steady pick an offer and run a worker or a whole department, and shows each
worker's latest draft and its gate result.

| Leg | Head | Departments (workers) |
|---|---|---|
| Offer | Offer Manager | Offer Sheet Manager (4); Packaging Manager (7); Positioning Manager (4); Checkout Manager (4) |
| Research | Research Manager | Audience Manager (4); Competitor Manager (5); Trend Manager (3); Ideas Manager (5) |
| Marketing | Marketing Manager | Content Manager (16); Email Manager (6); Ads Manager (6); Landing Page Manager (6); Creative Testing Manager (5); Search Manager (4); Engagement Manager (5) |
| Sales | Sales Manager | Cold Email Manager (7); Lead Response Manager (5); Booking Manager (6); Checkout Sales Manager (4); Follow-up Manager (4); Deliverability Manager (4) |
| Delivery | Delivery Manager | Onboarding Manager (5); Access Manager (5); Support Manager (4); Proof Manager (7) |
| Data | Data Manager | Revenue Manager (3); Ad Spend Manager (3); Conversion Manager (3); Tracking Manager (4) |
| Retention | Retention Manager | Upsell Manager (4); Retention Follow-up Manager (5); Community Manager (5); Win-back Manager (6); Referral Manager (5) |
| Compliance | Compliance Manager | Compliance Gate Manager (6) |
| Jackson HQ | Traffic Manager | Traffic Manager (4) |
| Budget | Budget Manager | Caps Manager (2); Spend Tracking Manager (2); Alerts Manager (2) |

## Not done

- Live actions are not wired to their platforms here; each one stays a draft that waits for
  Steady's yes, and the keys it would need are listed by name on the chart.
- Workers marked "drafts agent" have no dedicated code beyond `org_work`; workers marked
  "existing agent" also have their leg module's own board.

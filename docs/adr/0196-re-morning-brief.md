# ADR-196: Real Estate morning brief on Home

## Context
Steady wants one look each morning: new leads, the best deals, sheriff sales this week,
the pipeline and the fund ($250k investor money and $50k marketing, arriving Dec 8). All
the pieces exist (ADR-186 to 195); this puts them on one card.

## Decision
`re_brief.py`, `GET /app/re/brief`, and a **Real Estate This Morning** card on Home, placed
first among the real-estate cards.
- Numbers: new leads (since yesterday), total leads, sheriff sales in the next 7 days,
  deals in the pipeline.
- **Do next**, up to six, built from the data: import a list if there are none; each
  sheriff sale this week ("confirm it's still on the county's list"); type ARV and rehab
  on the top lead if it has none; owners waiting to be traced; drafts waiting in Preview;
  enter the $250k and the $50k when they arrive; record the PA licensee for wholesale.
- Best five deals with score and verdict (or "type ARV and rehab"); sheriff sales this
  week; pipeline by stage; trace queue counts; the fund and marketing lines from ADR-188
  ($0 until entered).
- **Needs your yes**: the paid services this would use (skip trace API, comps data outside
  Philadelphia, DNC registry access, texting, direct mail, ads budget, a lawyer), with the
  keys they need and "check pricing" for the cost. None is added.
- Viewers can read it.

## Consequences
- The morning starts from real rows only. Nothing on the card spends, sends or buys.

# ADR-075: Jackson's Opportunities view, finished (City v2 brief)

## Context
An audit against Steady's City v2 brief found that most of Jackson's Opportunities view already existed (ADR-061): the message feed, the daily directive, the KPI tiles, the activity feed, the daily and on-demand scans, scored, sourced and deduped ideas with evidence and economics, Simulate / Plan / Propose Launch, MOCK sources labelled with the key that makes them real, the top-3 morning email through Resend, and the City board.

Two gaps were left:
- The "quick buttons" were only page links.
- The City's holographic board could be looked at but not acted on.

## Decision
- **Quick buttons that act.** On Jackson's home:
  - **Simulate top idea** and **Plan top idea** start real runs, exactly like the idea card buttons.
  - **Preview morning email** shows the exact text the morning email would carry right now: the top 3 sourced ideas, what Jackson needs from Steady, and each company's page. `GET /ideas/brief/preview` builds it. It sends nothing and says MOCK, naming `RESEND_API_KEY` and `RESEND_FROM`, until both are set.
  - Links to the City, Tasks and Analytics stay.
- **The board acts in the City.** Clicking the plaza's Opportunities board opens a panel listing Jackson's top ideas, each with:
  - its probability, its source count, its monthly profit (only when its numbers are sourced), its thesis and its evidence links;
  - **Simulate** and **Plan**, which start real `/commands` runs;
  - **Propose Launch**, which creates a *proposed* venture. Steady still approves its scope and budget once. Nothing is spent, sent or published from the City.
  - An idea without a step plan links to the console; real estate stays research only.
- The City snapshot's board entries gain `thesis`, up to 3 `evidence` URLs, `has_plan` and `research_only`. Every value comes from the Opportunity row (Rule Zero).

## Consequences
- Screenshots: `docs/city-shots/21-opportunities/`.

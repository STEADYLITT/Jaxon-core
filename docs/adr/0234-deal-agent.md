# ADR-234: the deal agent: offers by strategy, a deal score, a comp check, six sheriff feeds

## Context
Jackson called every lead BUY, PASS or MAYBE with one max offer (the 70% rule). Paid tools
such as PropStream, DealMachine, Privy and REsimpli show more on each property: what to pay
for each exit, a ranking, how good the comps are, and alerts for new deals. The Deal Finder
read three county sheriff lists (Dauphin, Cumberland, Franklin) while York, Lancaster and
Perry now publish theirs on the same CountySuite software.

## Decision
`re_deal.enrich` runs on every verdict from `re_verdict.judge` (the call, lines and numbers
it already had are unchanged) and adds:
- `offers`: the most to pay by exit, each with what it assumes and whether today's price works.
  - Flip, 70% rule: 0.7 x ARV - rehab (the existing max offer).
  - Flip, $20,000 profit: the highest price (to $500) where `flip.analyze` still shows
    $20,000, with Pennsylvania closing, holding and selling costs from `pa_defaults`.
  - Wholesale: the 70% number less a $10,000 assignment fee (PA Act 52 note: a licence or
    disclosure may be needed).
  - Rental / BRRRR: the price where a 75% refinance of ARV pays back price, rehab and buying
    costs. Not a lender quote.
  - `best` and `best_line`; a priced PASS whose flip fails but another exit works gets
    `other_exit`.
- `deal_score` 0-100 and `grade` A-F with `score_parts`: profit 35, return on cash 20,
  cushion 15, confidence 20, timing 10; likely outbid -15; PASS capped at 30, MAYBE at 45;
  a passed sale is 0.
- `comp_check`: spread (IQR / median $/sqft, 3+ comps), outliers (Tukey 1.5 x IQR, 5+ comps),
  sales in the last 6 months. Wide spread or outliers become risk lines. The ARV is not
  changed by it.
- `card_comps`: each comp with price, date, sqft, $/sqft, miles, sold or asking, outlier.
- `next_steps`: title search and drive-by for sheriff leads, comps, ceiling.
Home ranks BUYs by `rank_key` (winnable first, then score, then profit) and shows the grade,
best exit and a folded deal card. The Deal Finder reads York, Lancaster and Perry too.
The daily run saves `re:alerts:<date>`: BUYs scoring 60+ that were not BUYs on the last run.
Home and the brief show the line. Nothing is sent.

## Guardrails
ARV, rehab and every offer are labelled estimates. No paid source is called; RentCast use is
unchanged. Nothing is bid, sent, bought or offered. Adams stays paste-only (online auction).

## Tests
`test_re_deal.py`: every exit and its math, the profit-target price, a PASS that works as
another exit, score caps and outbid penalty, ranking, comp outliers and spread, next steps,
alerts naming a new BUY once. `test_re_finder.py`: the six feeds, York/Lancaster/Perry rows
read with the same parser.

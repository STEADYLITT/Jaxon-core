# ADR-236: the profit guard, the cash, the research report and real estate pages

## Context
Steady is new to real estate and has about $250k to buy and rehab with. He asked for Jackson
to make sure he makes a profit, to research a deal as thoroughly as an agent, and for the
Real estate screen to stop being one long page. He can get an agent's MLS login and asked
whether there is an API.

No tool can promise a profit. What software can do is refuse deals whose numbers don't work
on the estimates it has, show every cost, and say what isn't proven yet.

## Decision
`re_guard.py`, the profit guard:
- Counts every cost at a price: the price, buying closing (PA transfer-tax half + title,
  ADR-186 defaults), the rehab plus a contingency (15%), holding for the months owned,
  the investor's return when the money is hers (10%, flat per deal by default: the
  conservative reading; per year is a setting), and selling costs. Each line says why.
- Three checks: profit at least the minimum ($25,000) and the margin at least 10% of the sale
  price; the worst case (sells 10% lower, rehab 30% over, 3 months longer) at least breaks
  even; the cash needed fits what's available.
- Max offer: the highest price in $500 steps that passes all three. With no price (an
  auction) that is the bid limit.
- Decision: NO-GO (with every reason), CHECK FIRST (the numbers pass but the ARV isn't from
  sold comps, the rehab isn't a bid, a sheriff title isn't searched, or the cash isn't set),
  NEED NUMBERS (no ARV or rehab), GO otherwise. "What has to be true" lists the break-even
  sale price, the rehab ceiling, the months and the cost of each extra month.
- The cash: a total Steady enters (or the Flip Deal Desk's investor fund), less a reserve
  (10%) and the money in open Flip Deal Desk deals. Every setting is his, bounded and
  explained.

`re_diligence.py`, the research report on one lead. Every line carries a source and a
confidence (high, medium, low, or missing with how to get it): sold comps adjusted to the
house's size, competition and days on market, a price trend, rent, public records (judgment,
county value, taxes; liens only from a title search), sheriff sale terms from the county
guides (ADR-221), FEMA's flood zone (one free lookup on a button), permits and code, condition
clues in the listing's words, and the rehab split into line items (labelled a plan, not a
bid).

MLS data, the legitimate paths only:
1. An agent exports comps as a CSV; Steady imports it on the deal. Common column names from
   MLS exports are matched. With 3 or more sold comps from the last 12 months the ARV comes
   from them (median price adjusted by $ per sqft) and counts as confirmed.
2. `mls_feed.py`: a Bright MLS RESO Web API (OData, Property resource) client, switched off
   until the broker gets a data license from Bright and BRIGHT_RESO_URL and
   BRIGHT_RESO_TOKEN are set. Untested against Bright until then.
Jackson never signs in to an MLS with a person's login and never scrapes one: sharing a
login breaks MLS rules and puts the agent's license at risk.

The console: `console/repages.js` splits Real estate into Deals (#re), one deal (#re/deal/<id>),
Money, Flips, Buyers, Learn and, for the owner, Team. A real estate login (ADR-224) sees
Deals, Flips and Learn only: the guard shows money, so its routes stay off that login's
allow-list.

The make-it-live checklist gains: the cash, an agent's MLS export, and the Bright feed.

## Consequences
- The guard is only as good as the ARV and rehab it is given; CHECK FIRST says so until an
  agent's comps and a contractor's bid replace the estimates.
- If the $250k is the investor's money, Steady sets the source to investor so every deal
  pays her return before his profit.

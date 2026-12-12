# ADR-228: Find the deal, give the verdict

Status: accepted (December 2026)

## Context

Steady wants one line per deal, not a form: "BUY: 119 E Dauphin St - ARV $X, rehab $Y, max
offer $Z, profit about $P (confidence). Comps: 3 sold nearby (address, price, date,
distance)", or "PASS: reason", or "MAYBE: what is missing". Home should show today's best
deals as BUY cards with the line and the profit, and a Send to investor button that shows
a preview first. ADR-227 made the comps arrive on their own; this decides what they mean.

## Decision

- `re_verdict.judge` makes the call for every lead (sheriff lists, pasted lists), every
  typed address not yet a deal, and every Deal Desk check.
- Max offer = 70% of ARV minus rehab. The price is the list's asking price when there is
  one; a sheriff sale has none, so the max offer is the most to bid and the profit is
  worked out at that bid. The judgment is a lien line, never the price.
- Profit uses the Pennsylvania defaults (transfer tax, title, holding, selling) and the
  scope's middle months, like the Deal Desk.
- BUY: profit at least $20,000 and a max offer of at least $15,000. PASS: the rehab eats
  the ARV, the asking price is over the max offer, or the profit is under $20,000; the line
  says which. MAYBE: no ARV (fewer than 3 comps, RentCast off or refusing, county with no
  free records) or no rehab (no living area); the line says exactly what's missing.
- Confidence: high = 5+ county sale records within 12 months, size-adjusted; medium = 3-4
  of those, or 5+ RentCast listings; low = fewer, sale-price basis, a 24-month look-back, or
  an ARV under RentCast's as-is value (also shown as a risk line).
- Comps in the line: up to 3, each with street, price, date and distance. County records
  are "sold nearby"; RentCast comps are "nearby listings, asking prices (RentCast)", never
  "sold". Every number carries its source and date; the rehab says ESTIMATE.
- Home "Today's best deals" = the top 5 BUYs by profit, each a card with the line and the
  profit, plus the BUY / MAYBE / PASS counts and the top three things the MAYBEs are
  missing. The old score list stays below, folded.
- Send to investor: Preview shows what she would see (price or most to pay, ARV, rehab,
  profit, each with its source), the risks, and runs her protected return gate (ADR-213)
  on those numbers. Approve and send is the only thing that sends: it opens the property
  record, puts the deal on the Deal Desk (a sheriff sale's price = the max bid, labelled)
  and shares it. A MAYBE or PASS can't be sent; a BUY her gate blocks says why in the
  preview and nothing is created.
- The Deal Desk check and its best-deals list show the same line.

## Consequences

- Without RentCast connected (or with it refusing) the Dauphin, Cumberland and Franklin
  sheriff leads stay MAYBE with the reason; York, Adams and Philadelphia get verdicts from
  free county records.
- Thresholds are constants in `re_verdict.py` (MIN_PROFIT, MIN_OFFER).
- Tests: `tests/test_re_verdict.py` with faked comps.

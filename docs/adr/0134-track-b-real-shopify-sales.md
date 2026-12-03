# ADR-134: Track B's real sales are read from Shopify

## Context
Track B sells its product through Shopify's checkout, but Jackson didn't read Shopify orders
("a Shopify sale needs its order webhook or Steady's word"). That was the biggest gap
between the Reality Test and real money.

## Decision
- **The check:** every hour (and on deploy), a read-only task (`reality_sales`) asks
  Shopify for **paid** orders since Track B started, and keeps the ones that include the
  Track B product, with the amount paid for it. It uses `orders(query: "financial_status:paid
  created_at:>=…")` and needs the `read_orders` scope.
- **Recording:** each new paid order becomes one verified sale: a revenue row (actual,
  source `shopify`, reference `shopify:<order>:<product>`), recorded once however often it
  is read. It emits `revenue.recorded`, so Home shows "New sale: $…" and the City lights up
  within seconds of the check.
- **Refusals:** if Shopify refuses (e.g. no `read_orders` scope), the card's "First real
  sale" step says so in plain words.
- **Read only:** nothing in Shopify is changed.

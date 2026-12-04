# ADR-152: First-sale rehearsal (TEST sale)

## Context
Steady asked for a clearly labelled TEST sale button that exercises the whole path a real
sale takes (webhook, then Home, then the City) with a fake event marked TEST that is never
counted as real.

## Decision
- `POST /tenants/{t}/rehearsal/sale` (owner only) builds a $1.00 body of type
  `jackson.rehearsal`. If `WHOP_WEBHOOK_SECRET` is set, it signs the body the way Whop does
  and runs the real signature check (`connectors.whop.check_webhook`). If the secret isn't
  set, that step is shown as skipped, with the words "a real Whop sale would be refused",
  so the rehearsal also tells Steady what is missing.
- The body then goes through the real webhook handler (`handle_event`). The new
  `jackson.rehearsal` branch emits a City event of its own type, `sale.rehearsal`, with
  `test: true` and the label "TEST sale (rehearsal): not real money, never counted".
- It is never counted. Revenue, the first sale, the City's revenue counter and the overnight
  report all read only `revenue.recorded` events and `RevenueEntry` rows, and a rehearsal
  creates neither. If someone posts a signed `jackson.rehearsal` body to the public
  webhook, it gets the same TEST treatment.
- The webhook log keeps one row marked `test`, and the audit log records `rehearsal.sale`.
- Home shows a pop-up: "TEST sale: $1.00. Rehearsal only: not real money, not counted."
  The City fires a grey beam (not the gold revenue beam) on the CEO tower, and the feed
  line reads "TEST sale $1.00 (rehearsal, not real)".
- Console: More → First sale has a **Run a TEST sale** button that shows each step (✓, –
  for skipped, ✗ for failed) and a link to the City.

## Not changed
No payment, no checkout and no Whop API call. Nothing is charged or sent.

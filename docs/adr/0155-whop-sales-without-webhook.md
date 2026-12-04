# ADR-155: Whop sales without the webhook (check every 15 minutes)

## Context
`WHOP_WEBHOOK_SECRET` is not set on the live app, so Whop's webhook is refused and a real
sale would only be seen by the daily Whop sync, up to a day late. Steady asked: while the
secret is missing, check Whop every 15 minutes, count each real sale once, and say so on
Home and the first-sale page.

## Decision
- `whop_sync.mode()`: `off` (no `WHOP_API_KEY`), `poll` (key, no webhook secret),
  `webhook` (both). Settings only; no values are read.
- In `poll` mode the Whop sync's follow-up runs in 15 minutes instead of tomorrow at 11:00
  UTC. These checks are quick: products plus the newest 100 payments, no memberships. A
  full sync (members and every payment) still runs at least once a day. With the secret
  set it goes back to the daily sync, a safety net behind the instant webhook.
- On deploy, a sync already queued for tomorrow is moved up to now in `poll` mode, so the
  15-minute rhythm starts at once.
- Counted once: every Whop sale is one revenue row `whop:<payment id>`, whether the webhook
  or a check sees it first (unchanged, now tested both ways).
- A sale a check finds that was paid in the last 48 hours lights up exactly like a webhook
  sale: one `revenue.recorded` event (marked `found_by: sync`) for Home and the City, and
  the receipt check, thank-you draft and welcome draft. They're queued as follow-ups of the
  sync job, because the worker may not start new runs or read memberships. Older sales from
  the backfill are counted quietly.
- Home's "Do this next" box and the first-sale page (More) say "Sales are checked every
  15 min until the webhook is set. Last checked N min ago." (or that the last check failed,
  with why). `/health` says `sales_check: every 15 min (Whop webhook secret not set)`,
  from settings only, so the live check can confirm the mode without signing in.

## Not changed
No new Whop permissions, nothing sent, posted or charged. The webhook stays the best path:
setting `WHOP_WEBHOOK_SECRET` makes sales instant.

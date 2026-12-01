# ADR-099: The Whop webhook log and Test event

## Context
The Whop webhook now exists in Whop and its secret goes into WHOP_WEBHOOK_SECRET. Steady
wants to see a verified payment or membership light up the City and console within
seconds, and a Test event view: the last webhook received, signature OK or failed, and
why it failed.

## Decision
- Migration 0035: `webhook_receipts` (tenant-scoped, RLS forced; the API can only insert
  and read). One row per call: when, event type and id, signature OK or not, HTTP status,
  the reason, and what Jackson did ("sale", "membership", "already recorded", "ignored").
  Never the body, never the secret.
- `check_webhook` returns the exact reason a call is refused: secret not set, missing
  signature headers, bad or stale timestamp (with how many seconds off), a secret that
  isn't a valid whsec_ value, or a signature that doesn't match (re-copy the secret).
- A verified `payment.succeeded` records the sale once and emits `revenue.recorded`;
  `membership.activated` emits `member.joined`. Both reach the City's event stream and the
  console feed in the same request (no polling delay beyond the page's own refresh).
- `GET /webhooks/whop` returns whether the secret is set, the URL to paste into Whop, and
  the last 15 calls. "Send a test event" (`POST /webhooks/whop/test`, owner only) signs a
  `jackson.test` event with the configured secret and runs it through the same check and
  handler; it changes no data and sends nothing.
- Console: "Whop webhook" under Live data. City: the first card in "Live data →",
  refreshed every 5 seconds.

## Consequences
An unsigned flood would add log rows, but each needs a valid tenant id and stores only a
few short fields.

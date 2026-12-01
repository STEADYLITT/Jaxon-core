# ADR-092: Live tiles read real data from every LIVE connector

## Context
Steady: tiles should show real numbers wherever a connector is LIVE, with when they were
read. Jackson's home tiles only counted local rows (ideas, personas), so a LIVE YouTube,
Shopify or Resend connection showed nothing.

## Decision
`GET /tiles` returns one tile per source, each with a state (LIVE / MOCK / ERROR), values,
a note, the source and `updated_at`:
- YouTube: channel statistics (subscribers, views, videos) for YOUTUBE_CHANNEL_IDS.
- Shopify: productsCount for all, draft and active products. Read only: no mutation.
- Whop: active and lapsed members, sales today and in 7 days, from the Whop rows the sync
  and webhook keep; "updated" is the newest row.
- Resend: the delivery state of the last 100 emails.
- Claude: live calls, cost and drafts by Claude in 24 hours (ADR-090 proof).
- Connections: LIVE / ERROR / MOCK counts from the watchdog's last tests.

Remote reads are cached per tenant for TILE_TTL_SECONDS (600) so page loads don't call the
APIs each time; Refresh forces a read. Not configured = MOCK with the variable; a failed
call = ERROR with the reason and no values (never a made-up number).

The console shows them under "Live data" on Jackson's home; the City opens them from
"Live data →" in the LIVE block.

## Consequences
At most one read per source per 10 minutes per tenant (YouTube channels.list: 1 quota
unit; Shopify: one small GraphQL query; Resend: one list call).

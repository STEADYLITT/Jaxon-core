# ADR-127: Whop sync reads the company, backfills, and runs daily

## Status
Accepted

## Context
Steady: Steady Trades University IS sold on Whop, with real sales from before Jackson
existed, yet the Console showed 0 members and $0. Steady named the company id,
`biz_TLS5MlVYAoxajF`.

## What was wrong (from the code)
1. **No company on the list calls.** A Whop company API key lists memberships, payments,
   products and plans only for a named company (`company_id=biz_...`). The sync named none,
   so it read nothing.
2. **The sync only ran when someone pressed Sync.** There was no backfill on deploy and no
   daily run, so past payments were never imported.
3. **Past sales couldn't be matched to STU.** They carry no Jackson metadata, and no
   product/plan link existed, so even when read they would land on no business.
4. Newer response shapes nest ids (`product: {id}`, `plan: {id}`, `user: {id}`). Only the
   flat `product_id` / `variant_id` / `user_id` were read.

## Decision
- Every list call sends `company_id`: `WHOP_COMPANY_ID` if set, else Steady's company from
  the brief. It also sends `first`/`after` cursors, up to 5,000 rows per list, and no
  optional sort parameters.
- Products are read first. A product whose title matches a business name (either contains
  the other, ignoring case and punctuation) maps its members and payments to that business.
  An unmatched product keeps no business: it counts in totals and never lands on the wrong
  business.
- Nested and flat ids are both read. A payment's period is when it was paid.
- On deploy, a full sync is queued (the backfill of past members and payments), and the
  sync then repeats daily at 11:00 UTC. Rows are recorded once: the webhook and repeated
  syncs never double-count.
- The Whop tile never shows $0.00 as if measured. With no rows it says why: no sync yet,
  the last sync's counts and company, or Whop's own refusal (state ERROR).
- Key permissions to tick in Whop: member:basic:read, payment:basic:read, plan:basic:read,
  product:basic:read, checkout_configuration:create.

## Unverified (said in STATUS)
docs.whop.com isn't reachable from the build session, so the exact parameter and field
names follow the shapes this connector already used. If Whop refuses anything, the tile
shows Whop's exact message.

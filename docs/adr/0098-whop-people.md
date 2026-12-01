# ADR-098: Whop member names and purchase history in the week plan and drafts

## Context
Steady wants the STU week plan and its contact drafts to say who each member is, from
real Whop data only, shown only to Steady, never invented.

## Decision
- Migration 0034: `whop_members` gains `name` and `username` exactly as Whop sends them in
  the member's `user` object (membership sync and webhooks; never overwritten with empty),
  `purchases` (newest first, up to 50: payment id, product, amount, currency, when) and
  `last_paid_at`.
- Every paid payment Jackson records (sync or webhook) joins its member's history once
  (matched by membership id, or by Whop user id).
- `GET /money/week` adds `people` to each contact group (name or @username, purchases,
  total spent, last purchase) only when the caller is the owner; anyone else sees ids and
  a note that names are owner-only. A member Whop sent no name for shows as
  "member <id> (no name from Whop)".
- Contact drafts in Approvals list exactly who they are for: name, purchase count, total
  and last purchase. Approvals are owner/admin only.

## Consequences
No new calls to Whop: names and purchases come from the sync and webhook Jackson already
receives. Emails still aren't available from Whop, so sending stays with Steady.

# ADR-095: Hands-off safety: failed work, key ages, backup check, weekly report

## Context
Steady approved four of the proposals in docs/STATUS.md, all internal (nothing sent,
spent or published). Approval expiry is not built yet, as asked.

## Decision
`GET /safety` (console "Safety" section; City "Safety →"):
1. **Failed-work inbox**: failed tasks of the last 14 days grouped by kind and cause (ids
   and numbers normalised). When the error names a variable, the fix is "set X in Railway,
   then retry"; owner rejections, policy denials and Rule Zero refusals are not
   retryable; anything else gets **Retry** (`POST /safety/retry/{task_id}`, owner only),
   which starts a fresh run with the same task. The failed one stays as the record.
2. **Key-age reminders**: for every configured connection, the first passing test
   (= went LIVE) and its age; at 90 days it says "rotate the key now". Values are never
   read or shown.
3. **Backup check**: read-only catalog checks that the live database still has what a
   restore must bring back: schema at the latest migration, row-level security forced on
   every tenant table, the guard triggers, append-only grants on the audit log (same rules
   as `verify_restore`). Railway's own backup list needs a Railway token, and Jackson is
   kept out of Railway, so it says "not checked" instead of guessing.
4. **Weekly safety report**: the last 7 days: AI spend vs budget, posts and emails that
   went out (real vs MOCK), approvals decided and waiting, connections that flipped
   LIVE↔ERROR, unexpected worker restarts, failed tasks.

## Consequences
Read-only apart from Retry, which only starts the same work again under the same policy.

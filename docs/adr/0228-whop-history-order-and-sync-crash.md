# ADR-228: Whop purchase history newest first, and the 11th sale no longer crashes a sync

## Context
"Backfill purchase history" was item 4 of STATUS.md's "Proposed next" list. ADR-127 had
already built it: every deploy queues a full Whop sync that reads every past payment into
each member's history (`whop_sync.remember_purchase`). Checking that path found two bugs.

1. **The history was oldest first.** Whop lists payments newest first. The backfill added
   each payment to the front of the list, so after a backfill the oldest purchase was on
   top. Three readers take the top as the latest:
   - `week_plan._who_line`: the "last bought X for $Y on DATE" line in the week plan and
     the contact drafts written for real people;
   - `week_plan.customers()`: "last" on the Customers card;
   - `week_plan.people()`: the first five as the most recent five.

   With more than 50 payments, the cap kept the oldest 50 and dropped the newest.
2. **The 11th sale in one sync crashed it.** A Whop revenue row is saved with
   `ON CONFLICT (tenant_id, reference) WHERE source = 'whop' DO NOTHING`. SQLAlchemy sent
   the condition as a bound value, `source = $1`. After 10 runs of the same statement on
   one connection, psycopg uses a server-side prepared statement and Postgres plans it
   generically. Postgres can then no longer prove that `source = $1` matches the partial
   unique index `WHERE source = 'whop'`, so it fails with "no unique or exclusion
   constraint matching the ON CONFLICT specification" and the whole sync rolls back.
   This was reproduced in isolation (default engine: the 11th insert fails; fixed text
   condition: all 20 succeed). Production builds its engine the same way (`db.py`). So once
   Whop has more than 10 paid payments, the full sync fails, and so does the 15-minute
   sales check (ADR-155, newest 100 payments). Whether the live app has hit this depends on
   how many past STU sales Whop holds; the live sales check's last result (Home, More →
   First sale) shows it.

## Decision
- `remember_purchase` keeps the history in date order, newest first
  (`whop_sync.newest_first`), capped at the newest `HISTORY_CAP` = 50. A payment with no
  readable date goes last. A payment older than all 50 kept ones changes nothing, so the
  daily full sync doesn't rewrite rows it has already seen.
- Self-repair instead of a migration: when a sync meets a payment already in a member's
  history and that history is out of order, it re-sorts it. The daily full sync reads every
  payment, so every saved history is put right within a day of deploying. A data migration
  was not used because `whop_members` has forced row-level security, and this repo keeps
  migrations to schema and grants.
- The conflict condition is now the same fixed text the index uses:
  `index_where=text("source = 'whop'")`. It is the only `index_where` in the code.
- No reader changes: they were right to read the top as the latest.

## Tests
`services/api/tests/test_whop_history_order.py`:
- a backfill in Whop's order gives newest first, and "last bought" names the newest;
- a webhook sale after a backfill goes first;
- the cap keeps the newest 50, and a second full read changes nothing;
- a history saved oldest first is repaired by the next sync;
- entries with no readable date go last;
- the real `sync()` over 25 past paid payments succeeds, counts 25 sales once, then 0.

## Not changed
No Whop permissions, nothing sent, posted or charged, no Railway setting, no migration.

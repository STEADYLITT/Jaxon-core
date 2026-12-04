# ADR-154: Cost-guard audit (month, day, job) and "safe to leave running" on Home

## Context
Steady asked for a backups/restore check and a cost-guard audit (the overall cap, per run
and per day), with a plain-words "safe to leave running" status on Home.

## Audit (before this change)
- **Monthly cap:** enforced. At 80% of `MODEL_MONTHLY_BUDGET_USD`, non-essential work
  waits (ADR-087). At 100%, every model call stops before it is made.
- **Per run:** only Agent Factory jobs had a cap (`budget_cents_per_run`). An ordinary
  job (a plan, a draft batch, a scan) had none, so a runaway job could use the whole
  month. **Gap.**
- **Per day:** none. One bad day could use the whole month. **Gap.**
- **Backups:** the backup check (ADR-095) reads the live database: schema at the latest
  migration, row-level security forced, guard triggers, append-only audit log. Railway's
  own backup list needs a Railway token, and Jackson is kept out of Railway.

## Decision
- **Daily cap:** `MODEL_DAILY_BUDGET_USD`, defaulting to a quarter of the monthly budget
  ($5 on $20). Once today's spend reaches it, non-essential work waits and runs again by
  itself the next day. Money, customer work and Steady's own commands keep running up to
  the monthly cap.
- **Per-job cap:** `MODEL_RUN_BUDGET_USD`, default $2 and never above the monthly
  budget. A job that reaches it stops before its next model call, with a plain error
  ("this job's AI budget is used up").
- `jackson_api/leave_running.py` answers "Safe to leave running?" from real checks:
  - the three spend limits and where spend stands against each;
  - nothing goes out without Steady's yes (active Launches are named with their own
    caps);
  - the database backup check;
  - the worker is keeping up (no essential job waiting over 30 minutes);
  - failures in the last 24 hours.
  Each problem comes with its fix. Railway's backups are named as something Steady checks
  in Railway himself.
- Home shows the card under "Overnight" (`#safe54`). `GET /app/home` carries it as `safe`.

## Not changed
No Railway variables are set. The new variables are optional; the defaults apply until
Steady sets them.

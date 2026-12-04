"""Is it safe to leave Jackson running? (ADR-154). One plain-words answer on Home, from
real checks only. Nothing here changes anything.

Checks:
  - spend limits: the monthly AI budget, today's cap and the per-job cap are set, and where
    spend stands against each (from real model bills);
  - nothing goes out on its own: posts, emails and spending need Steady's yes, except
    inside a Launch he approved (each one is listed with its own daily cap);
  - the database: the backup check (schema at the latest migration, row-level security,
    guard triggers, append-only audit log);
  - the worker is keeping up: no essential job has waited more than 30 minutes;
  - failures: how many jobs failed in the last 24 hours.
Railway's own backup list can't be read without a Railway token (Jackson is kept out of
Railway), so it is named as something Steady checks himself, never claimed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

STUCK_AFTER = timedelta(minutes=30)
FAILS_WARN = 5


def _c(key, ok, words, fix=None, warn=False) -> dict:
    return {"key": key, "ok": bool(ok), "warn": bool(warn and ok), "words": words,
            "fix": fix}


def status(db, tenant_id, now: datetime | None = None) -> dict:
    from .cost_guard import NON_ESSENTIAL, spend
    from .models import Launch, Task, Tenant
    from .safety import backup_check

    now = now or datetime.now(UTC)
    t = db.get(Tenant, tenant_id)
    s = spend(db, tenant_id)
    checks = []

    b, d, r = s["budget_usd"], s["day_budget_usd"], s["run_budget_usd"]
    if not b:
        checks.append(_c("limits", False, "No monthly AI budget is set, so nothing caps "
                         "AI spend.", "Set MODEL_MONTHLY_BUDGET_USD in Railway (for "
                         "example 20)."))
    else:
        words = (f"AI spend is capped: ${s['month_usd']:.2f} of ${b:.2f} this month, "
                 f"${s['today_usd']:.2f} of ${d:.2f} today, at most ${r:.2f} per job.")
        if s["guard_on"] or s["day_guard_on"]:
            words += (" Extra work is paused until " + ("next month" if s["guard_on"]
                                                         else "tomorrow")
                      + "; money and customer work keeps running.")
        checks.append(_c("limits", True, words, warn=s["guard_on"] or s["day_guard_on"]))

    launches = db.execute(select(Launch.title, Launch.daily_cap_cents,
                                 Launch.total_budget_cents).where(
        Launch.tenant_id == tenant_id, Launch.status == "active")).all()
    if launches:
        names = "; ".join(f"{n} (up to ${c / 100:.2f}/day, ${tb / 100:.2f} total)"
                          for n, c, tb in launches[:3])
        checks.append(_c("approvals", True, f"Nothing goes out without your yes, except "
                         f"inside the Launch(es) you approved: {names}.", warn=True))
    else:
        checks.append(_c("approvals", True, "Nothing is posted, sent, published or charged "
                         "without your yes (no Launch is active)."))

    bk = backup_check(db)
    bad = [c["detail"] for c in bk["checks"] if not c["ok"]]
    checks.append(_c("database", not bad,
                     "Database safety check passed (latest schema, each tenant's data "
                     "walled off, safety triggers on, audit log can't be edited)." if not bad
                     else "Database safety check failed: " + "; ".join(bad)[:300],
                     None if not bad else "Tell Claude: the backup check on Home failed."))

    late = now - STUCK_AFTER
    waiting = int(db.scalar(select(func.count()).select_from(Task).where(
        Task.tenant_id == tenant_id, Task.status == "queued",
        Task.kind.not_in(tuple(NON_ESSENTIAL)),
        func.coalesce(Task.next_attempt_at, Task.created_at) <= late)) or 0)
    stopped = bool(t and t.stopped_at)
    if stopped:
        checks.append(_c("worker", True, "Global Stop is on: nothing runs until you press "
                         "Resume.", warn=True))
    else:
        checks.append(_c("worker", waiting == 0,
                         "Jobs are being picked up (none waiting over 30 minutes)."
                         if not waiting else f"{waiting} job(s) have waited over 30 minutes: "
                         "the worker may be down.",
                         None if not waiting else "In Railway, open the worker service and "
                         "check it is running (Deployments)."))

    failed = int(db.scalar(select(func.count()).select_from(Task).where(
        Task.tenant_id == tenant_id, Task.status == "failed",
        Task.updated_at >= now - timedelta(hours=24))) or 0)
    checks.append(_c("failures", True,
                     "No job failed in the last 24 hours." if not failed else
                     f"{failed} job(s) failed in the last 24 hours (they stop, they don't "
                     "loop). See More → Safety for why.", warn=failed >= FAILS_WARN))

    problems = [c for c in checks if not c["ok"]]
    safe = not problems
    return {"safe": safe, "stopped": stopped,
            "headline": ("Safe to leave running." if safe and not stopped else
                         "Safe: Global Stop is on, so nothing is running." if safe else
                         "Not safe to leave running yet: " + problems[0]["words"]),
            "checks": checks,
            "railway_backups": "Railway keeps the database backups. Jackson can't see "
                               "that list (he is kept out of Railway): check it in Railway "
                               "→ Postgres → Backups.",
            "checked_at": now.isoformat()}

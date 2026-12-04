"""Hands-off safety (ADR-095): four internal checks. Nothing here sends, spends or
publishes; every number comes from real rows.

1. Failed-work inbox: failed tasks of the last 14 days grouped by cause, with the fix
   (the variable to set, when the error names one) and a retry for the retryable ones.
2. Key-age reminders: when each connection first passed a test (= went LIVE); at 90 days
   it asks Steady to rotate the key. Values are never read or shown.
3. Backup check: the live database still has what a restore must bring back (schema at
   the latest migration, row-level security forced with its policies, guard triggers,
   append-only grants). Railway's own backup list needs a Railway token Jackson doesn't
   have, so it says so instead of guessing.
4. Weekly safety report: spend vs budget, what went out (real vs MOCK), approvals decided,
   connections that changed state, unexpected restarts, failed work: the last 7 days.
"""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text

from .redact import redact

ROTATE_DAYS = 90
VAR_RE = re.compile(r"\b[A-Z][A-Z0-9]{2,}_[A-Z0-9_]{2,}\b")
NOT_RETRYABLE = ("rejected by owner", "not found", "outside this agent", "not granted",
                 "Rule Zero", "policy", "denied")


def _cause(err: str) -> str:
    e = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27,}", "<id>", err or "unknown error")
    e = re.sub(r"\d+(\.\d+)?", "N", e)
    return e.strip()[:140]


def failed_inbox(db, tenant_id, days: int = 14) -> list[dict]:
    from .models import Task

    since = datetime.now(UTC) - timedelta(days=days)
    groups: dict[str, dict] = {}
    for t in db.scalars(select(Task).where(Task.tenant_id == tenant_id,
                                           Task.status == "failed", Task.updated_at >= since)
                        .order_by(Task.updated_at.desc()).limit(500)):
        key = f"{t.kind}|{_cause(t.error or '')}"
        g = groups.setdefault(key, {"kind": t.kind, "cause": _cause(t.error or ""),
                                    "error": redact(t.error or "unknown error")[:300], "count": 0,
                                    "last_at": t.updated_at.isoformat(), "task_ids": []})
        g["count"] += 1
        if len(g["task_ids"]) < 5:
            g["task_ids"].append(str(t.id))
    out = []
    for g in groups.values():
        vars_ = sorted(set(VAR_RE.findall(re.sub(r"\[redacted: \w+\]", "", g["error"]))))
        g["fix"] = (f"set {' + '.join(vars_)} in Railway, then retry" if vars_ else
                    "not retryable: see the error" if any(
                        x.lower() in g["error"].lower() for x in NOT_RETRYABLE)
                    else "retry; if it fails again, open the run")
        g["retryable"] = not vars_ and not any(x.lower() in g["error"].lower()
                                               for x in NOT_RETRYABLE)
        out.append(g)
    return sorted(out, key=lambda g: (-g["count"], g["last_at"]))


def retry(db, tenant_id, user_id, task_id) -> dict:
    """A fresh run with the same task (kind, input, tool scope, business). The failed one
    stays as it was, for the record."""
    import uuid

    from .models import Task, WorkflowRun
    from .runs import create_run

    t = db.scalar(select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id))
    if t is None or t.status != "failed":
        raise LookupError("no failed task with that id")
    bid = db.scalar(select(WorkflowRun.business_id).where(WorkflowRun.id == t.run_id))
    run, _ = create_run(db, tenant_id, user_id, {
        "type": "REPORT", "objective": f"Retry: {t.title}"[:500],
        **({"business_id": str(bid)} if bid else {}),
        "idempotency_key": f"retry-{t.id}-{uuid.uuid4().hex[:8]}"},
        first_task={"kind": t.kind, "title": f"Retry: {t.title}"[:200],
                    "tool_scope": t.tool_scope, "input": t.input or {}})
    return {"run_id": str(run.id), "retried": str(t.id)}


def key_ages(db, tenant_id, now: datetime | None = None) -> list[dict]:
    from . import connections as C
    from .models import AuditEvent

    now = now or datetime.now(UTC)
    first: dict[str, datetime] = {}
    for d, at in db.execute(select(AuditEvent.data, AuditEvent.created_at).where(
            AuditEvent.tenant_id == tenant_id, AuditEvent.action == "connector.tested")
            .order_by(AuditEvent.created_at).limit(5000)).all():
        cid = (d or {}).get("connector")
        if cid and (d or {}).get("ok") is True and cid not in first:
            first[cid] = at
    out = []
    for c in C.CONNECTORS:
        if not (c.needs or c.any_of) or C.missing(c):
            continue
        since = first.get(c.id)
        days = (now - since).days if since else None
        out.append({"id": c.id, "name": c.name,
                    "variables": list(c.needs) or [v for g in c.any_of for v in g],
                    "live_since": since.isoformat() if since else None, "days": days,
                    "rotate": days is not None and days >= ROTATE_DAYS,
                    "note": ("rotate the key now (90+ days)" if days is not None and
                             days >= ROTATE_DAYS else f"rotate in {ROTATE_DAYS - days} days"
                             if days is not None else "no passing test yet: press Test")})
    return sorted(out, key=lambda x: -(x["days"] or -1))


def backup_check(db) -> dict:
    """Restore-readiness of the live database (read-only catalog queries)."""
    from .verify_restore import GUARD_TRIGGERS, RLS_EXEMPT, head_revision

    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    c = db.connection()
    try:
        rev = c.scalar(text("SELECT version_num FROM alembic_version"))
        check("schema_at_head", rev == head_revision(),
              f"schema revision {rev}, latest {head_revision()}")
    except Exception as e:  # noqa: BLE001 - the API role may not read it
        db.rollback()
        c = db.connection()
        check("schema_at_head", False, f"couldn't read the schema version ({type(e).__name__})")
    tables = [t for t in c.scalars(text(
        "SELECT DISTINCT table_name FROM information_schema.columns WHERE table_schema = "
        "'public' AND column_name = 'tenant_id' ORDER BY 1")).all() if t not in RLS_EXEMPT]
    weak = c.scalars(text(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = ANY(:t) AND NOT "
        "(c.relrowsecurity AND c.relforcerowsecurity)"), {"t": tables}).all()
    check("row_level_security", not weak, f"RLS forced on {len(tables)} tenant tables"
          + (f"; missing on {sorted(weak)}" if weak else ""))
    triggers = {(r[0], r[1]) for r in c.execute(text(
        "SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
        "WHERE NOT t.tgisinternal AND t.tgenabled <> 'D'"))}
    missing = GUARD_TRIGGERS - triggers
    check("guard_triggers", not missing, f"{len(GUARD_TRIGGERS)} safety triggers present"
          + (f"; missing {sorted(missing)}" if missing else ""))
    locked = c.scalar(text(
        "SELECT NOT has_table_privilege('jackson_app', 'audit_events', 'UPDATE') AND "
        "NOT has_table_privilege('jackson_app', 'audit_events', 'DELETE')"))
    check("append_only_grants", locked, "the API can't edit or delete the audit log")
    return {"ok": all(x["ok"] for x in checks), "checks": checks,
            "railway_backups": "not checked: reading Railway's backup list needs a Railway "
                               "token, and Jackson is kept out of Railway",
            "checked_at": datetime.now(UTC).isoformat()}


def weekly(db, tenant_id) -> dict:
    from .cost_guard import spend
    from .models import (
        Approval,
        AuditEvent,
        ContentItem,
        OutreachMessage,
        Task,
    )
    from .realdata import real_email, real_post

    now = datetime.now(UTC)
    since = now - timedelta(days=7)
    n = lambda q: int(db.scalar(q) or 0)  # noqa: E731
    posted = select(func.count()).select_from(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status == "published",
        ContentItem.updated_at >= since)
    sent = select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == tenant_id, OutreachMessage.status == "sent",
        OutreachMessage.sent_at >= since)
    dec = dict(db.execute(select(Approval.status, func.count()).where(
        Approval.tenant_id == tenant_id, Approval.decided_at >= since)
        .group_by(Approval.status)).all())
    changes, last_ok = [], {}
    for d, at in db.execute(select(AuditEvent.data, AuditEvent.created_at).where(
            AuditEvent.tenant_id == tenant_id, AuditEvent.action == "connector.tested")
            .order_by(AuditEvent.created_at).limit(5000)).all():
        cid, ok = (d or {}).get("connector"), bool((d or {}).get("ok"))
        if not cid:
            continue
        if cid in last_ok and last_ok[cid] != ok and at >= since:
            changes.append({"connector": cid, "to": "LIVE" if ok else "ERROR",
                            "at": at.isoformat()})
        last_ok[cid] = ok
    changes.reverse()
    restarts = n(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.action == "worker.started",
        AuditEvent.created_at >= since,
        AuditEvent.data["previous_ended"].as_string() == "unexpectedly"))
    failed = n(select(func.count()).select_from(Task).where(
        Task.tenant_id == tenant_id, Task.status == "failed", Task.updated_at >= since))
    s = spend(db, tenant_id)
    return {"from": since.date().isoformat(), "to": now.date().isoformat(), "spend": s,
            "went_out": {"posts": n(posted.where(real_post())),
                         "posts_mock": n(posted.where(~real_post())),
                         "emails": n(sent.where(real_email())),
                         "emails_mock": n(sent.where(~real_email()))},
            "approvals": {"approved": int(dec.get("approved", 0)),
                          "rejected": int(dec.get("rejected", 0)),
                          "waiting": n(select(func.count()).select_from(Approval).where(
                              Approval.tenant_id == tenant_id,
                              Approval.status == "pending"))},
            "connection_changes": changes[:20], "unexpected_restarts": restarts,
            "failed_tasks": failed}


def report(db, tenant_id) -> dict:
    return {"failed": failed_inbox(db, tenant_id), "keys": key_ages(db, tenant_id),
            "backup": backup_check(db), "weekly": weekly(db, tenant_id)}

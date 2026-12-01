"""Health and deploy awareness (ADR-086).

- Which deploy is running: the API and the worker each note when they started and which
  deploy/commit they are (the platform's own non-secret RAILWAY_* names, when present).
- Whether the worker restarted unexpectedly: on every start the worker records
  `worker.started`; on a clean stop (SIGTERM, e.g. a deploy) `worker.stopped`. A start whose
  previous record is another start (no clean stop in between) means the last run ended
  unexpectedly (a crash, an out-of-memory kill). A start with the same deploy id as the
  previous one means it restarted without a new deploy.
- Crash-safe start-up: instead of refusing to boot, a production API with a missing or bad
  variable starts in "not ready" mode: every route except health answers 503 with the exact
  check and variable names to fix. It still fails closed: no tenant data is served.
"""

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

STARTED_AT = datetime.now(UTC)

# preflight check -> the variable names that fix it (names only)
CHECK_VARS = {
    "database_url": ["DATABASE_URL"],
    "least_privilege_db_role": ["DATABASE_URL"],
    "worker_db_role": ["WORKER_DATABASE_URL"],
    "auth_configured": ["AUTH_ISSUER", "AUTH_JWKS_URL"],
    "authorized_parties": ["AUTH_AUTHORIZED_PARTIES"],
    "unsubscribe_secret": ["UNSUBSCRIBE_SECRET"],
    "public_base_url": ["PUBLIC_BASE_URL"],
    "durable_artifacts": ["S3_BUCKET", "ARTIFACT_DIR"],
    "model_budget": ["MODEL_MONTHLY_BUDGET_USD"],
    "no_unsandboxed_code": ["CODE_SANDBOX"],
}


def deploy_info() -> dict:
    """This process's deploy identity, from the platform's non-secret variables."""
    sha = os.environ.get("RAILWAY_GIT_COMMIT_SHA") or os.environ.get("GIT_COMMIT") or ""
    return {"deployment": (os.environ.get("RAILWAY_DEPLOYMENT_ID") or "")[:64] or None,
            "commit": sha[:12] or None,
            "branch": (os.environ.get("RAILWAY_GIT_BRANCH") or "")[:80] or None}


def startup_problems() -> list[dict]:
    """Failed production checks with the variables to fix ([] outside production)."""
    from .security import is_production, preflight

    if not is_production():
        return []
    return [{"check": c["check"], "detail": c["detail"],
             "variables": CHECK_VARS.get(c["check"], [])}
            for c in preflight() if not c["ok"]]


def record_worker(db, event: str, worker_id: str) -> dict:
    """worker.started / worker.stopped for every tenant (the audit log is per tenant).
    Returns what the start found about the previous run."""
    from .db import bind_tenant
    from .governance import audit
    from .models import AuditEvent, Tenant

    info = deploy_info()
    found = {"previous": None, "unexpected": False, "same_deploy": False}
    for t in list(db.scalars(select(Tenant.id))):
        bind_tenant(db, t)
        if event == "worker.started":
            prev = db.scalars(select(AuditEvent).where(
                AuditEvent.tenant_id == t,
                AuditEvent.action.in_(("worker.started", "worker.stopped")))
                .order_by(AuditEvent.created_at.desc()).limit(1)).first()
            if prev is not None:
                found["previous"] = prev.action
                found["unexpected"] = prev.action == "worker.started"
                found["same_deploy"] = bool(info["deployment"]) and \
                    (prev.data or {}).get("deployment") == info["deployment"]
        audit(db, t, None, event, "Worker", None, worker_id=worker_id[:80], **info,
              **({"previous_ended": "unexpectedly" if found["unexpected"] else "cleanly"
                  if found["previous"] else "first start",
                  "restart_without_deploy": found["same_deploy"]}
                 if event == "worker.started" else {}))
        db.commit()
    return found


def status(db, tenant_id) -> dict:
    """The health tile: last deploy, worker state, unexpected restarts (real rows only)."""
    from . import city
    from .models import Agent, AuditEvent

    starts = db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.action == "worker.started")
        .order_by(AuditEvent.created_at.desc()).limit(20)).all()
    last = starts[0] if starts else None
    beat = db.scalar(select(func.max(Agent.last_heartbeat_at)).where(
        Agent.tenant_id == tenant_id))
    now = datetime.now(UTC)
    alive = beat is not None and (now - beat).total_seconds() <= city.OFFLINE_AFTER_S
    week = [s for s in starts if (now - s.created_at).days < 7]
    unexpected = [s for s in week if (s.data or {}).get("previous_ended") == "unexpectedly"]
    return {
        "api": {"started_at": STARTED_AT.isoformat(), **deploy_info()},
        "worker": {
            "alive": alive, "last_heartbeat_at": beat.isoformat() if beat else None,
            "started_at": last.created_at.isoformat() if last else None,
            "deployment": (last.data or {}).get("deployment") if last else None,
            "commit": (last.data or {}).get("commit") if last else None,
            "last_start": (last.data or {}).get("previous_ended") if last else None,
            "restart_without_deploy": bool((last.data or {}).get("restart_without_deploy"))
            if last else False,
            "unexpected_restarts_7d": len(unexpected)},
        "startup_problems": startup_problems(),
        "claude": claude_proof(db, tenant_id),
    }


def claude_proof(db, tenant_id) -> dict:
    """ADR-090: proof Claude is really used: live vs MOCK calls today (real ModelUsage
    rows), the last live call, today's cost, and drafts written by Claude vs template."""
    from .models import ModelUsage, RunEvent

    since = datetime.now(UTC) - timedelta(hours=24)
    rows = dict(db.execute(select(ModelUsage.mode, func.count()).where(
        ModelUsage.tenant_id == tenant_id, ModelUsage.created_at >= since)
        .group_by(ModelUsage.mode)).all())
    last = db.scalar(select(func.max(ModelUsage.created_at)).where(
        ModelUsage.tenant_id == tenant_id, ModelUsage.mode == "live"))
    cost = int(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
        ModelUsage.tenant_id == tenant_id, ModelUsage.created_at >= since)) or 0)
    by: dict[str, int] = {}
    for d in db.scalars(select(RunEvent.data).where(
            RunEvent.tenant_id == tenant_id, RunEvent.type == "draft.written",
            RunEvent.created_at >= since).limit(5000)):
        by[(d or {}).get("by")] = by.get((d or {}).get("by"), 0) + 1
    key = bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip())
    return {"key_set": key, "live_calls_24h": int(rows.get("live", 0)),
            "mock_calls_24h": int(rows.get("mock", 0)),
            "last_live_call_at": last.isoformat() if last else None,
            "cost_usd_24h": round(cost / 1e6, 4),
            "drafts_by_claude_24h": int(by.get("claude", 0)),
            "drafts_by_template_24h": int(by.get("template", 0)),
            "problem": ("ANTHROPIC_API_KEY is set but calls in the last 24 hours were MOCK: "
                        "the worker may be running an old deploy; restart it"
                        if key and rows.get("mock") and not rows.get("live") else
                        "ANTHROPIC_API_KEY is not set: drafts are MOCK placeholders"
                        if not key else "")}

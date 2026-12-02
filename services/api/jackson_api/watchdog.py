"""Connector watchdog (ADR-085).

Jackson re-tests every connection that is LIVE (or ERROR, to notice a fix) on every deploy
(each worker start) and once a day after that. Each test is the same harmless call as the
Test button. The result is recorded as that tenant's last test (`connector.tested`, by
"watchdog"), so a failing connection turns ERROR everywhere at once: Connections, the City,
the morning page. The console alerts and the morning page then name the variables to check.
Nothing is changed: Jackson never sets a variable.
"""

import logging
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from . import connections as C
from .governance import audit
from .models import AuditEvent, Tenant

log = logging.getLogger("jackson.watchdog")
EVERY = timedelta(hours=24)


def _last_tests(db, tenant_id) -> dict:
    from .routes_connections import _last_tests as lt

    return lt(db, tenant_id)


def due(db) -> bool:
    """True when no watchdog pass has been recorded in the last 24 hours (any tenant)."""
    from .db import bind_tenant

    last = None
    for t in list(db.scalars(select(Tenant.id))):
        bind_tenant(db, t)
        at = db.scalar(select(func.max(AuditEvent.created_at)).where(
            AuditEvent.tenant_id == t, AuditEvent.action == "connector.watchdog"))
        last = at if last is None or (at is not None and at > last) else last
    db.rollback()
    return last is None or last < datetime.now(UTC) - EVERY


def run(db, reason: str) -> dict:
    """One pass over every tenant. Each connector is tested once; the result is recorded
    for every tenant that had it LIVE or ERROR."""
    from .city import emit
    from .db import bind_tenant

    tenants = list(db.scalars(select(Tenant.id)))
    lasts = {}
    for t in tenants:
        bind_tenant(db, t)
        lasts[t] = _last_tests(db, t)
    db.rollback()
    results: dict[str, dict] = {}
    for c in C.CONNECTORS:
        if c.test is None or C.missing(c):
            continue  # MOCK (not configured): nothing to re-test
        wanted = [t for t in tenants
                  if C.status(c, lasts[t].get(c.id))["mode"] in ("LIVE", "ERROR")]
        if not wanted:
            continue
        started = time.monotonic()
        res = C.run_test(c, {"owner_email": None, "tenant_id": wanted[0]})
        res["ms"] = res.get("ms") or int((time.monotonic() - started) * 1000)
        results[c.id] = res
        for t in wanted:
            bind_tenant(db, t)
            audit(db, t, None, "connector.tested", "Connector", None, connector=c.id,
                  ok=res["ok"], ms=res.get("ms"), by="watchdog", reason=reason,
                  summary=res.get("result") if res["ok"] else None, error=res.get("error"))
            if not res["ok"]:
                emit(db, t, "alert.raised", payload={
                    "message": f"{c.name} failed its check: {res.get('error') or 'no reason given'}"
                               f" (variables: {' + '.join(variables(c))})",
                    "kind": "connector_error", "connector": c.id})
            db.commit()
    failed = sorted(k for k, v in results.items() if not v["ok"])
    for t in tenants:
        bind_tenant(db, t)
        audit(db, t, None, "connector.watchdog", "Connector", None, reason=reason,
              tested=sorted(results), failed=failed)
        db.commit()
    if failed:
        log.warning("connector watchdog (%s): ERROR in %s", reason, ", ".join(failed))
    return {"tested": sorted(results), "failed": failed, "reason": reason}


def variables(c: C.Connector) -> list[str]:
    """The variable names to check for a failing connection (names only)."""
    return list(c.needs) + [v for g in c.any_of[:1] for v in g]


def errors(db, tenant_id) -> list[dict]:
    """Connections whose last test failed, with the variables to check (tenant bound)."""
    last = _last_tests(db, tenant_id)
    out = []
    for c in C.CONNECTORS:
        st = C.status(c, last.get(c.id))
        if st["mode"] == "ERROR":
            t = last.get(c.id) or {}
            out.append({"id": c.id, "name": c.name, "variables": variables(c),
                        "error": str(t.get("error") or "")[:300], "at": t.get("at"),
                        "by": t.get("by") or "Steady"})
    return out

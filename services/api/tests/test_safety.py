"""ADR-095: hands-off safety, internal only. Failed work grouped by cause with the fix
and a retry; key ages (rotate at 90 days, values never read); the live database's
restore-readiness; the week's safety report from real rows."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select

from jackson_api import safety as S
from jackson_api.db import bind_tenant
from jackson_api.governance import audit
from jackson_api.models import AuditEvent, Task, WorkflowRun


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def failed(owner_db, world, kind, error, n=1):
    from jackson_api.models import User

    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    ids = []
    for _ in range(n):
        run = WorkflowRun(tenant_id=world.tenant_a, command_type="REPORT", objective="x",
                          requested_by=uid,
                          idempotency_key=uuid.uuid4().hex, request_hash="h", status="failed")
        owner_db.add(run)
        owner_db.flush()
        t = Task(tenant_id=world.tenant_a, run_id=run.id, sequence=1, kind=kind,
                 title=f"{kind} job", status="failed", error=error, input={"a": 1})
        owner_db.add(t)
        owner_db.flush()
        ids.append(t.id)
    owner_db.commit()
    return ids


def test_failed_work_is_grouped_with_the_fix_and_retry(client, world, alice, owner_db):
    failed(owner_db, world, "whop_sync", "Whop isn't connected: set WHOP_API_KEY in Railway", 2)
    ids = failed(owner_db, world, "idea_scan", "ReadTimeout after 30 seconds (attempt 3)")
    failed(owner_db, world, "day_post", "rejected by owner: no")
    r = client.get(f"/tenants/{world.tenant_a}/safety", headers=alice).json()
    by = {g["kind"]: g for g in r["failed"]}
    assert by["whop_sync"]["count"] == 2 and not by["whop_sync"]["retryable"]
    assert by["whop_sync"]["fix"] == "set WHOP_API_KEY in Railway, then retry"
    assert by["idea_scan"]["retryable"] and by["day_post"]["fix"].startswith("not retryable")
    x = client.post(f"/tenants/{world.tenant_a}/safety/retry/{ids[0]}", headers=alice)
    assert x.status_code == 202, x.text
    new = owner_db.scalar(select(Task).where(Task.run_id == uuid.UUID(x.json()["run_id"])))
    assert new.kind == "idea_scan" and new.input == {"a": 1} and new.status == "queued"
    old = owner_db.get(Task, ids[0])
    owner_db.refresh(old)
    assert old.status == "failed"  # the record stays
    nope = client.post(f"/tenants/{world.tenant_a}/safety/retry/{uuid.uuid4()}", headers=alice)
    assert nope.status_code == 404


def test_key_ages_never_read_values(client, world, alice, owner_db, monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "whop-secret-value-123")
    bind_tenant(owner_db, world.tenant_a)
    audit(owner_db, world.tenant_a, None, "connector.tested", "Connector", None,
          connector="whop", ok=True)
    owner_db.commit()
    owner_db.execute(AuditEvent.__table__.update().where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "connector.tested")
        .values(created_at=datetime.now(UTC) - timedelta(days=95)))
    owner_db.commit()
    r = client.get(f"/tenants/{world.tenant_a}/safety", headers=alice)
    assert "whop-secret-value-123" not in r.text
    k = {x["id"]: x for x in r.json()["keys"]}["whop"]
    assert k["days"] >= 95 and k["rotate"] and k["note"] == "rotate the key now (90+ days)"


def test_backup_check_and_weekly_report(client, world, alice, owner_db):
    r = client.get(f"/tenants/{world.tenant_a}/safety", headers=alice).json()
    checks = {c["check"]: c for c in r["backup"]["checks"]}
    assert checks["row_level_security"]["ok"] and checks["guard_triggers"]["ok"]
    assert checks["append_only_grants"]["ok"]
    assert "Railway token" in r["backup"]["railway_backups"]
    w = r["weekly"]
    assert w["went_out"] == {"posts": 0, "posts_mock": 0, "emails": 0, "emails_mock": 0}
    assert w["approvals"]["waiting"] == 0 and w["unexpected_restarts"] == 0
    assert S.ROTATE_DAYS == 90
    other = client.get(f"/tenants/{world.tenant_b}/safety", headers=alice)
    assert other.status_code in (403, 404)

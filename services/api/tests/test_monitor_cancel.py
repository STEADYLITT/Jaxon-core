"""ADR-117: Cancel from an agent's monitor files an approval; only Steady's yes stops the run."""

import uuid

import pytest
from conftest import auth
from test_drafting import ends
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api.db import bind_tenant
from jackson_api.models import Agent, Approval, WorkflowRun
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def busy_agent(client, world, alice, maker, owner_db):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=alice,
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    bind_tenant(owner_db, world.tenant_a)
    owner_db.expire_all()
    a = owner_db.query(Agent).filter(Agent.tenant_id == world.tenant_a,
                                     Agent.current_task_id.is_not(None)).first()
    assert a is not None
    return a


def test_cancel_waits_for_yes_then_stops_the_run(client, world, alice, maker, owner_db,
                                                 make_token):
    a = busy_agent(client, world, alice, maker, owner_db)
    url = f"/tenants/{world.tenant_a}/city/agents/{a.id}/cancel-request"
    viewer = client.post(url, headers=auth(make_token, world.carol))
    assert viewer.status_code == 403
    r = client.post(url, headers=alice)
    assert r.status_code == 201, r.text
    out = r.json()
    target = uuid.UUID(out["target_run"])
    owner_db.expire_all()
    assert owner_db.get(WorkflowRun, target).status != "canceled"  # nothing happened yet
    ap = owner_db.get(Approval, uuid.UUID(out["approval_id"]))
    assert ap.status == "pending" and ap.category == "production_change"
    assert "Cancel run" in ap.description
    assert client.post(url, headers=alice).status_code == 409  # one request at a time
    d = client.post(f"/tenants/{world.tenant_a}/approvals/{ap.id}/decision", headers=alice,
                    json={"decision": "approve"})
    assert d.status_code == 200, d.text
    owner_db.expire_all()
    assert owner_db.get(WorkflowRun, target).status == "canceled"
    assert owner_db.get(WorkflowRun, uuid.UUID(out["run_id"])).status == "succeeded"
    # the worker never runs the request itself
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    assert owner_db.get(WorkflowRun, uuid.UUID(out["run_id"])).status == "succeeded"


def test_rejecting_the_cancel_leaves_the_run_alone(client, world, alice, maker, owner_db):
    a = busy_agent(client, world, alice, maker, owner_db)
    out = client.post(f"/tenants/{world.tenant_a}/city/agents/{a.id}/cancel-request",
                      headers=alice).json()
    before = owner_db.get(WorkflowRun, uuid.UUID(out["target_run"])).status
    client.post(f"/tenants/{world.tenant_a}/approvals/{out['approval_id']}/decision",
                headers=alice, json={"decision": "reject", "note": "keep going"})
    owner_db.expire_all()
    assert owner_db.get(WorkflowRun, uuid.UUID(out["target_run"])).status == before
    assert owner_db.get(WorkflowRun, uuid.UUID(out["run_id"])).status == "failed"

"""ADR-091: the opportunity scan runs for real with what is LIVE. YouTube trends (per line)
and Claude produce sourced ideas right away; the paid Google search (Apify) is its own
step that waits for Steady's OK inside its cap, so nothing waits on it. Each scan records
its sources and cost; a deploy queues one proof-of-life scan and the daily scan."""

import uuid

import pytest
from conftest import auth, run_state
from sqlalchemy import select
from test_ideas import REPLY, router, sources  # noqa: F401 - fixture

from jackson_api import ideas as I
from jackson_api.models import Approval, Task, User, WorkflowRun
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_live_scan_finds_ideas_now_and_apify_asks_separately(
        client, world, alice, maker, owner_db, drain, sources, monkeypatch):  # noqa: F811
    monkeypatch.setenv("APIFY_TOKEN", "apify-test")
    r = client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                    json={"idempotency_key": uuid.uuid4().hex})
    w = Worker(maker, router=router(REPLY, {}), retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    _, tasks = run_state(owner_db, r.json()["run_id"])
    scan = tasks[0]
    assert scan.status == "succeeded", scan.error  # nothing waited on the paid search
    out = scan.output
    assert len(out["ideas"]) == 1 and out["sources"] == {"youtube": 1}
    assert out["cost"]["model_usd"] > 0 and out["cost"]["apify_usd_max"] == 0
    assert any("asks your OK first" in n for n in out["notes"])
    step = tasks[1]
    assert step.input == {"web_search": True, "apify_only": True}
    assert step.status == "waiting_approval"
    ap = owner_db.scalar(select(Approval).where(Approval.task_id == step.id))
    assert ap.category == "spend" and "capped at $" in ap.description
    s = client.get(f"/tenants/{world.tenant_a}/ideas/scans", headers=alice).json()["scans"]
    assert [x["apify_step"] for x in s] == [True, False]
    assert "waiting for your OK" in s[0]["summary"]
    assert s[1]["summary"].startswith("1 sourced ideas from 1 pieces of evidence")
    assert s[1]["cost"]["total_usd"] == out["cost"]["total_usd"]


def test_deploy_queues_proof_of_life_and_daily_scan_once(world, owner_db, monkeypatch):
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    env = {"ANTHROPIC_API_KEY": "k", "AUTO_IDEAS": "1"}
    assert I.ensure_scans(owner_db, world.tenant_a, uid, env) == [
        "proof-of-life scan queued", "daily scan on (12:00 UTC, no email)"]
    assert I.ensure_scans(owner_db, world.tenant_a, uid, env) == []  # once
    runs = owner_db.scalars(select(WorkflowRun).where(
        WorkflowRun.tenant_id == world.tenant_a)).all()
    assert {r.objective for r in runs} == {"Proof of life: scan for new ideas (live sources)",
                                           "Daily ideas scan (no email)"}
    daily = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                               Task.title == "Daily ideas scan"))
    assert daily.input["daily"] is True and "email" not in daily.input
    assert daily.next_attempt_at is not None
    assert I.ensure_scans(owner_db, world.tenant_b, uid, {"AUTO_IDEAS": "0",
                                                         "ANTHROPIC_API_KEY": "k"}) == []
    assert I.ensure_scans(owner_db, world.tenant_b, uid, {}) == []  # nothing LIVE


def test_switching_the_brief_on_replaces_the_automatic_scan(client, world, alice, owner_db):
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    I.ensure_scans(owner_db, world.tenant_a, uid, {"ANTHROPIC_API_KEY": "k"})
    r = client.post(f"/tenants/{world.tenant_a}/ideas/daily", headers=alice,
                    json={"enabled": True}).json()
    assert r["on"] and r.get("email")
    owner_db.commit()
    assert owner_db.scalar(select(WorkflowRun.status).where(
        WorkflowRun.tenant_id == world.tenant_a,
        WorkflowRun.objective == "Daily ideas scan (no email)")) == "canceled"

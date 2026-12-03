"""ADR-136: goal ancestry, heartbeat wakeups, playbook memory (Hermes), version history."""

import uuid
from datetime import UTC, datetime, timedelta

from conftest import auth, fast_worker, new_run, run_state
from sqlalchemy import select, update

from jackson_api.models import (
    AgentSpec,
    Approval,
    Business,
    Event,
    MemoryRecord,
    Task,
    WorkflowRun,
)
from jackson_api.operating import ancestry, wake
from jackson_api.worker import TaskResult


def _approve(owner_db, run_id):
    task = owner_db.scalar(select(Task).where(Task.run_id == uuid.UUID(run_id)))
    owner_db.add(Approval(tenant_id=task.tenant_id, run_id=task.run_id, task_id=task.id,
                          category="spend", description="Spend $5 on test ads",
                          fingerprint=uuid.uuid4().hex, reason="spend over limit",
                          status="approved", decided_at=datetime.now(UTC)))
    owner_db.commit()


def _playbooks(owner_db, tenant_id):
    owner_db.expire_all()
    return owner_db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.kind == "playbook")).all()


def test_goal_ancestry_runs_from_mission_to_this_run(client, world, make_token, owner_db,
                                                     drain):
    owner_db.execute(update(Business).where(Business.id == world.biz_a).values(
        description="Sells useful home gadgets. Second sentence is dropped."))
    owner_db.commit()
    h = auth(make_token, world.alice)
    parent = client.post(f"/tenants/{world.tenant_a}/commands", headers=h, json={
        "type": "PLAN", "objective": "Grow the store to 100 orders a month",
        "business_id": str(world.biz_a), "idempotency_key": f"k-{uuid.uuid4().hex}"}).json()
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=h, json={
        "type": "PLAN", "objective": "Write 3 product pages", "parent_run_id": parent["id"],
        "idempotency_key": f"k-{uuid.uuid4().hex}"})
    assert r.status_code == 201, r.text
    child = r.json()
    assert child["parent_run_id"] == parent["id"]
    a = client.get(f"/tenants/{world.tenant_a}/runs/{child['id']}/ancestry", headers=h).json()
    assert [c["level"] for c in a["chain"]] == ["mission", "parent", "run"]
    assert a["chain"][0]["text"] == "A biz: Sells useful home gadgets."
    assert a["why"].endswith("Grow the store to 100 orders a month > Write 3 product pages")
    # Ops shows the chain on the card
    ops = client.get(f"/tenants/{world.tenant_a}/app/ops?run={child['id']}", headers=h)
    assert ops.status_code == 200, ops.text
    assert ops.json()["rows"][0]["why"][-1] == "Write 3 product pages"


def test_parent_run_must_be_in_the_same_tenant(client, world, make_token, drain):
    other = new_run(client, world, make_token, tenant=world.tenant_b, who=world.bob)
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=auth(make_token, world.alice),
                    json={"type": "PLAN", "objective": "x", "parent_run_id": other,
                          "idempotency_key": f"k-{uuid.uuid4().hex}"})
    assert r.status_code == 422 and "parent" in r.text


def test_planner_gets_the_chain_of_why(client, world, make_token, maker, owner_db, drain):
    from jackson_api import planner

    seen = {}
    real = planner.build_request

    def spy(ctx, memories=None, why=None):
        seen["why"] = why
        return real(ctx, memories, why)

    parent = new_run(client, world, make_token, objective="Launch the summer offer")
    child = client.post(f"/tenants/{world.tenant_a}/commands",
                        headers=auth(make_token, world.alice),
                        json={"type": "PLAN", "objective": "Draft the emails",
                              "parent_run_id": parent,
                              "idempotency_key": f"k-{uuid.uuid4().hex}"}).json()["id"]
    planner.build_request = spy
    try:
        w = fast_worker(maker, {"plan": planner.plan_handler})
        for _ in range(3):
            w.run_once()
    finally:
        planner.build_request = real
    assert seen.get("why") and seen["why"][-1] in ("Draft the emails", "Launch the summer offer")
    run, _ = run_state(owner_db, child)
    assert run.parent_run_id == uuid.UUID(parent)


def test_approved_run_that_worked_becomes_one_playbook(client, world, make_token, maker,
                                                       owner_db, drain):
    handlers = {"plan": lambda ctx: TaskResult({"ok": 1}, follow_ups=[("research",
                                                                       "Research buyers")]),
                "research": lambda ctx: TaskResult({"ok": 2})}
    run_id = new_run(client, world, make_token, objective="Find a gadget to sell")
    _approve(owner_db, run_id)
    w = fast_worker(maker, handlers)
    w.run_once()
    w.run_once()
    run, _ = run_state(owner_db, run_id)
    assert run.status == "succeeded"
    pb = _playbooks(owner_db, world.tenant_a)
    assert len(pb) == 1
    p = pb[0]
    assert p.source_ref == run_id and p.created_by_agent == "jackson.playbooks"
    assert "Find a gadget to sell" in p.content and "Research buyers" in p.content
    assert "Steady approved" in p.content and p.status == "active"
    # the same steps again: still one playbook (reused, not duplicated)
    run2 = new_run(client, world, make_token, objective="Find another gadget")
    _approve(owner_db, run2)
    w.run_once()
    w.run_once()
    assert len(_playbooks(owner_db, world.tenant_a)) == 1
    # recall surfaces it for the next similar command (the planner's memory)
    from jackson_api.memory import recall

    owner_db.expire_all()
    hits = recall(owner_db, world.tenant_a, "gadget to sell", kinds=["playbook"])
    assert hits and hits[0].id == p.id


def test_unapproved_run_saves_no_playbook(client, world, make_token, maker, owner_db, drain):
    run_id = new_run(client, world, make_token, objective="Something nobody approved")
    fast_worker(maker, {"plan": lambda ctx: TaskResult({"ok": 1})}).run_once()
    run, _ = run_state(owner_db, run_id)
    assert run.status == "succeeded"
    assert _playbooks(owner_db, world.tenant_a) == []


def test_wakeup_repairs_a_stuck_run_and_nudges_old_approvals_once_a_day(
        client, world, make_token, maker, owner_db, drain):
    stuck = new_run(client, world, make_token, objective="Stuck run")
    fast_worker(maker, {"plan": lambda ctx: TaskResult({"ok": 1})}).run_once()
    old = datetime.now(UTC) - timedelta(hours=2)
    owner_db.execute(update(WorkflowRun).where(WorkflowRun.id == uuid.UUID(stuck))
                     .values(status="running", finished_at=None, updated_at=old))
    waiting = new_run(client, world, make_token, objective="Waiting on Steady")
    t = owner_db.scalar(select(Task).where(Task.run_id == uuid.UUID(waiting)))
    owner_db.add(Approval(tenant_id=t.tenant_id, run_id=t.run_id, task_id=t.id,
                          category="spend", description="Buy the domain", reason="spend",
                          fingerprint=uuid.uuid4().hex, status="pending",
                          created_at=datetime.now(UTC) - timedelta(days=2)))
    owner_db.commit()
    with maker() as db:
        r = wake(db, world.tenant_a)
        db.commit()
    assert {"run_id": stuck, "status": "succeeded"} in r["repaired"]
    assert r["nudged"] == 1 and r["businesses"] >= 1
    with maker() as db:
        assert wake(db, world.tenant_a)["nudged"] == 0  # once a day
        db.commit()
    owner_db.expire_all()
    assert owner_db.get(WorkflowRun, uuid.UUID(stuck)).status == "succeeded"
    types = owner_db.scalars(select(Event.type).where(Event.tenant_id == world.tenant_a)).all()
    assert "approval.reminder" in types and "agent.wakeup" in types
    msg = owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                              Event.type == "approval.reminder"))
    assert msg.payload["text"].startswith("Waiting on your yes for 48h")
    assert "Buy the domain" in msg.payload["text"]


def test_wakeup_leaves_healthy_and_paused_runs_alone(client, world, make_token, maker,
                                                     owner_db, drain):
    run_id = new_run(client, world, make_token, objective="Queued work")
    with maker() as db:
        r = wake(db, world.tenant_a)
        db.commit()
    assert r["repaired"] == []
    run, tasks = run_state(owner_db, run_id)
    assert run.status == "queued" and tasks[0].status == "queued"


def _spec(owner_db, world, version, status, prev=None):
    s = AgentSpec(tenant_id=world.tenant_a, name="writer", version=version, role="Writer",
                  objective="write", instructions=f"v{version}", allowed_tools=[],
                  status=status, created_by="owner", previous_version_id=prev)
    owner_db.add(s)
    owner_db.flush()
    owner_db.add(Task(tenant_id=world.tenant_a, run_id=_any_run(owner_db, world),
                      sequence=100 + version, kind="agent_eval", title="eval",
                      status="succeeded", agent_spec_id=s.id, output={"passed": True},
                      finished_at=datetime.now(UTC)))
    return s


def _any_run(owner_db, world):
    return owner_db.scalar(select(WorkflowRun.id).where(
        WorkflowRun.tenant_id == world.tenant_a).limit(1))


def test_agent_history_and_restore_any_passing_version(client, world, make_token, owner_db,
                                                       drain):
    new_run(client, world, make_token)
    v1 = _spec(owner_db, world, 1, "retired")
    v2 = _spec(owner_db, world, 2, "retired", v1.id)
    v3 = _spec(owner_db, world, 3, "active", v2.id)
    owner_db.commit()
    h = auth(make_token, world.alice)
    hist = client.get(f"/tenants/{world.tenant_a}/agents/{v3.id}/history", headers=h).json()
    assert [v["version"] for v in hist["versions"]] == [3, 2, 1]
    assert hist["versions"][0]["changed"] == ["instructions"]
    assert hist["versions"][-1]["changed"] == ["first version"]
    r = client.post(f"/tenants/{world.tenant_a}/agents/{v1.id}/restore", headers=h)
    assert r.status_code == 200, r.text
    owner_db.expire_all()
    assert owner_db.get(AgentSpec, v1.id).status == "active"
    assert owner_db.get(AgentSpec, v3.id).status == "retired"
    # viewers can't
    r = client.post(f"/tenants/{world.tenant_a}/agents/{v3.id}/restore",
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403


def test_ancestry_handles_no_business_and_loops(owner_db, client, world, make_token, drain):
    run_id = new_run(client, world, make_token, objective="Alone")
    run = owner_db.get(WorkflowRun, uuid.UUID(run_id))
    assert [c["level"] for c in ancestry(owner_db, run)] == ["run"]

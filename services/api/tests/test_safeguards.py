"""ADR-243: Steady's own Safeguards: they only ever add caution, and only he sets them."""

import uuid

import pytest
from conftest import auth, fast_worker, run_state
from sqlalchemy import select

from jackson_api import safeguards
from jackson_api.models import AuditEvent
from jackson_api.policy import Action, Category
from jackson_api.worker import TaskResult


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def put(client, world, headers, **body):
    return client.put(f"/tenants/{world.tenant_a}/safeguards", headers=headers, json=body)


def level3(client, world, alice):
    r = client.put(f"/tenants/{world.tenant_a}/businesses/{world.biz_a}/autonomy",
                   json={"level": 3}, headers=alice)
    assert r.status_code == 200, r.text


def start(client, world, alice, budget=100_000):
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=alice, json={
        "type": "EXECUTE", "objective": "buy samples", "business_id": str(world.biz_a),
        "budget_cents": budget, "idempotency_key": f"k-{uuid.uuid4().hex}"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def pending(client, world, alice, run_id):
    aps = client.get(f"/tenants/{world.tenant_a}/approvals?status=pending", headers=alice).json()
    return [a for a in aps if a["run_id"] == run_id]


def spend(cents):
    def h(ctx):
        ctx.reserve_budget(cents, "buy product samples")
        return TaskResult({"reserved": cents})
    return h


def test_defaults_show_what_always_needs_him(client, world, alice):
    r = client.get(f"/tenants/{world.tenant_a}/safeguards", headers=alice)
    assert r.status_code == 200
    s = r.json()
    assert s["blocked"] == [] and s["max_single_spend_cents"] is None
    assert "payments" in s["always_needs_your_yes"] and s["never"] == ["live trading"]
    assert "read" not in [c["category"] for c in s["choices"]]


def test_only_the_owner_changes_them_and_it_is_audited(client, world, alice, make_token,
                                                       owner_db):
    carol = auth(make_token, world.carol)
    assert put(client, world, carol, max_single_spend_cents=100).status_code == 403
    assert put(client, world, alice, blocked=["not_a_thing"]).status_code == 422
    assert put(client, world, alice, max_single_spend_cents=-1).status_code == 422
    r = put(client, world, alice, max_single_spend_cents=500, always_ask=["draft"])
    assert r.status_code == 200 and r.json()["max_single_spend_cents"] == 500
    ev = owner_db.scalar(select(AuditEvent).where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "safeguards.changed"))
    assert ev is not None
    # other tenants never see or share them
    bob = auth(make_token, world.bob)
    assert client.get(f"/tenants/{world.tenant_a}/safeguards", headers=bob).status_code in (
        403, 404)


def test_a_spend_over_his_single_limit_waits_for_his_yes(client, world, alice, maker,
                                                         owner_db, drain):
    level3(client, world, alice)  # policy alone would let $6 through at level 3
    put(client, world, alice, max_single_spend_cents=500)
    run_id = start(client, world, alice)
    fast_worker(maker, {"plan": spend(600)}).run_once()
    run, _ = run_state(owner_db, run_id)
    assert run.status == "waiting_approval"
    [ap] = pending(client, world, alice, run_id)
    assert "over your $5.00 limit for one spend" in ap["reason"]


def test_the_daily_cap_counts_what_was_already_spent_today(client, world, alice, maker,
                                                           owner_db, drain):
    level3(client, world, alice)
    put(client, world, alice, daily_spend_cap_cents=1000)
    first = start(client, world, alice)
    fast_worker(maker, {"plan": spend(700)}).run_once()
    assert run_state(owner_db, first)[0].status == "succeeded"
    second = start(client, world, alice)
    fast_worker(maker, {"plan": spend(700)}).run_once()
    [ap] = pending(client, world, alice, second)
    assert "daily cap" in ap["reason"] and "$14.00" in ap["reason"]


def test_blocked_is_refused_even_after_he_approves(client, world, alice, maker, owner_db,
                                                   drain):
    level3(client, world, alice)
    run_id = start(client, world, alice, budget=0)
    w = fast_worker(maker, {"plan": spend(100)})
    w.run_once()
    [ap] = pending(client, world, alice, run_id)  # over budget: needs his yes
    put(client, world, alice, blocked=["spend"])
    r = client.post(f"/tenants/{world.tenant_a}/approvals/{ap['id']}/decision",
                    json={"decision": "approve"}, headers=alice)
    assert r.status_code == 200
    w.run_once()
    run, tasks = run_state(owner_db, run_id)
    assert run.status == "failed" and "you blocked spending money" in tasks[0].error


def test_always_ask_holds_what_level_3_would_allow(client, world, alice, maker, owner_db,
                                                   drain):
    level3(client, world, alice)
    put(client, world, alice, always_ask=["spend"])
    run_id = start(client, world, alice)
    fast_worker(maker, {"plan": spend(10)}).run_once()
    [ap] = pending(client, world, alice, run_id)
    assert "always ask you" in ap["reason"]


def test_his_ai_cap_can_only_lower_the_monthly_cap(client, world, alice, maker):
    def cap():  # read the way the worker reads it, with the worker's own DB role
        with maker() as db:
            return safeguards.ai_cap_micros(db, world.tenant_a, 20_000_000)
    assert cap() == 20_000_000
    put(client, world, alice, ai_monthly_cap_cents=500)
    assert cap() == 5_000_000
    put(client, world, alice, ai_monthly_cap_cents=999_999)
    assert cap() == 20_000_000


def test_check_adds_nothing_without_settings(maker, world):
    with maker() as db:
        assert safeguards.check(db, world.tenant_a,
                                Action(Category.SPEND, "x", amount_cents=10**9), False) is None


def test_decision_log_and_routes_table(client, world, alice, maker, owner_db, drain):
    level3(client, world, alice)
    put(client, world, alice, max_single_spend_cents=500)
    start(client, world, alice)
    fast_worker(maker, {"plan": spend(600)}).run_once()
    log = client.get(f"/tenants/{world.tenant_a}/safeguards/log", headers=alice).json()
    kinds = [d["kind"] for d in log["decisions"]]
    assert "policy.checked" in kinds and "safeguards.changed" in kinds
    assert any("limit for one spend" in d["what"] for d in log["decisions"])
    routes = client.get(f"/tenants/{world.tenant_a}/ai/routes", headers=alice).json()
    assert routes["router_on"] is False and len(routes["jobs"]) >= 7


def test_a_zero_ai_cap_stops_model_calls(client, world, alice, maker, owner_db, drain):
    from jackson_api.models_ai.base import ModelRequest

    put(client, world, alice, ai_monthly_cap_cents=0)

    def think(ctx):
        ctx.call_model("fast", ModelRequest(system="s", user="u", max_tokens=10))
        return TaskResult({})

    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=alice, json={
        "type": "PLAN", "objective": "think", "idempotency_key": f"k-{uuid.uuid4().hex}"})
    fast_worker(maker, {"plan": think}).run_once()
    run, tasks = run_state(owner_db, r.json()["id"])
    assert run.status == "failed" and "your Safeguards cap" in tasks[0].error

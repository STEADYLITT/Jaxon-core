"""ADR-087: the daily AI cost guard. Today's and this month's AI spend against
MODEL_MONTHLY_BUDGET_USD (real ModelUsage rows) in the City HUD and the morning page; at 80%
non-essential work is held with one alert, and runs again by itself when spend is back
under it. Agents' own status (and Steady's pauses) is never touched."""

import uuid

import pytest
from conftest import auth, new_run
from sqlalchemy import select

from jackson_api import cost_guard as G
from jackson_api.models import Event, ModelUsage, Task
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def usage(client, make_token, owner_db, world, usd):
    from jackson_api.db import bind_tenant

    run = uuid.UUID(new_run(client, world, make_token))
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add(ModelUsage(tenant_id=world.tenant_a, run_id=run, provider="anthropic",
                            model="m", mode="live", profile="standard", input_tokens=1,
                            output_tokens=1, cost_usd_micros=int(usd * 1e6)))
    owner_db.commit()


def scan(client, world, alice):
    r = client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                    json={"idempotency_key": f"scan-{uuid.uuid4().hex}"})
    assert r.status_code == 202, r.text
    return uuid.UUID(r.json()["run_id"])


def test_spend_shows_and_the_guard_holds_then_releases(client, world, alice, maker, owner_db,
                                                       make_token, drain, monkeypatch):
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "10")
    usage(client, make_token, owner_db, world, 3.0)
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()["ai_spend"]
    assert (s["today_usd"], s["month_usd"], s["budget_usd"], s["guard_on"]) == (3, 3, 10, False)
    usage(client, make_token, owner_db, world, 5.5)  # 85% of the budget
    out = Worker(maker).cost_guard()[str(world.tenant_a)]
    assert out["guard_on"] and out["alerted"]
    assert Worker(maker).cost_guard() == {}  # one alert per month
    alerts = owner_db.scalars(select(Event).where(Event.tenant_id == world.tenant_a,
                                                  Event.type == "alert.raised")).all()
    assert len(alerts) == 1 and "85%" in alerts[0].payload["message"]
    run = scan(client, world, alice)  # an idea scan is non-essential: it waits
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(6):
        w.run_once()
    t = owner_db.scalar(select(Task).where(Task.run_id == run))
    assert t.status == "queued"
    m = client.get(f"/tenants/{world.tenant_a}/companies-morning", headers=alice).json()
    assert "AI SPEND: today $8.50 · this month $8.50 of $10.00 (85%)" in m["text"]
    assert "non-essential agents are paused" in m["text"]
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "50")  # Steady raises the budget
    for _ in range(3):
        w.run_once()
    owner_db.expire_all()
    assert owner_db.get(Task, t.id).status != "queued"  # it runs again by itself


def test_essential_work_keeps_running(client, world, alice, maker, owner_db, make_token,
                                      drain, monkeypatch):
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "10")
    usage(client, make_token, owner_db, world, 9.0)
    rid = uuid.UUID(new_run(client, world, make_token))  # Steady's own command (plan)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    t = owner_db.scalar(select(Task).where(Task.run_id == rid))
    assert t.kind == "plan" and t.status != "queued"
    assert G.NON_ESSENTIAL.isdisjoint({"plan", "whop_sync", "receipt_check", "signal_scan",
                                       "invoice_remind", "refund_prepare", "venture_step",
                                       "sale_thanks", "sale_onboard"})

"""ADR-154: the cost-guard audit (monthly cap, a daily cap, a per-job cap) and the plain-words
"safe to leave running" status on Home, from real checks only."""

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import auth, run_state
from sqlalchemy import select, update
from test_cost_guard import scan, usage
from test_models_ai import PLAN, Recorder, anthropic_message, anthropic_provider, start_plan

from jackson_api import cost_guard as G
from jackson_api import leave_running as L
from jackson_api.db import bind_tenant
from jackson_api.models import Launch, ModelUsage, Task
from jackson_api.models_ai import ModelRouter
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_caps_follow_the_monthly_budget_unless_set(monkeypatch):
    for v in ("MODEL_MONTHLY_BUDGET_USD", "MODEL_DAILY_BUDGET_USD", "MODEL_RUN_BUDGET_USD"):
        monkeypatch.delenv(v, raising=False)
    assert (G.budget_usd(), G.daily_budget_usd(), G.run_budget_usd()) == (20, 5, 2)
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "1")
    assert G.daily_budget_usd() == 0.25 and G.run_budget_usd() == 1  # never above the month
    monkeypatch.setenv("MODEL_DAILY_BUDGET_USD", "0.5")
    monkeypatch.setenv("MODEL_RUN_BUDGET_USD", "0.1")
    assert G.daily_budget_usd() == 0.5 and G.run_budget_usd() == 0.1
    monkeypatch.setenv("MODEL_RUN_BUDGET_USD", "nonsense")
    assert G.run_budget_usd() is None


def test_todays_cap_holds_extra_work_until_tomorrow(client, world, alice, maker, owner_db,
                                                    make_token, drain, monkeypatch):
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "100")  # the month is far from 80%
    monkeypatch.setenv("MODEL_DAILY_BUDGET_USD", "4")
    usage(client, make_token, owner_db, world, 4.5)  # today's cap is passed
    s = G.spend(owner_db, world.tenant_a)
    assert not s["guard_on"] and s["day_guard_on"]
    run = scan(client, world, alice)  # an idea scan is extra work: it waits
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(6):
        w.run_once()
    bind_tenant(owner_db, world.tenant_a)
    t = owner_db.scalar(select(Task).where(Task.run_id == run))
    assert t.status == "queued"
    monkeypatch.setenv("MODEL_DAILY_BUDGET_USD", "10")  # (as on a new day)
    for _ in range(3):
        w.run_once()
    owner_db.expire_all()
    assert owner_db.get(Task, t.id).status != "queued"


def test_one_job_cant_spend_past_its_cap(client, world, make_token, maker, owner_db, drain,
                                         monkeypatch):
    monkeypatch.setenv("MODEL_RUN_BUDGET_USD", "0.05")
    rec = Recorder(body=anthropic_message(json.dumps(PLAN)))
    w = Worker(maker, router=ModelRouter(providers={"anthropic": anthropic_provider(rec)}),
               retry_base_seconds=0, model_monthly_budget_usd=50)
    rid = start_plan(client, world, make_token)
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add(ModelUsage(tenant_id=world.tenant_a, run_id=uuid.UUID(rid),
                            provider="anthropic", model="m", mode="live", profile="standard",
                            input_tokens=1, output_tokens=1, cost_usd_micros=60_000))
    owner_db.commit()
    w.run_once()
    run, tasks = run_state(owner_db, rid)
    assert rec.requests == []  # stopped before calling the model
    assert run.status == "failed" and "this job's AI budget is used up" in tasks[0].error


def test_safe_to_leave_running_says_why(client, world, alice, owner_db, make_token,
                                        monkeypatch):
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "20")
    r = client.get(f"/tenants/{world.tenant_a}/app/home", headers=alice).json()["safe"]
    assert r["safe"] and r["headline"] == "Safe to leave running."
    keys = {c["key"]: c for c in r["checks"]}
    assert list(keys) == ["limits", "approvals", "database", "worker", "failures"]
    assert "$0.00 of $20.00 this month" in keys["limits"]["words"]
    assert "at most $2.00 per job" in keys["limits"]["words"]
    assert "without your yes" in keys["approvals"]["words"]
    assert "Railway" in r["railway_backups"] and "can't see" in r["railway_backups"]

    # no budget: not safe, with the fix
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "0")
    r = L.status(owner_db, world.tenant_a)
    assert not r["safe"] and r["headline"].startswith("Not safe to leave running yet")
    assert "MODEL_MONTHLY_BUDGET_USD" in r["checks"][0]["fix"]
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "20")

    # an essential job waiting 40 minutes: the worker may be down
    rid = start_plan(client, world, make_token)
    owner_db.execute(update(Task).where(Task.run_id == uuid.UUID(rid)).values(
        created_at=datetime.now(UTC)
        - timedelta(minutes=40)))
    owner_db.commit()
    r = L.status(owner_db, world.tenant_a)
    w = {c["key"]: c for c in r["checks"]}["worker"]
    assert not r["safe"] and not w["ok"] and "worker may be down" in w["words"]

    # Global Stop on: safe, nothing runs
    client.post(f"/tenants/{world.tenant_a}/stop", headers=alice, json={"reason": "drill"})
    r = L.status(owner_db, world.tenant_a)
    assert r["safe"] and r["stopped"] and "Global Stop is on" in r["headline"]
    client.post(f"/tenants/{world.tenant_a}/resume", headers=alice)


def test_an_active_launch_is_named_with_its_caps(owner_db, world):
    from jackson_api.models import User

    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    now = datetime.now(UTC)
    owner_db.add(Launch(tenant_id=world.tenant_a, business_id=world.biz_a, title="STU push",
                        status="active", total_budget_cents=5000, daily_cap_cents=500,
                        channels={}, kill_rules={}, approved_by=uid, approved_at=now,
                        starts_at=now, ends_at=now + timedelta(days=7)))
    owner_db.commit()
    r = L.status(owner_db, world.tenant_a)
    a = {c["key"]: c for c in r["checks"]}["approvals"]
    assert a["warn"] and "STU push (up to $5.00/day, $50.00 total)" in a["words"]


def test_home_shows_the_card(client, world, make_token, monkeypatch):
    from test_console_ui import console

    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "20")
    with console(client, world, make_token(world.alice),
                 viewport={"width": 390, "height": 844}) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#safe54", timeout=15_000)
        assert page.get_attribute("#safe54", "data-safe") == "yes"
        text = page.inner_text("#safe54")
        assert "Safe to leave running." in text and "per job" in text
        assert page.locator("#safe54 li[data-check=database]").count() == 1
        shots = os.environ.get("CITY_SHOTS")
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
            page.locator("#safe54").screenshot(path=str(Path(shots) / "phone-safe.png"))
        assert not errors, errors

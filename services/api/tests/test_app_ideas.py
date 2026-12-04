"""ADR-105: the Ideas tab. Pending / Executing / Completed / Rejected; an idea's analysis,
an ESTIMATE profit range built from its own inputs (assumptions move, sourced inputs stay),
cost to execute, risks and departments; EXECUTE is the one Launch approval; Reject."""

import uuid

import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz

from jackson_api.app44 import profit_range
from jackson_api.db import bind_tenant
from jackson_api.models import Launch, Opportunity

SRC = "https://www.youtube.com/watch?v=real01"
ECON = {"price_usd": 40, "unit_cost_usd": 10, "units_per_month": 20,
        "monthly_profit_usd": 600, "assumptions": 1, "inputs": [
            {"name": "price", "value": 40, "source": SRC},
            {"name": "buyers per month", "value": 20, "source": "assumption"}]}
PLAN = {"budget_usd": 25, "days": 10, "steps": [
    {"kind": "course_build", "title": "Build the course draft", "params": {}},
    {"kind": "research", "title": "Research the niche", "params": {"terms": "trade skills"}},
    {"kind": "human", "title": "Record the intro video",
     "params": {"ask": "Record a 2 minute intro"}}]}


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def idea(owner_db, world, title="Trades starter course"):
    bind_tenant(owner_db, world.tenant_a)
    o = Opportunity(tenant_id=world.tenant_a, title=title, dedupe_key=f"idea:{uuid.uuid4()}",
                    category="courses", summary="Starter course for new tradespeople.",
                    sources=[{"url": SRC, "fact": "120k views in a week"}],
                    scores={"probability": 0.6, "reason": "proven demand", "plan": PLAN,
                            "next_step": "plan"}, score=60.0, economics=ECON,
                    created_by="run")
    owner_db.add(o)
    owner_db.commit()
    return str(o.id)


def test_range_moves_only_the_assumptions():
    r = profit_range(ECON)
    assert r["label"] == "ESTIMATE" and r["low_usd"] < 600 < r["high_usd"]
    assert r["assumptions"] == ["buyers per month: 20 (assumption)"]
    assert r["sourced"] == [f"price: 40 ({SRC})"]
    sure = {**ECON, "inputs": [ECON["inputs"][0]]}
    assert profit_range(sure)["low_usd"] == profit_range(sure)["high_usd"] == 600
    assert profit_range(None) is None


def test_detail_execute_and_reject(client, world, alice, owner_db, make_token):
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    other = idea(owner_db, world, "Second idea")
    r = client.get(f"/tenants/{world.tenant_a}/app/ideas", headers=alice).json()
    # 2 ideas + STU's 2 marketing plans (ADR-162)
    assert r["counts"] == {"pending": 4, "executing": 0, "completed": 0, "rejected": 0}
    d = client.get(f"/tenants/{world.tenant_a}/app/ideas/{oid}", headers=alice).json()
    assert d["range"]["label"] == "ESTIMATE" and d["cost"]["plan_budget_usd"] == 25
    assert {x["name"] for x in d["departments"]} == {"Courses", "R&D", "You"}
    assert any("60% chance" in x for x in d["risks"])
    assert any("only you can do" in x for x in d["risks"])
    assert d["executable"] and d["bucket"] == "pending"
    assert d["covers"] == []  # this plan posts nowhere: EXECUTE pre-approves no channel
    viewer = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute",
                         headers=auth(make_token, world.carol), json={})
    assert viewer.status_code == 403
    x = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute", headers=alice,
                    json={})
    assert x.status_code == 200, x.text
    assert x.json()["status"] == "active" and x.json()["total_budget_cents"] == 2500
    again = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute", headers=alice,
                        json={})
    assert again.status_code == 409
    client.post(f"/tenants/{world.tenant_a}/opportunities/{other}/status", headers=alice,
                json={"status": "rejected"})
    r = client.get(f"/tenants/{world.tenant_a}/app/ideas", headers=alice).json()
    assert r["counts"] == {"pending": 2, "executing": 1, "completed": 0, "rejected": 1}
    assert r["executing"][0]["launch"]["status"] == "active"


def test_execute_lists_every_channel_it_preapproves(client, world, alice, owner_db):
    """ADR-105: what EXECUTE covers is shown before the yes (accounts it may post to)."""
    oid = idea(owner_db, world, "Social idea")
    bind_tenant(owner_db, world.tenant_a)
    o = owner_db.get(Opportunity, uuid.UUID(oid))
    o.scores = {**o.scores, "plan": {**PLAN, "steps": PLAN["steps"] + [
        {"kind": "social_post", "title": "Post the launch", "params": {"channel": "instagram"}},
        {"kind": "community_post", "title": "Share it", "params": {}}]}}
    owner_db.commit()
    d = client.get(f"/tenants/{world.tenant_a}/app/ideas/{oid}", headers=alice).json()
    # ADR-125: posting without asking is opt-in per channel, default OFF
    assert not any("without asking again" in c for c in d["covers"]), d["covers"]
    assert d["auto_post_channels"] == ["instagram", "reddit"]
    courses_biz(owner_db, world, name="Steady Trades University")
    r = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute", headers=alice,
                    json={"auto_post": ["reddit"]})
    assert r.status_code == 200, r.text
    la = owner_db.scalar(select(Launch).where(Launch.opportunity_id == uuid.UUID(oid)))
    owner_db.refresh(la)
    assert la.channels["social"]["accounts"] == ["reddit"]  # only what Steady ticked

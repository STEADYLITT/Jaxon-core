"""The Reality Test (ADR-126). Track A: a week of STU post drafts with a marked checkout
placeholder that blocks Post until Steady sets the link. Track B: Jackson ranks the sourced
ideas, picks one, and prepares drafts only (Netlify DRAFT preview, 3 posts, a plan with the
stop rule, a Shopify DRAFT product that waits for approval). Counters count only verified
events."""

import json
import uuid

import httpx
import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz, whop  # noqa: F401

from jackson_api import reality as R
from jackson_api.connectors import hosting
from jackson_api.db import bind_tenant
from jackson_api.models import (
    Approval,
    Business,
    ContentItem,
    Opportunity,
    RevenueEntry,
    Task,
    ToolGrant,
    User,
)
from jackson_api.worker import Worker

SRC = "https://example.com/evidence"


def idea(owner_db, world, title, line, price, prob=0.5, plan_budget=10, ads=False,
         sources=2):
    bind_tenant(owner_db, world.tenant_a)
    steps = [{"kind": "research", "title": "r", "params": {"terms": ["x"]}}]
    if ads:
        steps.append({"kind": "ad_draft", "title": "ad", "params": {}})
    o = Opportunity(tenant_id=world.tenant_a, title=title, dedupe_key=f"idea:{uuid.uuid4()}",
                    category=line, summary=f"{title} for tradespeople.",
                    sources=[{"url": f"{SRC}/{i}", "fact": "f"} for i in range(sources)],
                    scores={"probability": prob, "plan": {"steps": steps,
                                                          "budget_usd": plan_budget}},
                    score=prob * 100,
                    economics={"price_usd": price, "unit_cost_usd": 0,
                               "units_per_month": 5, "inputs": []} if price else None,
                    created_by="run")
    owner_db.add(o)
    owner_db.commit()
    return str(o.id)


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


@pytest.fixture()
def live_hands(monkeypatch):
    for k, v in {"SHOPIFY_STORE_DOMAIN": "s.myshopify.com", "SHOPIFY_ADMIN_API_TOKEN": "t",
                 "NETLIFY_AUTH_TOKEN": "n", "UPLOADPOST_API_KEY": "u",
                 "UPLOADPOST_USER": "steady"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # the MOCK model: no network
    real = R._live
    monkeypatch.setattr(R, "_live", lambda cids: {**real(cids), "models": True})


def test_the_pick_is_the_idea_best_suited_to_sell_with_live_hands(client, world, h, owner_db,
                                                                  live_hands):
    idea(owner_db, world, "Pricing calculator app", "factory", 19, prob=0.4)
    best = idea(owner_db, world, "Estimating mini-course", "courses", 29, prob=0.6)
    idea(owner_db, world, "Handmade tool rolls", "ecommerce", None, prob=0.9)  # no price
    idea(owner_db, world, "Duplex flip", "realestate", 9000, prob=0.9)  # not sellable here
    idea(owner_db, world, "Paid ads funnel", "courses", 49, prob=0.6, plan_budget=200,
         ads=True)
    r = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["ranking"]
    assert r["pick"]["id"] == best and len(r["top3"]) == 3
    assert all(x["title"] != "Duplex flip" for x in r["top3"])
    assert any("digital product" in w for w in r["pick"]["why"])
    rolls = [x for x in r["top3"] if x["title"] == "Handmade tool rolls"]
    assert all("no price in its economics yet" in x["blockers"] for x in rolls)


def test_hands_not_live_are_named_as_blockers(client, world, h, owner_db, monkeypatch):
    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    idea(owner_db, world, "Estimating mini-course", "courses", 29)
    r = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["ranking"]
    assert any("Netlify" in b for b in r["pick"]["blockers"])


def netlify_fake(calls):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, req.content))
        if req.method == "GET" and req.url.path.endswith("/sites"):
            return httpx.Response(200, json=[])
        if req.method == "POST" and req.url.path.endswith("/sites"):
            return httpx.Response(201, json={"id": "site1", "name": "x"})
        if req.method == "POST" and req.url.path.endswith("/deploys"):
            body = json.loads(req.content)
            return httpx.Response(200, json={"id": "dep1", "state": "uploading",
                                             "required": list(body["files"].values())})
        if req.method == "PUT":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"id": "dep1", "state": "ready",
                                         "deploy_ssl_url": "https://dep1--x.netlify.app"})
    return handler


def test_track_b_prepares_drafts_only(client, world, h, owner_db, maker, drain, live_hands,
                                      monkeypatch):
    calls = []
    monkeypatch.setattr(hosting, "_new_client", lambda: httpx.Client(
        transport=httpx.MockTransport(netlify_fake(calls))))
    oid = idea(owner_db, world, "Estimating mini-course", "courses", 29, prob=0.6)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    owner_db.add(ToolGrant(tenant_id=world.tenant_a, tool_name="shopify.drafts",
                           status="active", config={}, granted_by=uid))
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    assert r.status_code == 200 and any("picked" in x for x in r.json()["queued"])
    b = owner_db.scalar(select(Business).where(Business.source_system == "reality_test"))
    assert b.source_id == oid and b.autonomy_level == 1
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    # the landing page is a Netlify DRAFT deploy (never the published site)
    deploy = next(c for c in calls if c[0] == "POST" and c[1].endswith("/deploys"))
    assert json.loads(deploy[2])["draft"] is True
    board = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_b"]
    assert board["preview_url"] == "https://dep1--x.netlify.app"
    steps = {s["key"]: s for s in board["steps"]}
    assert steps["preview"]["done"] and steps["posts"]["done"] and steps["plan"]["done"]
    assert "1 real sale in 14 days" in board["plan"] and "Stop if" in board["plan"]
    assert board["posted"] == 0 and board["sales"] == 0 and board["cents_in"] == 0
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == b.id)).all()
    assert len(posts) == 3 and all(p.status in ("draft", "in_review") for p in posts)
    assert all(R.PLACEHOLDER in p.body for p in posts)
    # the Shopify DRAFT product waits for Steady's approval (autonomy 1): nothing created
    t = owner_db.scalar(select(Task).where(Task.kind == "reality_shopify"))
    assert t is not None and t.status == "waiting_approval", t.error
    ap = owner_db.scalar(select(Approval).where(Approval.task_id == t.id))
    assert "DRAFT" in ap.description and "nobody can buy it" in ap.description
    # starting again changes nothing (idempotent)
    again = client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h).json()
    assert again["queued"] == []


def test_track_a_week_of_posts_and_the_checkout_placeholder(client, world, h, owner_db, maker,
                                                            drain, monkeypatch):
    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)).all()
    assert len(posts) == 7 and all(R.PLACEHOLDER in p.body for p in posts)
    # Post refuses while the checkout link is a placeholder
    r = client.post(f"/tenants/{world.tenant_a}/content/{posts[0].id}/post", headers=h,
                    json={})
    assert r.status_code == 409 and "PLACEHOLDER" in r.text
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    steps = {s["key"]: s for s in a["steps"]}
    assert steps["posts"]["done"] and not steps["checkout"]["done"]
    assert a["sales"] == 0 and a["leads"] == 0 and a["posted"] == 0
    # Steady sets the link: the drafts carry it and can be posted
    bad = client.post(f"/tenants/{world.tenant_a}/app/reality/checkout", headers=h,
                      json={"business_id": str(stu), "url": "not a link"})
    assert bad.status_code == 422
    ok = client.post(f"/tenants/{world.tenant_a}/app/reality/checkout", headers=h,
                     json={"business_id": str(stu), "url": "https://steady.example/enroll"})
    assert ok.status_code == 200 and ok.json()["drafts_updated"] == 7
    owner_db.expire_all()
    assert all("https://steady.example/enroll" in p.body for p in owner_db.scalars(
        select(ContentItem).where(ContentItem.business_id == stu)))
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    assert {s["key"]: s for s in a["steps"]}["checkout"]["done"]


def test_only_verified_sales_count(client, world, h, owner_db):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add_all([
        RevenueEntry(tenant_id=world.tenant_a, business_id=stu, kind="actual",
                     amount_cents=5000, period="2026-12", source="manual", reference="typed"),
        RevenueEntry(tenant_id=world.tenant_a, business_id=stu, kind="estimate",
                     amount_cents=9000, period="2026-12", source="whop", reference="e1"),
        RevenueEntry(tenant_id=world.tenant_a, business_id=stu, kind="actual",
                     amount_cents=2900, period="2026-12", source="whop", reference="pay_1")])
    owner_db.commit()
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    assert a["sales"] == 1 and a["cents_in"] == 2900  # the manual and estimate rows don't


def test_track_a_uses_the_real_whop_checkout_and_has_no_whop_history(
        client, world, h, owner_db, maker, drain, whop, monkeypatch):  # noqa: F811
    """ADR-127/128: STU starts selling on Whop now. The posts carry the purchase link of
    STU's visible Whop plan, read from the plans API (the hidden plan is ignored). No Whop
    history is implied, and the webhook is the first-run step."""
    from jackson_api import whop_sync as WS

    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    WS.ensure(owner_db, world.tenant_a, uid, {"WHOP_API_KEY": "k"})
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)).all()
    assert len(posts) == 7
    assert all("https://whop.com/checkout/plan_49" in p.body for p in posts)
    assert not any(R.PLACEHOLDER in p.body for p in posts)
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    assert a["checkout_link"] == "https://whop.com/checkout/plan_49"
    assert a["checkout_source"] == "Whop plans API"
    assert "past_sales" not in a  # ADR-128: no Whop history is implied
    steps = {x["key"]: x for x in a["steps"]}
    assert not steps["webhook"]["done"] and "WHOP_WEBHOOK_SECRET" in steps["webhook"]["note"]

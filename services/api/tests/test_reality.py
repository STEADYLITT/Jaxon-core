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
    b = owner_db.scalar(select(Business).where(Business.tenant_id == world.tenant_a,
                                               Business.source_system == "reality_test"))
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


def test_checkout_recheck_says_create_the_plan_then_fills_the_drafts(
        client, world, h, owner_db, maker, drain, whop, monkeypatch):  # noqa: F811
    """ADR-133: the card shows the latest Whop check in plain words, never a stale API error.
    With no STU plan in Whop it says to create the plan first; after Re-check finds the
    plan, the drafts carry the real link. Real $ out is explained."""
    from jackson_api.models import RunEvent

    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    plans, whop.plans = whop.plans, []  # no plan for STU in Whop yet
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    posts = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == stu)).all()
    assert posts and all(R.PLACEHOLDER in p.body for p in posts)
    # an old run stored Whop's old error: the card must not show it once a check exists
    ev = owner_db.scalar(select(RunEvent).where(RunEvent.type == "reality.stu_week",
                                                RunEvent.tenant_id == world.tenant_a))
    ev.data = {**ev.data, "checkout": {"error": "Whop refused the product list: Use "
                                                "account_id instead of company_id"}}
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/app/reality/checkout/refresh", headers=h)
    assert r.status_code == 200 and r.json()["ok"] is False
    assert "create the plan in Whop first" in r.json()["note"]
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    note = {x["key"]: x for x in a["steps"]}["checkout"]["note"]
    assert "create the plan in Whop first" in note and "company_id" not in note
    assert "Real $ out is what was really paid" in a["out_note"]
    assert a["cents_out_ai"] + a["cents_out_spend"] == a["cents_out"]
    # Steady creates the plan in Whop, presses Re-check: the drafts carry the real link
    whop.plans = plans
    r = client.post(f"/tenants/{world.tenant_a}/app/reality/checkout/refresh", headers=h)
    assert r.json()["url"] == "https://whop.com/checkout/plan_49"
    assert r.json()["drafts_updated"] == len(posts)
    owner_db.expire_all()
    assert all("https://whop.com/checkout/plan_49" in p.body for p in owner_db.scalars(
        select(ContentItem).where(ContentItem.business_id == stu)))
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    steps = {x["key"]: x for x in a["steps"]}
    assert steps["checkout"]["done"] and a["checkout_source"] == "Whop plans API"
    # a link Steady sets himself always wins over Whop's
    client.post(f"/tenants/{world.tenant_a}/app/reality/checkout", headers=h,
                json={"business_id": str(stu), "url": "https://steady.example/enroll"})
    client.post(f"/tenants/{world.tenant_a}/app/reality/checkout/refresh", headers=h)
    a = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_a"]
    assert a["checkout_link"] == "https://steady.example/enroll"
    assert a["checkout_source"] == "set by Steady"


class FakeShop:
    def __init__(self, orders=None, error=None):
        self.orders, self.error, self.calls = orders or [], error, 0

    def paid_orders_for(self, product_id, since_iso):
        self.calls += 1
        if self.error:
            raise R.NonRetryableError(self.error)
        return [o for o in self.orders if o["product"] == product_id]


def track_b_with_product(owner_db, world):
    from jackson_api.models import ShopProduct

    oid = idea(owner_db, world, "Estimating mini-course", "courses", 29)
    b = Business(tenant_id=world.tenant_a, name="Estimating mini-course", kind="digital_product",
                 line="courses", source_system="reality_test", source_id=oid, autonomy_level=1)
    owner_db.add(b)
    owner_db.flush()
    owner_db.add(ShopProduct(tenant_id=world.tenant_a, business_id=b.id, backend="shopify",
                             store="s.myshopify.com", external_id="gid://shopify/Product/7",
                             handle="estimating", title="Estimating mini-course",
                             price_cents=2900, status="ACTIVE", admin_url="https://admin/7",
                             opportunity_id=uuid.UUID(oid), payload={}))
    owner_db.commit()
    return b


def test_track_b_real_sales_are_read_from_shopify_orders_once(client, world, h, owner_db, maker,
                                                              drain, monkeypatch):
    """ADR-134: Jackson reads the product's paid orders from Shopify (read only); each paid
    order is one verified sale, recorded once, and lights up Home and the City."""
    from jackson_api import live_tiles
    from jackson_api.connectors import shopify as S
    from jackson_api.models import Event

    b = track_b_with_product(owner_db, world)
    shop = FakeShop([
        {"order_id": "gid://shopify/Order/1", "name": "#1001", "created_at": "2026-12-03T10:00:00Z",
         "cents": 2900, "currency": "USD", "product": "gid://shopify/Product/7"},
        {"order_id": "gid://shopify/Order/2", "name": "#1002", "created_at": "2026-12-03T11:00:00Z",
         "cents": 999, "currency": "USD", "product": "gid://shopify/Product/OTHER"}])
    monkeypatch.setattr(S, "live_config", lambda: {"domain": "s.myshopify.com", "auth": "token"})
    monkeypatch.setattr(live_tiles, "_shopify", lambda: shop)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    assert R.ensure_sales(owner_db, world.tenant_a, uid)
    owner_db.commit()
    assert R.ensure_sales(owner_db, world.tenant_a, uid) == []  # once
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    owner_db.execute(Task.__table__.update().where(Task.kind == "reality_sales",
                                                   Task.status == "queued")
                     .values(next_attempt_at=R.datetime.now(R.UTC)))
    owner_db.commit()
    w.run_once()  # the next hourly check finds the same order: still one sale
    rows = owner_db.scalars(select(RevenueEntry).where(RevenueEntry.business_id == b.id)).all()
    assert [(r.source, r.kind, r.amount_cents) for r in rows] == [("shopify", "actual", 2900)]
    assert owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                               Event.type == "revenue.recorded")) is not None
    t = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_b"]
    assert t["sales"] == 1 and t["cents_in"] == 2900
    sale = {s["key"]: s for s in t["steps"]}["sale"]
    assert sale["done"] and "1 paid order(s) read from Shopify" in sale["note"]
    assert shop.calls == 2


def test_track_b_sales_check_says_why_when_shopify_refuses(client, world, h, owner_db, maker,
                                                          drain, monkeypatch):
    from jackson_api import live_tiles
    from jackson_api.connectors import shopify as S

    track_b_with_product(owner_db, world)
    monkeypatch.setattr(S, "live_config", lambda: {"domain": "s.myshopify.com", "auth": "token"})
    monkeypatch.setattr(live_tiles, "_shopify", lambda: FakeShop(
        error="Shopify GraphQL error: Access denied for orders field (read_orders)"))
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    R.ensure_sales(owner_db, world.tenant_a, uid)
    owner_db.commit()
    Worker(maker, retry_base_seconds=0).run_once()
    t = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["track_b"]
    note = {s["key"]: s for s in t["steps"]}["sale"]["note"]
    assert "Shopify didn't share orders" in note and "read_orders" in note


def test_paid_orders_parser_reads_the_real_shape():
    from jackson_api.connectors.shopify import ShopifyAdmin

    body = {"data": {"orders": {"edges": [{"node": {
        "id": "gid://shopify/Order/9", "name": "#9", "createdAt": "2026-12-03T00:00:00Z",
        "displayFinancialStatus": "PAID", "lineItems": {"edges": [
            {"node": {"quantity": 1, "product": {"id": "gid://shopify/Product/7"},
                      "originalTotalSet": {"shopMoney": {"amount": "29.00",
                                                         "currencyCode": "USD"}}}},
            {"node": {"quantity": 1, "product": {"id": "gid://shopify/Product/8"},
                      "originalTotalSet": {"shopMoney": {"amount": "5.00",
                                                         "currencyCode": "USD"}}}}]}}}],
        "pageInfo": {"hasNextPage": False, "endCursor": None}}}}
    seen = {}

    def handler(req):
        seen["q"] = json.loads(req.content)["variables"]["q"]
        return httpx.Response(200, json=body)
    api = ShopifyAdmin("s.myshopify.com", "tok", client=httpx.Client(
        transport=httpx.MockTransport(handler)))
    out = api.paid_orders_for("gid://shopify/Product/7", "2026-12-02T08:00:00+00:00")
    assert out == [{"order_id": "gid://shopify/Order/9", "name": "#9",
                    "created_at": "2026-12-03T00:00:00Z", "cents": 2900, "currency": "USD"}]
    assert seen["q"] == "financial_status:paid created_at:>=2026-12-02"

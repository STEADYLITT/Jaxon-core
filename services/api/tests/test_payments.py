"""Payments (ADR-141): Whop LIVE / Shopify draft-only / Stripe not built, from real state,
and a per-company "where it sells" setting that decides the checkout link in drafts."""

from conftest import auth
from sqlalchemy import select
from test_reality import track_b_with_product
from test_whop import courses_biz, whop  # noqa: F401

from jackson_api import payments as P
from jackson_api import reality as R
from jackson_api.db import bind_tenant
from jackson_api.models import AuditEvent, Business, ContentItem, KnowledgeDoc, ShopProduct


def draft(owner_db, world, bid, body):
    c = ContentItem(tenant_id=world.tenant_a, business_id=bid, kind="post", channel="facebook",
                    title="t", body=body, hashtags=[], sponsored=False, assets=[],
                    status="in_review", review={"passed": True})
    owner_db.add(c)
    owner_db.commit()
    return c.id


def body(owner_db, cid):
    owner_db.expire_all()
    return owner_db.get(ContentItem, cid).body


def test_providers_read_real_state(client, world, make_token, owner_db, monkeypatch):
    for k in ("WHOP_API_KEY", "SHOPIFY_STORE_DOMAIN", "SHOPIFY_ADMIN_API_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    h = auth(make_token, world.alice)
    p = client.get(f"/tenants/{world.tenant_a}/app/payments", headers=h).json()
    st = {x["id"]: x["state"] for x in p["providers"]}
    assert st == {"whop": "MOCK", "shopify": "MOCK", "stripe": "NOT BUILT"}
    monkeypatch.setenv("WHOP_API_KEY", "k")
    monkeypatch.setenv("SHOPIFY_STORE_DOMAIN", "s.myshopify.com")
    monkeypatch.setenv("SHOPIFY_ADMIN_API_TOKEN", "t")
    p = client.get(f"/tenants/{world.tenant_a}/app/payments", headers=h).json()
    st = {x["id"]: x for x in p["providers"]}
    assert st["whop"]["state"] == "LIVE" and st["shopify"]["state"] == "DRAFT ONLY"
    assert not st["stripe"]["pickable"]
    # a published real product turns Shopify checkout LIVE
    track_b_with_product(owner_db, world)
    p = client.get(f"/tenants/{world.tenant_a}/app/payments", headers=h).json()
    assert {x["id"]: x["state"] for x in p["providers"]}["shopify"] == "LIVE"


def test_defaults_are_inferred_and_said(client, world, make_token, owner_db):
    stu = courses_biz(owner_db, world, name=R.STU)
    other = courses_biz(owner_db, world, name="Side hustle")
    h = auth(make_token, world.alice)
    rows = {r["business_id"]: r for r in client.get(
        f"/tenants/{world.tenant_a}/app/payments", headers=h).json()["companies"]}
    assert rows[str(stu)]["sells_on"] == "whop" and rows[str(stu)]["inferred"]
    assert not rows[str(stu)]["set"]
    assert rows[str(other)]["sells_on"] is None and rows[str(other)]["problem"] == P.NOT_SET


def test_whop_setting_puts_the_real_plan_link_in_drafts(client, world, make_token, owner_db,
                                                        whop):  # noqa: F811
    bid = courses_biz(owner_db, world, name=R.STU)  # the Whop fake's product
    cid = draft(owner_db, world, bid, f"Learn this.\n\n{R.PLACEHOLDER}")
    h = auth(make_token, world.alice)
    r = client.put(f"/tenants/{world.tenant_a}/companies/{bid}/sells-on", headers=h,
                   json={"sells_on": "whop"})
    assert r.status_code == 200, r.text
    assert r.json()["checkout"] == "https://whop.com/checkout/plan_49"
    assert r.json()["drafts_updated"] == 1
    assert "https://whop.com/checkout/plan_49" in body(owner_db, cid)
    bind_tenant(owner_db, world.tenant_a)
    assert owner_db.scalar(select(AuditEvent.action).where(
        AuditEvent.action == "payments.sells_on_set")) is not None
    c = owner_db.get(ContentItem, cid)
    assert c.approved_by is None  # an edited draft is reviewed again


def test_switching_to_shopify_draft_swaps_the_link_for_the_placeholder_then_publish_fills_it(
        client, world, make_token, owner_db, whop):  # noqa: F811
    bid = courses_biz(owner_db, world, name=R.STU)
    cid = draft(owner_db, world, bid, f"Learn this.\n\n{R.PLACEHOLDER}")
    h = auth(make_token, world.alice)
    url = f"/tenants/{world.tenant_a}/companies/{bid}/sells-on"
    client.put(url, headers=h, json={"sells_on": "whop"})
    owner_db.add(ShopProduct(tenant_id=world.tenant_a, business_id=bid, backend="shopify",
                             store="s.myshopify.com", external_id="gid://shopify/Product/9",
                             handle="wealth", title="W", price_cents=2900, status="DRAFT",
                             payload={}))
    owner_db.commit()
    r = client.put(url, headers=h, json={"sells_on": "shopify"}).json()
    assert r["checkout"] is None and "still a DRAFT" in r["problem"]
    b = body(owner_db, cid)
    assert "whop.com" not in b and R.PLACEHOLDER in b  # never the wrong place to pay
    # Steady publishes the product: the drafts get the real product link
    p = owner_db.scalar(select(ShopProduct).where(ShopProduct.business_id == bid))
    p.status = "ACTIVE"
    owner_db.flush()
    assert P.after_publish(owner_db, world.tenant_a, p) == 1
    owner_db.commit()
    assert "https://s.myshopify.com/products/wealth" in body(owner_db, cid)


def test_stripe_is_refused_and_a_link_steady_set_always_wins(client, world, make_token,
                                                             owner_db, whop):  # noqa: F811
    bid = courses_biz(owner_db, world, name=R.STU)
    h = auth(make_token, world.alice)
    url = f"/tenants/{world.tenant_a}/companies/{bid}/sells-on"
    r = client.put(url, headers=h, json={"sells_on": "stripe"})
    assert r.status_code == 422 and "Stripe isn't built" in r.text
    assert client.put(url, headers=h, json={"sells_on": "paypal"}).status_code == 422
    cid = draft(owner_db, world, bid, f"x\n\n{R.PLACEHOLDER}")
    client.post(f"/tenants/{world.tenant_a}/app/reality/checkout", headers=h,
                json={"business_id": str(bid), "url": "https://pay.example.com/mine"})
    r = client.put(url, headers=h, json={"sells_on": "whop"}).json()
    assert r["checkout"] == "https://pay.example.com/mine" and r["drafts_updated"] == 0
    assert "https://pay.example.com/mine" in body(owner_db, cid)
    bind_tenant(owner_db, world.tenant_a)
    assert owner_db.scalar(select(KnowledgeDoc.written_by).where(
        KnowledgeDoc.business_id == bid, KnowledgeDoc.title == "Checkout link")) == "steady"


def test_only_the_owner_sets_it(client, world, make_token, owner_db):
    bid = courses_biz(owner_db, world, name=R.STU)
    bind_tenant(owner_db, world.tenant_a)
    r = client.put(f"/tenants/{world.tenant_a}/companies/{bid}/sells-on",
                   headers=auth(make_token, world.carol), json={"sells_on": "whop"})
    assert r.status_code in (403, 404)
    owner_db.expire_all()
    assert owner_db.get(Business, bid).sells_on is None


def test_stu_recheck_respects_the_setting(client, world, make_token, owner_db,
                                          whop):  # noqa: F811
    stu = courses_biz(owner_db, world, name=R.STU)
    h = auth(make_token, world.alice)
    client.put(f"/tenants/{world.tenant_a}/companies/{stu}/sells-on", headers=h,
               json={"sells_on": "shopify"})
    r = client.post(f"/tenants/{world.tenant_a}/app/reality/checkout/refresh", headers=h)
    assert r.json()["ok"] is False and "not Whop" in r.json()["note"]

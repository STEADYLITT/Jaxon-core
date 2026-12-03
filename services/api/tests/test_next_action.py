"""ADR-140: ONE next action for Steady, in plain words, from real rows. The same answer on
the Reality Test card (Home) and in the City."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz

from jackson_api import reality as R
from jackson_api.models import ContentItem, Tenant
from jackson_api.worker import Worker


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for v in ("WHOP_WEBHOOK_SECRET", "UPLOADPOST_API_KEY", "UPLOADPOST_USER",
              "NETLIFY_AUTH_TOKEN", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)


def _next(client, world, h):
    return client.get(f"/tenants/{world.tenant_a}/app/next", headers=h).json()


def test_not_started_says_start_the_reality_test(client, world, make_token):
    h = auth(make_token, world.alice)
    n = _next(client, world, h)["next"]
    assert n["key"] == "start" and n["who"] == "steady"
    assert n["where"]["anchor"] == "reality44"


def test_the_road_to_the_first_sale_one_step_at_a_time(client, world, make_token, maker,
                                                       owner_db, drain, monkeypatch):
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    # 0) Claude: without it every draft is a marked MOCK (ADR-142)
    n = _next(client, world, h)["next"]
    assert n["key"] == "claude" and "ANTHROPIC_API_KEY" in n["text"]
    real = R._live
    monkeypatch.setattr(R, "_live", lambda cids: {**real(cids), "models": True})
    out = _next(client, world, h)
    n = out["next"]
    # 1) the Whop webhook secret: only Steady can do it, named by its Railway variable
    assert n["key"] == "webhook_secret" and n["who"] == "steady"
    assert "WHOP_WEBHOOK_SECRET" in n["text"] and n["where"]["anchor"] == "cx-h"
    assert n["done"] < n["total"]
    keys = [s["key"] for s in out["steps"]]
    assert keys.index("claude") < keys.index("webhook_secret") < keys.index("pay") \
        < keys.index("plan") < keys.index("channel") \
        < keys.index("post") < keys.index("sale")
    # 2) secret set, not proven yet: press "Send a test event"
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", "whsec_test")
    assert _next(client, world, h)["next"]["key"] == "webhook_test"
    monkeypatch.setattr(R, "whop_webhook_state", lambda db, tid: {
        "secret_set": True, "verified": True, "note": "verified"})
    # 3) STU's plan in Whop (the checkout link)
    n = _next(client, world, h)["next"]
    assert n["key"] == "plan" and "Re-check Whop" in n["text"]
    client.post(f"/tenants/{world.tenant_a}/app/reality/checkout", headers=h,
                json={"business_id": str(stu), "url": "https://whop.com/checkout/plan_x"})
    # 4) the post channel: Upload-Post
    n = _next(client, world, h)["next"]
    assert n["key"] == "channel" and "UPLOADPOST_API_KEY" in n["text"]
    monkeypatch.setenv("UPLOADPOST_API_KEY", "u")
    monkeypatch.setenv("UPLOADPOST_USER", "steady")
    # 5) Steady's approval: press Post now on one draft
    n = _next(client, world, h)["next"]
    assert n["key"] == "post" and n["where"]["anchor"] == "posts44"
    # 6) a post is really out: nothing to do but wait for the buyer
    monkeypatch.setattr(R, "_posts", lambda db, tid, bid: {
        "posted": 1, "drafts": 6, "approved_not_posted": 0})
    n = _next(client, world, h)["next"]
    assert n["key"] == "sale" and n["who"] == "wait" and n["text"].startswith("Nothing to do")
    assert owner_db.scalar(select(ContentItem.id).where(ContentItem.business_id == stu))


def test_global_stop_comes_first(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    t = owner_db.get(Tenant, world.tenant_a)
    from datetime import UTC, datetime

    t.stopped_at = datetime.now(UTC)
    owner_db.commit()
    n = _next(client, world, h)["next"]
    assert n["key"] == "stop" and "Global Stop" in n["text"]


def test_home_and_city_carry_the_same_next_action(client, world, make_token):
    h = auth(make_token, world.alice)
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    city = client.get(f"/tenants/{world.tenant_a}/city/state", headers=h).json()
    reality = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()
    assert home["next"]["text"] == city["next_action"]["text"] == reality["next"]["text"]
    assert city["next_action"]["url"] == "/console#home/reality44"


def test_first_sale_check_lists_every_blocker_with_its_real_state(client, world, make_token,
                                                                  maker, owner_db, drain,
                                                                  monkeypatch):
    """ADR-142: one screen of every blocker to the first real sale, in order, each done or
    not from real data, with a short name and where to fix it."""
    h = auth(make_token, world.alice)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    steps = {s["key"]: s for s in _next(client, world, h)["steps"]}
    for k in ("claude", "webhook_secret", "pay", "plan", "channel", "post", "sale"):
        assert steps[k]["label"] and steps[k]["where"], k
    assert not steps["webhook_secret"]["done"] and not steps["channel"]["done"]
    assert steps["pay"]["done"] and "Jackson's guess" in steps["pay"]["text"]
    assert steps["drafts"]["done"] and steps["stop"]["done"]
    # Steady says STU sells on Shopify: the plan step now says to publish the product
    client.put(f"/tenants/{world.tenant_a}/companies/{stu}/sells-on", headers=h,
               json={"sells_on": "shopify"})
    steps = {s["key"]: s for s in _next(client, world, h)["steps"]}
    assert "Shopify" in steps["pay"]["text"] and "guess" not in steps["pay"]["text"]
    assert "Publish STU's Shopify product" in steps["plan"]["text"]
    monkeypatch.setenv("UPLOADPOST_API_KEY", "u")
    monkeypatch.setenv("UPLOADPOST_USER", "steady")
    assert {s["key"]: s for s in _next(client, world, h)["steps"]}["channel"]["done"]

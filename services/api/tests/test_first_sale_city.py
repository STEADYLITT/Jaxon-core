"""ADR-159: the City shows the first real sale as an event of its own, with the real amount,
from verified events only: a provider-verified sale (Whop, Shopify or Stripe, with its
reference). Never a TEST sale, a manual entry or a sale a backfill found later."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_sales_check import _due, _start, poll  # noqa: F401
from test_whop import courses_biz, money, signed, whop  # noqa: F401

from jackson_api import city
from jackson_api.db import bind_tenant
from jackson_api.models import Event, RevenueEntry
from jackson_api.worker import Worker


def _sales(owner_db, t):
    owner_db.expire_all()
    return owner_db.scalars(select(Event).where(Event.tenant_id == t,
                                                Event.type == "revenue.recorded")
                            .order_by(Event.id)).all()


def _row(owner_db, t, ref, source="whop", cents=2900):
    owner_db.add(RevenueEntry(tenant_id=t, kind="actual", amount_cents=cents, currency="usd",
                              period="2026-12", source=source, reference=ref))
    owner_db.flush()


def _snap(client, world, make_token):
    return client.get(f"/tenants/{world.tenant_a}/city/state",
                      headers=auth(make_token, world.alice)).json()


def test_the_first_verified_sale_is_marked_once_with_the_real_amount(world, owner_db):
    t = world.tenant_a
    bind_tenant(owner_db, t)
    # a manual entry and a TEST sale never count, and never set it off
    _row(owner_db, t, "manual:1", source="manual")
    city.sale(owner_db, t, payload={"amount_cents": 500, "source": "manual", "reference": "m1"})
    city.sale(owner_db, t, payload={"amount_cents": 4900, "source": "whop", "reference": ""})
    assert city.first_sale(owner_db, t) is None
    _row(owner_db, t, "whop:pay_A")
    first = city.sale(owner_db, t, payload={"amount_cents": 2900, "source": "whop",
                                             "reference": "whop:pay_A"})
    _row(owner_db, t, "shopify:9", source="shopify", cents=4700)
    later = city.sale(owner_db, t, payload={"amount_cents": 4700, "source": "shopify",
                                             "reference": "shopify:9"})
    owner_db.commit()
    assert first.payload["first_sale"] is True
    assert "first_sale" not in later.payload
    assert [e.payload.get("first_sale") for e in _sales(owner_db, t)] == [None, None, True, None]
    fs = city.first_sale(owner_db, t)
    assert fs["event_id"] == first.id and fs["amount_cents"] == 2900 and fs["source"] == "whop"


def test_a_sale_after_an_old_backfilled_sale_is_not_the_first(world, owner_db, maker, drain,
                                                               poll):  # noqa: F811
    """The 15-minute Whop check finds a fresh sale, but the backfill already counted an
    older one (no fireworks for it), so this is not the first real sale."""
    t = world.tenant_a
    courses_biz(owner_db, world, name="Steady Trades University")
    _start(owner_db, world)
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()  # backfill: pay_1 counted, nothing lit
    poll.payments.insert(0, {
        "id": "pay_new", "status": "paid", "substatus": "succeeded", "currency": "usd",
        "total": money("49.00"), "refunded_amount": money("0.00"),
        "created_at": datetime.now(UTC).isoformat(), "product_id": "prod_COURSE",
        "variant_id": "plan_49", "metadata": {}})
    _due(owner_db)
    w.run_once()
    (ev,) = _sales(owner_db, t)
    assert ev.payload["amount_cents"] == 4900 and "first_sale" not in ev.payload
    assert city.first_sale(owner_db, t) is None


def test_the_webhook_first_sale_reaches_the_city_snapshot(client, world, owner_db, make_token,
                                                          whop):  # noqa: F811
    biz = courses_biz(owner_db, world, name="Steady Trades University")
    assert _snap(client, world, make_token)["first_sale"] is None
    # a TEST sale (rehearsal) is shown live but is never the first real sale
    raw, hd = signed({"id": "msg_0", "type": "jackson.rehearsal", "api_version": "v1",
                      "timestamp": "2026-12-05T00:00:00Z", "data": {"id": "r1"}})
    client.post(f"/webhooks/whop/{world.tenant_a}", content=raw, headers=hd)
    assert _snap(client, world, make_token)["first_sale"] is None
    p = {**whop.payments[0], "metadata": {"jackson_business_id": str(biz)}}
    raw, hd = signed({"id": "msg_1", "type": "payment.succeeded", "api_version": "v1",
                      "timestamp": "2026-12-05T00:00:00Z", "data": p})
    assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw,
                       headers=hd).json()["recorded"] == "sale"
    (ev,) = _sales(owner_db, world.tenant_a)
    assert ev.payload["first_sale"] is True and ev.payload["reference"] == "whop:pay_1"
    fs = _snap(client, world, make_token)["first_sale"]
    assert fs["event_id"] == ev.id and fs["amount_cents"] == ev.payload["amount_cents"]
    assert fs["source"] == "whop" and fs["business_id"] == str(biz)
    # the same payment again: "already recorded", no second event, still one first sale
    raw, hd = signed({"id": "msg_2", "type": "payment.succeeded", "api_version": "v1",
                      "timestamp": "2026-12-05T00:00:01Z", "data": p})
    client.post(f"/webhooks/whop/{world.tenant_a}", content=raw, headers=hd)
    assert len(_sales(owner_db, world.tenant_a)) == 1


def test_a_first_shopify_order_is_marked_too(world, owner_db):
    t = world.tenant_a
    bind_tenant(owner_db, t)
    _row(owner_db, t, "shopify:1001", source="shopify", cents=1999)
    e = city.sale(owner_db, t, payload={"amount_cents": 1999, "source": "shopify",
                                         "reference": "shopify:1001"})
    owner_db.commit()
    assert e.payload["first_sale"] is True
    assert city.first_sale(owner_db, t)["amount_cents"] == 1999
    assert datetime.fromisoformat(city.first_sale(owner_db, t)["at"]) > (
        datetime.now(UTC) - timedelta(minutes=5))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_the_city_celebrates_the_first_real_sale(client, world, make_token, owner_db, where,
                                                 monkeypatch, whop):  # noqa: F811
    """A real (verified) Whop sale arrives while the City is open: confetti, the amount and
    where it was verified; no sound. A TEST sale before it does nothing. Closed once, it
    doesn't come back on reload; the badge stays."""
    from test_city_ui import city as open_city
    from test_sales_loop import pay_event
    from test_whop import KEY, SECRET

    monkeypatch.setenv("WHOP_API_KEY", KEY)
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    biz = courses_biz(owner_db, world, name="Replay Trainer")
    kw = {"device": "iPhone 15"} if where == "phone" else {}
    shots = os.environ.get("CITY_SHOTS")
    with open_city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".ticker")
        raw, hd = signed({"id": "msg_0", "type": "jackson.rehearsal", "api_version": "v1",
                          "timestamp": "2026-12-05T00:00:00Z", "data": {"id": "r1"}})
        client.post(f"/webhooks/whop/{world.tenant_a}", content=raw, headers=hd)
        page.wait_for_timeout(2500)
        assert page.locator("#first-sale").count() == 0  # a TEST sale never sets it off
        assert page.locator("#fs-badge").count() == 0
        raw, hd = signed(pay_event(biz, total="49.00"))
        assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw,
                           headers=hd).json()["recorded"] == "sale"
        fs = page.wait_for_selector("#first-sale", timeout=30_000)  # slow CI runners
        assert "FIRST REAL SALE" in fs.inner_text() and "$49.00" in fs.inner_text()
        assert "Verified by Whop" in fs.inner_text()
        assert page.locator("#first-sale .fs-confetti i").count() == 90
        assert page.locator("audio, video").count() == 0  # sound off: nothing to play
        if shots:
            page.wait_for_timeout(1200)
            Path(shots).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=f"{shots}/{where}-first-sale.png")
        page.locator("#first-sale").click()  # tap to close
        page.wait_for_selector("#first-sale", state="detached")
        page.wait_for_selector(".ticker li:has-text('FIRST REAL SALE Revenue $49.00')")
        page.reload()
        page.wait_for_selector("#fs-badge:has-text('First real sale: $49.00')")
        page.wait_for_timeout(1500)
        assert page.locator("#first-sale").count() == 0  # seen once: not again
        if shots:
            page.screenshot(path=f"{shots}/{where}-first-sale-badge.png")
        assert not problems, problems


def test_reduced_motion_shows_the_amount_without_confetti(client, world, make_token,
                                                          owner_db, whop):  # noqa: F811
    from test_city_ui import city as open_city

    t = world.tenant_a
    bind_tenant(owner_db, t)
    _row(owner_db, t, "whop:pay_rm", cents=1999)
    city.sale(owner_db, t, payload={"amount_cents": 1999, "source": "whop",
                                     "reference": "whop:pay_rm"})
    owner_db.commit()
    with open_city(client, world, make_token(world.alice), reduced_motion="reduce") as (page, _):
        fs = page.wait_for_selector("#first-sale", timeout=30_000)  # opened within a day
        assert "$19.99" in fs.inner_text()
        assert not page.locator("#first-sale .fs-confetti").is_visible()

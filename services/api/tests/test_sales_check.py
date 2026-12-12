"""ADR-155: with no Whop webhook secret, Jackson asks Whop for new sales every 15 minutes,
counts each real sale once, lights up Home and the City for a fresh one, and says so in
plain words on Home and the first-sale page."""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import func, select, update
from test_whop import KEY, courses_biz, money, whop  # noqa: F401

from jackson_api import whop_sync as WS
from jackson_api.db import bind_tenant
from jackson_api.models import Event, RevenueEntry, Task, User
from jackson_api.runs import create_run
from jackson_api.worker import Worker


@pytest.fixture()
def poll(whop, monkeypatch):  # noqa: F811
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)  # the live app today
    return whop


def _start(owner_db, world):
    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    create_run(owner_db, world.tenant_a, uid, {
        "type": "REPORT", "objective": "Whop sync", "idempotency_key": uuid.uuid4().hex},
        first_task={"kind": "whop_sync", "title": "Sync", "tool_scope": [],
                    "input": {"daily": True}})
    owner_db.commit()
    return uid


def _queued(owner_db, t):
    owner_db.expire_all()
    return owner_db.scalars(select(Task).where(Task.tenant_id == t, Task.kind == "whop_sync",
                                               Task.status == "queued")).all()


def _due(owner_db):
    owner_db.execute(update(Task).where(Task.kind == "whop_sync", Task.status == "queued")
                     .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1)))
    owner_db.commit()


def _sales(owner_db, t):
    return owner_db.scalars(select(RevenueEntry.reference).where(
        RevenueEntry.tenant_id == t, RevenueEntry.source == "whop",
        RevenueEntry.kind == "actual").order_by(RevenueEntry.reference)).all()


def _lit(owner_db, t):
    return owner_db.scalar(select(func.count()).select_from(Event).where(
        Event.tenant_id == t, Event.type == "revenue.recorded"))


def test_mode_and_when_the_next_check_runs():
    now = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
    assert WS.mode({}) == "off"
    assert WS.mode({"WHOP_API_KEY": "k"}) == "poll"
    assert WS.mode({"WHOP_API_KEY": "k", "WHOP_WEBHOOK_SECRET": "s"}) == "webhook"
    assert WS.next_run({"WHOP_API_KEY": "k"}, now) == now + timedelta(minutes=15)
    assert WS.next_run({"WHOP_API_KEY": "k", "WHOP_WEBHOOK_SECRET": "s"}, now) == datetime(
        2026, 12, 5, 11, 0, tzinfo=UTC)


def test_without_the_secret_sales_are_checked_every_15_min_and_counted_once(
        world, owner_db, maker, drain, poll):
    t = world.tenant_a
    courses_biz(owner_db, world, name="Steady Trades University")
    _start(owner_db, world)
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()  # the first run is a full sync: members and every payment
    assert _sales(owner_db, t) == ["whop:pay_1"]
    assert _lit(owner_db, t) == 0  # an old sale from the backfill: counted, no fireworks
    (nxt,) = _queued(owner_db, world.tenant_a)
    wait = nxt.next_attempt_at - datetime.now(UTC)
    assert timedelta(minutes=14) < wait <= timedelta(minutes=15)
    assert nxt.input["quick"] is True and nxt.input["full_at"]
    assert "every 15 min" in nxt.title

    # a buyer pays: the next quick check finds it, once, and lights up Home and the City
    poll.payments.insert(0, {
        "id": "pay_new", "status": "paid", "substatus": "succeeded", "currency": "usd",
        "total": money("49.00"), "refunded_amount": money("0.00"),
        "created_at": datetime.now(UTC).isoformat(), "product_id": "prod_COURSE",
        "variant_id": "plan_49", "metadata": {}})
    poll.calls.clear()
    _due(owner_db)
    w.run_once()
    paths = [c.url.path for c in poll.calls]
    assert "/api/v1/memberships" not in paths  # quick: payments only
    assert all(not c.url.params.get("after") for c in poll.calls)  # newest page only
    assert _sales(owner_db, t) == ["whop:pay_1", "whop:pay_new"]
    assert _lit(owner_db, t) == 1
    ev = owner_db.scalars(select(Event).where(Event.tenant_id == t,
                                              Event.type == "revenue.recorded")).one()
    assert ev.payload["amount_cents"] == 4900 and ev.payload["found_by"] == "sync"
    loop = set(owner_db.scalars(select(Task.kind).where(Task.kind.in_(
        ("receipt_check", "sale_thanks", "sale_onboard")))).all())
    assert loop == {"receipt_check", "sale_thanks", "sale_onboard"}  # CFO + CRO start too

    _due(owner_db)
    w.run_once()  # and again: nothing new, nothing doubled
    assert _sales(owner_db, t) == ["whop:pay_1", "whop:pay_new"] and _lit(owner_db, t) == 1
    assert len(_queued(owner_db, t)) == 1  # always exactly one check waiting


def test_a_sale_seen_by_the_webhook_first_is_not_counted_again(
        client, world, owner_db, maker, drain, whop):  # noqa: F811
    from test_whop import signed

    biz = courses_biz(owner_db, world, name="Steady Trades University")
    p = {**whop.payments[0], "metadata": {"jackson_business_id": str(biz)}}
    raw, hd = signed({"id": "msg_1", "type": "payment.succeeded", "api_version": "v1",
                      "timestamp": "2026-12-05T00:00:00Z", "data": p})
    assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw,
                       headers=hd).json()["recorded"] == "sale"
    _start(owner_db, world)
    Worker(maker, retry_base_seconds=0).run_once()
    assert _sales(owner_db, world.tenant_a) == ["whop:pay_1"]


def test_with_the_secret_the_sync_goes_back_to_daily(world, owner_db, maker, drain,
                                                     whop):  # noqa: F811
    courses_biz(owner_db, world, name="Steady Trades University")
    _start(owner_db, world)
    Worker(maker, retry_base_seconds=0).run_once()
    (nxt,) = _queued(owner_db, world.tenant_a)
    assert nxt.next_attempt_at - datetime.now(UTC) > timedelta(minutes=60)
    assert nxt.input["quick"] is False and nxt.title == "Daily Whop sync"


def test_on_deploy_a_sync_waiting_for_tomorrow_moves_up_to_now(world, owner_db, poll):
    uid = _start(owner_db, world)
    owner_db.execute(update(Task).where(Task.kind == "whop_sync").values(
        next_attempt_at=datetime.now(UTC) + timedelta(hours=20)))
    owner_db.commit()
    env = {"WHOP_API_KEY": KEY}
    assert WS.ensure(owner_db, world.tenant_a, uid, env) == []  # one is queued: no second
    (q,) = _queued(owner_db, world.tenant_a)
    assert q.next_attempt_at <= datetime.now(UTC)


def test_home_first_sale_page_and_health_say_how_sales_arrive(client, world, make_token,
                                                              owner_db, maker, drain, poll):
    h = auth(make_token, world.alice)
    t = world.tenant_a
    want = "Sales are checked every 15 min until the webhook is set."
    home = client.get(f"/tenants/{t}/app/home", headers=h).json()["sales_check"]
    assert home["mode"] == "poll" and home["words"] == want and home["last_at"] is None
    courses_biz(owner_db, world, name="Steady Trades University")
    _start(owner_db, world)
    Worker(maker, retry_base_seconds=0).run_once()
    nxt = client.get(f"/tenants/{t}/app/next", headers=h).json()["sales_check"]
    assert nxt["words"] == want and nxt["last_ok"] is True and nxt["last_at"]
    assert nxt["next_at"]
    assert client.get("/health").json()["sales_check"] == \
        "every 15 min (Whop webhook secret not set)"


def test_with_no_whop_key_it_says_whop_isnt_connected(client, world, make_token, monkeypatch):
    monkeypatch.delenv("WHOP_API_KEY", raising=False)
    s = client.get(f"/tenants/{world.tenant_a}/app/home",
                   headers=auth(make_token, world.alice)).json()["sales_check"]
    assert s["mode"] == "off" and "WHOP_API_KEY" in s["words"]
    assert client.get("/health").json()["sales_check"].startswith("off")


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_the_console_shows_the_15_min_line(client, world, make_token, owner_db, maker,
                                           drain, poll, monkeypatch, where):
    from test_console_ui import console

    from jackson_api import reality as R

    for v in ("UPLOADPOST_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    courses_biz(owner_db, world, name="Steady Trades University")
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    _start(owner_db, world)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    real = R._live
    monkeypatch.setattr(R, "_live", lambda cids: {**real(cids), "models": True})
    vp = {"width": 390, "height": 844} if where == "phone" else {"width": 1440, "height": 900}
    shots = os.environ.get("CONSOLE_SHOTS")
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#next44 .nx-sc.sc-poll")
        line = page.inner_text("#next44 .nx-sc")
        assert "every 15 min until the webhook is set" in line and "Last checked" in line
        if shots:
            page.screenshot(path=f"{shots}/{where}-home-sales-check.png")
        page.evaluate("location.hash = 'more/ready44'")
        page.wait_for_selector("#fs-sc:not([hidden]) .nx-sc")
        assert "every 15 min" in page.inner_text("#fs-sc")
        if shots:
            page.locator("#ready44").screenshot(path=f"{shots}/{where}-first-sale-check.png")
        assert errors == [], errors


def test_a_slow_whop_answer_does_not_end_the_15_min_checks(
        client, make_token, world, owner_db, maker, drain, poll):
    """Live Dec 2026: one ReadTimeout failed the task and nothing re-queued it, so sales
    went unchecked for four days. Now the failed try is shown and the next one waits."""
    t = world.tenant_a
    courses_biz(owner_db, world, name="Steady Trades University")
    _start(owner_db, world)
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()  # a good full sync first
    poll.down = True
    _due(owner_db)
    w.run_once()
    (nxt,) = _queued(owner_db, t)  # the chain goes on
    wait = nxt.next_attempt_at - datetime.now(UTC)
    assert timedelta(minutes=14) < wait <= timedelta(minutes=15)
    assert nxt.input["quick"] is True and nxt.input["full_at"]
    st = client.get(f"/tenants/{t}/app/next",
                    headers=auth(make_token, world.alice)).json()["sales_check"]
    assert st["last_ok"] is False and "ReadTimeout" in st["last_error"]

    poll.down = False  # Whop answers again
    poll.payments.insert(0, {
        "id": "pay_late", "status": "paid", "substatus": "succeeded", "currency": "usd",
        "total": money("49.00"), "refunded_amount": money("0.00"),
        "created_at": datetime.now(UTC).isoformat(), "product_id": "prod_COURSE",
        "variant_id": "plan_49", "metadata": {}})
    _due(owner_db)
    w.run_once()
    assert "whop:pay_late" in _sales(owner_db, t)
    assert len(_queued(owner_db, t)) == 1

"""ADR-158: on day 8 of a Track B test with no real sale, Jackson drafts ONE pivot
proposal (a new price, a new hook or a new idea, or keep going) from real data, for
Steady to pick on Home. A pivot never restarts the 14-day clock or the $20 cap; only a
new idea starts a fresh test. Drafts only: nothing posted, sent or charged."""

import os
import uuid

import pytest
from conftest import auth
from sqlalchemy import select
from test_reality import idea, live_hands  # noqa: F401
from test_weekly_review import _test_biz

from jackson_api import copywriting as W
from jackson_api import pivot as P
from jackson_api import reality as R
from jackson_api.db import bind_tenant
from jackson_api.models import (
    AuditEvent,
    Business,
    ContentItem,
    Event,
    Opportunity,
    RevenueEntry,
    RunEvent,
    Task,
    User,
)
from jackson_api.runs import create_run
from jackson_api.worker import Worker

LINK = "https://shop.example/products/kit"


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def _ab_post(owner_db, world, bid, n, status="in_review"):
    post = {"cta": "Get it here:",
            "a": {"angle": "quick tip", "hook": f"Hook A {n}",
                  "body": f"Plumbing starter kit, $29. Tip {n}."},
            "b": {"angle": "the problem", "hook": f"Hook B {n}",
                  "body": f"Leaks cost a weekend. The kit is $29. Fix {n}."}}
    (p,) = W.posts([post], LINK)
    bind_tenant(owner_db, world.tenant_a)
    c = ContentItem(tenant_id=world.tenant_a, business_id=bid, channel="facebook", kind="post",
                    title=f"Kit {n}", body=p["a"]["text"], hashtags=[], assets=[],
                    status=status, review={"passed": True},
                    ab=W.ab_record(p, LINK, R.PLACEHOLDER, ["kit"], 29))
    owner_db.add(c)
    owner_db.commit()
    return c.id


def _run_id(owner_db, world):
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    run, _ = create_run(owner_db, world.tenant_a, uid, {
        "type": "REPORT", "objective": "Track B sales check",
        "idempotency_key": uuid.uuid4().hex},
        first_task={"kind": "reality_sales", "title": "Check", "tool_scope": [], "input": {}})
    owner_db.commit()
    return run.id


def _setup(owner_db, world, days_old=8):
    bid, oid = _test_biz(owner_db, world, "Plumbing starter kit", days_old)
    idea(owner_db, world, "Electrician exam flashcards", "courses", 15, prob=0.6)
    for n in (1, 2):
        _ab_post(owner_db, world, bid, n)
    return bid, oid


def test_no_proposal_before_day_8_or_after_a_real_sale(world, owner_db, live_hands):  # noqa: F811
    bid, _ = _setup(owner_db, world, days_old=6)
    run = _run_id(owner_db, world)
    assert P.ensure(owner_db, world.tenant_a, run) is None  # day 7: too early
    bid2, _ = _test_biz(owner_db, world, "Sold idea", 9)
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=bid2, kind="actual",
                              amount_cents=2900, currency="USD", period="2026-12",
                              source="shopify", reference="shopify:9:p"))
    owner_db.commit()
    assert P.ensure(owner_db, world.tenant_a, run) is None  # newest test sold: no pivot


def test_day_8_with_no_sale_drafts_one_proposal_from_real_data(client, world, h, owner_db,
                                                               live_hands):  # noqa: F811
    bid, oid = _setup(owner_db, world)
    run = _run_id(owner_db, world)
    p = P.ensure(owner_db, world.tenant_a, run)
    owner_db.commit()
    assert p is not None and p["day"] == 9 and p["days"] == 14
    assert P.ensure(owner_db, world.tenant_a, run) is None  # once per test
    opts = {o["key"]: o for o in p["options"]}
    assert list(opts) == ["price", "hook", "idea", "keep"]
    assert opts["price"]["old"] == 29 and opts["price"]["new"] == 16.99
    assert opts["hook"]["count"] == 2 and "the problem" in opts["hook"]["title"]
    assert opts["idea"]["title"] == "New idea: Electrician exam flashcards"
    assert "doesn't restart the clock" in p["rule"] and "day 15" in p["rule"]
    assert owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                               Event.type == "pivot.proposed"))
    card = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()["pivot"]
    assert card["name"] == "Plumbing starter kit" and card["decided"] is None
    assert [o["key"] for o in card["options"]] == ["price", "hook", "idea", "keep"]


def test_new_price_rewrites_the_unposted_drafts_and_needs_post_again(
        client, world, h, owner_db, live_hands):  # noqa: F811
    bid, oid = _setup(owner_db, world)
    P.ensure(owner_db, world.tenant_a, _run_id(owner_db, world))
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/app/pivot/decide", headers=h,
                    json={"business_id": str(bid), "choice": "price"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["drafts_changed"] == 2 and out["posted"] is False
    assert out["job"]["label"] == "Queued"  # ADR-217
    assert "$16.99" in out["for_you"]
    owner_db.expire_all()
    for c in owner_db.scalars(select(ContentItem).where(ContentItem.business_id == bid)):
        assert "$16.99" in c.body and "$29" not in c.body
        assert "$16.99" in c.ab["b"]["body"]
        assert c.status == "in_review" and c.approved_by is None
    o = owner_db.get(Opportunity, uuid.UUID(oid))
    assert o.economics["price_usd"] == 16.99 and o.economics["price_was_usd"] == 29
    b = owner_db.get(Business, bid)
    assert b.status == "active"  # same test, same clock
    again = client.post(f"/tenants/{world.tenant_a}/app/pivot/decide", headers=h,
                        json={"business_id": str(bid), "choice": "hook"})
    assert again.status_code == 409  # one pick per proposal
    card = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()["pivot"]
    assert card["decided"]["choice"] == "price"
    assert owner_db.scalar(select(AuditEvent).where(AuditEvent.action == "pivot.decided"))


def test_new_hook_switches_the_drafts_to_version_b(client, world, h, owner_db,
                                                   live_hands):  # noqa: F811
    bid, _ = _setup(owner_db, world)
    P.ensure(owner_db, world.tenant_a, _run_id(owner_db, world))
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/app/pivot/decide", headers=h,
                    json={"business_id": str(bid), "choice": "hook"})
    assert r.status_code == 200 and r.json()["drafts_changed"] == 2
    owner_db.expire_all()
    for c in owner_db.scalars(select(ContentItem).where(ContentItem.business_id == bid)):
        assert c.body.startswith("Hook B") and c.ab["chosen"] == "B"
        assert c.status == "in_review"


def test_new_idea_stops_this_test_and_starts_the_next(client, world, h, owner_db,
                                                      live_hands):  # noqa: F811
    bid, _ = _setup(owner_db, world)
    P.ensure(owner_db, world.tenant_a, _run_id(owner_db, world))
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/app/pivot/decide", headers=h,
                    json={"business_id": str(bid), "choice": "idea"})
    assert r.status_code == 200, r.text
    assert any("Electrician exam flashcards" in x for x in r.json()["started"])
    owner_db.expire_all()
    assert owner_db.get(Business, bid).status == "stopped"
    held = owner_db.scalars(select(ContentItem).where(ContentItem.business_id == bid)).all()
    assert all(c.status == "draft" and c.review["held"] == "stop rule" for c in held)
    new = R.track_b_business(owner_db, world.tenant_a)
    assert new.name == "Electrician exam flashcards" and new.status == "active"
    assert client.get(f"/tenants/{world.tenant_a}/app/home",
                      headers=h).json()["pivot"] is None  # the new test has a fresh clock


def test_keep_changes_nothing_and_the_stop_rule_still_fires_on_day_15(
        client, world, h, owner_db, maker, live_hands):  # noqa: F811
    from jackson_api import weekly_review as WR

    bid, _ = _setup(owner_db, world)
    P.ensure(owner_db, world.tenant_a, _run_id(owner_db, world))
    owner_db.commit()
    r = client.post(f"/tenants/{world.tenant_a}/app/pivot/decide", headers=h,
                    json={"business_id": str(bid), "choice": "keep"})
    out = r.json()
    assert r.status_code == 200 and out.pop("job")["label"] == "Queued"  # ADR-217
    assert out == {"choice": "keep", "posted": False, "sent": False}
    from datetime import UTC, datetime, timedelta

    WR.enforce(owner_db, world.tenant_a, now=datetime.now(UTC) + timedelta(days=7))
    owner_db.commit()
    owner_db.expire_all()
    assert owner_db.get(Business, bid).status == "stopped"


def test_the_hourly_check_drafts_it_and_only_the_owner_picks(
        client, world, make_token, owner_db, maker, drain, live_hands):  # noqa: F811
    bid, _ = _setup(owner_db, world)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    R.ensure_sales(owner_db, world.tenant_a, uid)
    owner_db.commit()
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    assert owner_db.scalar(select(RunEvent).where(RunEvent.tenant_id == world.tenant_a,
                                                  RunEvent.type == "pivot.proposed"))
    assert owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                              Task.kind == "reality_sales",
                                              Task.status == "queued"))  # hourly goes on
    r = client.post(f"/tenants/{world.tenant_a}/app/pivot/decide",
                    headers=auth(make_token, world.bob),
                    json={"business_id": str(bid), "choice": "keep"})
    assert r.status_code in (403, 404)  # not a member of A's workspace, or not the owner


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_home_shows_the_pivot_and_a_pick_applies(client, world, make_token, owner_db,
                                                  live_hands, where):  # noqa: F811
    from test_console_ui import console

    bid, _ = _setup(owner_db, world)
    P.ensure(owner_db, world.tenant_a, _run_id(owner_db, world))
    owner_db.commit()
    vp = {"width": 390, "height": 844} if where == "phone" else {"width": 1440, "height": 900}
    shots = os.environ.get("CONSOLE_SHOTS")
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#pivot58 .pv-opt")
        txt = page.inner_text("#pivot58")
        assert "Plumbing starter kit" in txt and "day 9 of 14" in txt
        assert "New price: $16.99 instead of $29" in txt and "doesn't restart the clock" in txt
        assert page.locator("#pivot58 .pv-opt").count() == 4
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if shots:
            page.locator("#pivot58").screenshot(path=f"{shots}/{where}-pivot.png")
        page.click("#pivot58 .pv-opt[data-key=hook] button")
        page.click("#ask44 .ok")
        page.wait_for_selector("#pivot58 .pv-done")
        assert "New hook" in page.inner_text("#pivot58 .pv-done")
        assert errors == [], errors

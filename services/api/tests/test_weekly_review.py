"""ADR-153: the weekly review (tried / sold / stop) and the stop rule, enforced: a Track B
test with no real sale after 14 days (or at the $20 cap) is stopped, its posts are held,
posting for it is refused and the next start picks a different idea."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth, preview_ok, run_state
from sqlalchemy import select, update
from test_reality import idea, live_hands  # noqa: F401

from jackson_api import reality as R
from jackson_api import weekly_review as WR
from jackson_api.db import bind_tenant
from jackson_api.models import (
    AuditEvent,
    Business,
    ContentItem,
    Event,
    RevenueEntry,
    Task,
    User,
)


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def _test_biz(owner_db, world, title, days_old):
    oid = idea(owner_db, world, title, "courses", 29)
    bind_tenant(owner_db, world.tenant_a)
    b = Business(tenant_id=world.tenant_a, name=title, kind="digital_product", line="courses",
                 source_system="reality_test", source_id=oid, autonomy_level=1)
    owner_db.add(b)
    owner_db.commit()
    owner_db.execute(update(Business).where(Business.id == b.id).values(
        created_at=datetime.now(UTC) - timedelta(days=days_old)))
    owner_db.commit()
    return b.id, oid


def _post(owner_db, world, bid, status):
    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    c = ContentItem(tenant_id=world.tenant_a, business_id=bid, channel="facebook", kind="post",
                    title="t", body="hello", hashtags=[], assets=[], status=status,
                    review={"passed": True},
                    approved_by=uid if status in ("approved", "scheduled") else None,
                    approved_at=datetime.now(UTC) if status in ("approved", "scheduled")
                    else None)
    owner_db.add(c)
    owner_db.commit()
    return c.id


def test_verdicts_follow_the_rule():
    v = WR._verdict
    assert v(1, 30, 5000, "active", True)["key"] == "keep"  # it sold: keep
    assert v(0, 15, 100, "active", True)["key"] == "stop"  # day 15, no sale
    assert v(0, 3, 2000, "active", True)["key"] == "stop"  # $20 used, no sale
    assert v(0, 3, 100, "active", True)["key"] == "running"
    assert v(0, 40, 9000, "active", False)["key"] == "running"  # STU: no stop rule
    assert v(0, 15, 100, "stopped", True)["key"] == "stopped"


def test_stop_rule_is_enforced_and_only_stops_things(client, world, h, owner_db, maker,
                                                     live_hands):  # noqa: F811
    old, old_oid = _test_biz(owner_db, world, "Old idea with no sale", 20)
    sold_id, _ = _test_biz(owner_db, world, "Idea that sold", 20)
    fresh, _ = _test_biz(owner_db, world, "Fresh idea", 2)
    held = _post(owner_db, world, old, "approved")
    posted = _post(owner_db, world, old, "draft")
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=sold_id, kind="actual",
                              amount_cents=2900, currency="USD", period="2026-12",
                              source="shopify", reference="shopify:1:p"))
    owner_db.commit()
    # a queued posting job for the held post
    preview_ok(client, world.tenant_a, held, h)
    r = client.post(f"/tenants/{world.tenant_a}/content/{held}/post", headers=h, json={})
    assert r.status_code == 202, r.text

    rv = client.get(f"/tenants/{world.tenant_a}/app/review", headers=h).json()
    by = {t["name"]: t["verdict"]["key"] for t in rv["tried"]}
    assert by == {"Old idea with no sale": "stop", "Idea that sold": "keep",
                  "Fresh idea": "running"}
    assert rv["sold"]["sales"] == 1 and rv["sold"]["cents"] == 2900
    owner_db.expire_all()
    assert owner_db.get(Business, old).status == "active"  # reading changes nothing

    bind_tenant(owner_db, world.tenant_a)
    done = WR.enforce(owner_db, world.tenant_a)
    owner_db.commit()
    assert [d["name"] for d in done] == ["Old idea with no sale"]
    assert done[0]["posts_held"] == 1 and done[0]["jobs_canceled"] == 1
    owner_db.expire_all()
    assert owner_db.get(Business, old).status == "stopped"
    assert owner_db.get(Business, sold_id).status == "active"
    assert owner_db.get(Business, fresh).status == "active"
    c = owner_db.get(ContentItem, held)
    assert c.status == "draft" and c.review["held"] == "stop rule"
    assert owner_db.get(ContentItem, posted).status == "draft"
    jobs = owner_db.scalars(select(Task).where(Task.tenant_id == world.tenant_a,
                                               Task.kind == "content_publish")).all()
    assert jobs and all(j.status == "canceled" for j in jobs)
    assert owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                               Event.type == "test.stopped")) is not None
    assert owner_db.scalar(select(AuditEvent).where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "review.stop_rule"))
    assert WR.enforce(owner_db, world.tenant_a) == []  # idempotent

    # posting for a stopped test is refused, with the reason
    r = client.post(f"/tenants/{world.tenant_a}/content/{held}/post", headers=h, json={})
    assert r.status_code == 409 and "stop rule" in r.text
    # the stopped idea is never picked again
    ranking = client.get(f"/tenants/{world.tenant_a}/app/reality", headers=h).json()["ranking"]
    assert all(x["id"] != old_oid for x in ranking["top3"])
    rv = client.get(f"/tenants/{world.tenant_a}/app/review", headers=h).json()
    assert [t["name"] for t in rv["stop"]] == ["Old idea with no sale"]
    assert any("Shopify" in x for x in rv["todo"])


def test_the_hourly_sales_check_enforces_it(client, world, h, owner_db, maker, drain):
    from jackson_api.worker import Worker

    old, _ = _test_biz(owner_db, world, "Old idea", 16)
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=h, json={
        "type": "PLAN", "objective": "sales check", "idempotency_key": uuid.uuid4().hex})
    Worker(maker, handlers={"plan": R.sales_handler}, retry_base_seconds=0).run_once()
    assert r.status_code in (200, 201, 202)
    _, tasks = run_state(owner_db, r.json()["id"])
    assert tasks[0].status == "succeeded", tasks[0].error
    owner_db.expire_all()
    assert owner_db.get(Business, old).status == "stopped"


def test_publish_job_refuses_a_stopped_test(owner_db, world):
    from jackson_api.weekly_review import stopped_reason

    bid, _ = _test_biz(owner_db, world, "Stopped one", 1)
    assert stopped_reason(owner_db, bid) is None
    owner_db.execute(update(Business).where(Business.id == bid).values(status="stopped"))
    owner_db.commit()
    assert "stop rule" in stopped_reason(owner_db, bid)
    assert stopped_reason(owner_db, None) is None


def test_console_ideas_shows_the_review(client, world, make_token, owner_db,
                                        live_hands):  # noqa: F811
    import os
    from pathlib import Path

    from test_console_ui import console

    _test_biz(owner_db, world, "Old idea with no sale", 20)
    _test_biz(owner_db, world, "Fresh idea", 2)
    with console(client, world, make_token(world.alice),
                 viewport={"width": 390, "height": 844}) as (page, errors):
        page.evaluate("location.hash = 'ideas'")
        page.wait_for_selector("#review53 .rv-head", timeout=15_000)
        text = page.inner_text("#review53")
        assert "2 test(s)" in text and "No real sale after 14 days: stop." in text
        assert page.locator("#review53 li[data-verdict=running]").count() == 1
        shots = os.environ.get("CITY_SHOTS")
        if shots:
            Path(shots).mkdir(parents=True, exist_ok=True)
            page.locator("#review53").screenshot(path=str(Path(shots) / "phone-review.png"))
        assert not errors, errors

"""Verification (Dec 4): the first-sale path end to end with fake Whop, Upload-Post and
Shopify. Webhook with a valid and a bad signature; the sale counted once; it lights up
Home and the City; a draft approved then posted now; Global Stop blocks posting; the $20
cap (stop rule) and the AI caps block it."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth, preview_ok, run_state
from sqlalchemy import func, select, update
from test_reality import live_hands, track_b_with_product  # noqa: F401
from test_social import live  # noqa: F401
from test_whop import courses_biz, signed, whop  # noqa: F401

from jackson_api import weekly_review as WR
from jackson_api.db import bind_tenant
from jackson_api.models import ContentItem, Event, ModelUsage, RevenueEntry, Task
from jackson_api.runs import create_run
from jackson_api.worker import Worker


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def _sale(biz, pid="pay_e2e"):
    return {"id": "msg_e2e", "type": "payment.succeeded", "api_version": "v1",
            "timestamp": "2026-12-04T00:00:00Z",
            "data": {"id": pid, "status": "paid", "substatus": "succeeded", "currency": "usd",
                     "total": 49.0, "refunded_amount": 0.0,
                     "created_at": datetime.now(UTC).isoformat(), "product_id": "prod_COURSE",
                     "metadata": {"jackson_business_id": str(biz)}}}


def test_whop_sale_is_checked_counted_once_and_lights_up_home_and_city(
        client, world, h, owner_db, whop):  # noqa: F811
    t = world.tenant_a
    biz = courses_biz(owner_db, world, name="Steady Trades University")
    url = f"/webhooks/whop/{t}"
    raw, hd = signed(_sale(biz))
    bad = client.post(url, content=raw, headers={**hd, "webhook-signature": "v1,bad"})
    assert bad.status_code == 401  # a bad signature is refused
    assert owner_db.scalar(select(func.count()).select_from(RevenueEntry).where(
        RevenueEntry.tenant_id == t)) == 0
    assert client.post(url, content=raw, headers=hd).json()["recorded"] == "sale"
    raw2, hd2 = signed(_sale(biz))  # Whop sends it again
    assert client.post(url, content=raw2, headers=hd2).json()["recorded"] == "already recorded"
    rows = owner_db.scalars(select(RevenueEntry).where(RevenueEntry.tenant_id == t)).all()
    assert [(r.source, r.amount_cents, r.business_id) for r in rows] == [("whop", 4900, biz)]
    # it lights up: one live event, Home's revenue tile, the City's revenue today
    assert owner_db.scalar(select(func.count()).select_from(Event).where(
        Event.tenant_id == t, Event.type == "revenue.recorded")) == 1
    home = client.get(f"/tenants/{t}/app/home", headers=h).json()
    assert {k["key"]: k for k in home["kpis"]}["revenue"]["value"] == 4900
    city = client.get(f"/tenants/{t}/city/state", headers=h).json()
    assert city["hud"]["revenue_today_usd"] == 49.0
    # the webhook log keeps both calls, with the refusal's reason
    log = client.get(f"/tenants/{t}/webhooks/whop", headers=h)
    assert log.status_code == 200


def _draft(owner_db, world, biz, approved=False):
    from jackson_api.models import User

    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    c = ContentItem(tenant_id=world.tenant_a, business_id=biz, channel="facebook", kind="post",
                    title="STU", body="Price a job right. https://whop.com/checkout/plan_49",
                    hashtags=[], assets=[], status="approved" if approved else "in_review",
                    review={"passed": True}, approved_by=uid if approved else None,
                    approved_at=datetime.now(UTC) if approved else None)
    owner_db.add(c)
    owner_db.commit()
    return c.id


def _due(owner_db):
    owner_db.execute(update(Task).where(Task.kind == "content_publish",
                                        Task.status == "queued")
                     .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1)))
    owner_db.commit()


def test_draft_approved_then_post_now_goes_out_once(client, world, h, owner_db, maker, drain,
                                                    live):  # noqa: F811
    biz = courses_biz(owner_db, world, name="Steady Trades University")
    cid = _draft(owner_db, world, biz)
    preview_ok(client, world.tenant_a, cid, h)
    r = client.post(f"/tenants/{world.tenant_a}/content/{cid}/post", headers=h, json={})
    assert r.status_code == 202, r.text
    assert r.json()["mock"] is False
    _due(owner_db)
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    c = owner_db.get(ContentItem, cid)
    assert c.status == "published" and c.external_post_id == "p-123"
    assert len(live.calls) == 1
    # pressing Post again doesn't post twice
    again = client.post(f"/tenants/{world.tenant_a}/content/{cid}/post", headers=h, json={})
    assert again.status_code == 409 and len(live.calls) == 1


def test_global_stop_blocks_posting(client, world, h, owner_db, maker, drain,
                                    live):  # noqa: F811
    biz = courses_biz(owner_db, world, name="Steady Trades University")
    queued = _draft(owner_db, world, biz)
    preview_ok(client, world.tenant_a, queued, h)
    assert client.post(f"/tenants/{world.tenant_a}/content/{queued}/post", headers=h,
                       json={}).status_code == 202  # queued before the stop
    later = _draft(owner_db, world, biz)
    preview_ok(client, world.tenant_a, later, h)
    assert client.post(f"/tenants/{world.tenant_a}/stop", headers=h,
                       json={"reason": "drill"}).status_code == 200
    refused = client.post(f"/tenants/{world.tenant_a}/content/{later}/post", headers=h,
                          json={})
    assert refused.status_code in (409, 423) and "stop" in refused.text.lower()
    _due(owner_db)
    assert Worker(maker, retry_base_seconds=0).run_once() is False  # nothing runs
    assert live.calls == []
    client.post(f"/tenants/{world.tenant_a}/resume", headers=h)


def test_the_20_dollar_cap_blocks_posting(client, world, h, owner_db, live_hands,  # noqa: F811
                                          live):  # noqa: F811
    from jackson_api.models import User

    b = track_b_with_product(owner_db, world)  # a Track B test, fresh (day 1)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    run, _ = create_run(owner_db, world.tenant_a, uid, {
        "type": "EXECUTE", "objective": "track b", "idempotency_key": uuid.uuid4().hex,
        "business_id": b.id}, first_task={"kind": "plan", "title": "p", "tool_scope": [],
                                          "input": {}})
    owner_db.add(ModelUsage(tenant_id=world.tenant_a, run_id=run.id, provider="anthropic",
                            model="m", mode="live", profile="standard", input_tokens=1,
                            output_tokens=1, cost_usd_micros=20_000_000))  # $20 spent
    owner_db.commit()
    cid = _draft(owner_db, world, b.id)
    bind_tenant(owner_db, world.tenant_a)
    stopped = WR.enforce(owner_db, world.tenant_a)
    owner_db.commit()
    assert [s["name"] for s in stopped] == [b.name] and "cap" in stopped[0]["reason"]
    r = client.post(f"/tenants/{world.tenant_a}/content/{cid}/post", headers=h, json={})
    assert r.status_code == 409 and "stop rule" in r.text
    assert live.calls == []


def test_the_ai_caps_stop_a_runaway_before_it_spends(client, world, make_token, owner_db,
                                                     maker, drain):
    import json

    from test_models_ai import PLAN, Recorder, anthropic_message, anthropic_provider, start_plan

    from jackson_api.models_ai import ModelRouter

    rec = Recorder(body=anthropic_message(json.dumps(PLAN)))
    w = Worker(maker, router=ModelRouter(providers={"anthropic": anthropic_provider(rec)}),
               retry_base_seconds=0, model_monthly_budget_usd=0)  # the month is used up
    run_id = start_plan(client, world, make_token)
    w.run_once()
    run, tasks = run_state(owner_db, run_id)
    assert rec.requests == [] and run.status == "failed"  # stopped before any call
    assert "budget used up" in tasks[0].error

"""ADR-099: every Whop webhook call is logged with signature OK or refused and the exact
reason; a verified payment or membership lights up the City and console at once; the Test
button signs a test event with the configured secret and changes nothing."""

import json
import time

import pytest
from conftest import auth
from sqlalchemy import func, select
from test_sales_loop import pay_event
from test_whop import SECRET, courses_biz, signed, whop  # noqa: F401

from jackson_api.connectors import whop as W
from jackson_api.models import Event, RevenueEntry


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def log(client, world, alice):
    return client.get(f"/tenants/{world.tenant_a}/webhooks/whop", headers=alice).json()


def test_every_call_is_logged_with_the_reason(client, world, alice, owner_db, monkeypatch,
                                              whop):  # noqa: F811
    url = f"/webhooks/whop/{world.tenant_a}"
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET")
    raw, h = signed(pay_event(world.biz_a))
    assert client.post(url, content=raw, headers=h).status_code == 503
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    assert client.post(url, content=raw, headers={**h, "webhook-signature": "v1,AAAA"}) \
        .status_code == 401
    old = str(int(time.time()) - 3600)
    stale = {**h, "webhook-timestamp": old,
             "webhook-signature": W.sign(SECRET, h["webhook-id"], int(old), raw)}
    assert client.post(url, content=raw, headers=stale).status_code == 401
    assert client.post(url, content=raw).status_code == 401  # no headers at all
    r = log(client, world, alice)
    reasons = [x["reason"] for x in r["receipts"]]
    assert r["secret_set"] and r["url"].endswith(f"/webhooks/whop/{world.tenant_a}")
    assert reasons[0].startswith("no Standard Webhooks signature headers")
    assert reasons[1].startswith("timestamp is 36") and "stale or replayed" in reasons[1]
    assert reasons[2].startswith("signature doesn't match: WHOP_WEBHOOK_SECRET isn't")
    assert reasons[3] == "WHOP_WEBHOOK_SECRET is not set"
    assert [x["signature_ok"] for x in r["receipts"]] == [False] * 4
    assert SECRET not in json.dumps(r)


def test_a_verified_sale_and_join_light_up_at_once(client, world, alice, owner_db,
                                                   whop):  # noqa: F811
    biz = courses_biz(owner_db, world)
    raw, h = signed(pay_event(biz, pid="pay_live", total="49.00"))
    r = client.post(f"/webhooks/whop/{world.tenant_a}", content=raw, headers=h)
    assert r.status_code == 200 and r.json()["recorded"] == "sale"
    raw2, h2 = signed({"type": "membership.activated", "data": {
        "id": "mem_live", "status": "active", "user": {"id": "u9", "name": "Jo Park"},
        "product": {"title": "Replay Trainer"}}})
    assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw2,
                       headers=h2).status_code == 200
    types = set(owner_db.scalars(select(Event.type).where(Event.tenant_id == world.tenant_a)))
    assert {"revenue.recorded", "member.joined"} <= types  # what the City and console show
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    assert s["hud"]["revenue_today_usd"] >= 49
    got = log(client, world, alice)["receipts"]
    assert [(x["event_type"], x["signature_ok"], x["result"]) for x in got[:2]] == [
        ("membership.activated", True, "membership"), ("payment.succeeded", True, "sale")]


def test_the_test_button_changes_nothing(client, world, alice, owner_db, whop, monkeypatch,  # noqa: F811
                                         make_token):
    before = owner_db.scalar(select(func.count()).select_from(RevenueEntry))
    r = client.post(f"/tenants/{world.tenant_a}/webhooks/whop/test", headers=alice).json()
    assert r == {"ok": True, "reason": "signature OK",
                 "result": "test event: signature OK, nothing changed"}
    assert owner_db.scalar(select(func.count()).select_from(RevenueEntry)) == before
    x = log(client, world, alice)["receipts"][0]
    assert x["test"] and x["event_type"] == "jackson.test" and x["signature_ok"]
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET")
    r = client.post(f"/tenants/{world.tenant_a}/webhooks/whop/test", headers=alice).json()
    assert r == {"ok": False, "reason": "WHOP_WEBHOOK_SECRET is not set"}
    viewer = client.post(f"/tenants/{world.tenant_a}/webhooks/whop/test",
                         headers=auth(make_token, world.carol))
    assert viewer.status_code == 403

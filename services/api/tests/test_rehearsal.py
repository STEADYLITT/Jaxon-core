"""ADR-152: first-sale rehearsal. A TEST sale goes down the real path (signature check,
webhook handler, live event for Home and the City) and is never counted: no payment, no
revenue, no first-sale tick, not "went out" in the overnight report."""

import os
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import func, select

from jackson_api import overnight as O
from jackson_api.models import AuditEvent, Event, RevenueEntry, WebhookReceipt

SHOTS = os.environ.get("CITY_SHOTS")


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def _count(db, model, tid):
    return db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tid))


def test_rehearsal_with_the_secret_checks_the_signature_and_counts_nothing(
        client, world, h, owner_db, monkeypatch):
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", "whsec_" + "r" * 32)
    t = world.tenant_a
    steps_before = client.get(f"/tenants/{t}/app/next", headers=h)
    r = client.post(f"/tenants/{t}/rehearsal/sale", headers=h, json={})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["test"] and body["amount_cents"] == 100
    steps = {s["key"]: s for s in body["steps"]}
    assert list(steps) == ["signature", "handler", "live", "not_counted"]
    assert all(s["ok"] for s in steps.values())
    assert "whsec_" not in r.text  # never the value

    owner_db.expire_all()
    ev = owner_db.get(Event, steps["live"]["event_id"])
    assert ev.type == "sale.rehearsal" and ev.payload["test"] is True
    assert "TEST" in ev.payload["label"]
    assert _count(owner_db, RevenueEntry, t) == 0
    assert owner_db.scalar(select(func.count()).select_from(Event).where(
        Event.tenant_id == t, Event.type == "revenue.recorded")) == 0
    rec = owner_db.scalars(select(WebhookReceipt).where(WebhookReceipt.tenant_id == t)).all()
    assert len(rec) == 1 and rec[0].test and rec[0].signature_ok
    assert owner_db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.tenant_id == t, AuditEvent.action == "rehearsal.sale")) == 1
    # the first-sale steps are exactly as they were
    if steps_before.status_code == 200:
        after = client.get(f"/tenants/{t}/app/next", headers=h)
        assert after.json()["steps"] == steps_before.json()["steps"]
    # the overnight report doesn't count it as a sale or anything that went out
    n = O.report(owner_db, t)
    assert n["went_out"] == {"posts": 0, "posts_mock": 0, "emails": 0, "emails_mock": 0}


def test_without_the_secret_it_says_so_and_still_shows_it_live(client, world, h, owner_db,
                                                               monkeypatch):
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    r = client.post(f"/tenants/{world.tenant_a}/rehearsal/sale", headers=h, json={})
    assert r.status_code == 200, r.text
    sig = r.json()["steps"][0]
    assert sig["key"] == "signature" and sig["skipped"] and not sig["ok"]
    assert "WHOP_WEBHOOK_SECRET" in sig["words"]
    owner_db.expire_all()
    assert _count(owner_db, RevenueEntry, world.tenant_a) == 0
    assert owner_db.scalar(select(func.count()).select_from(Event).where(
        Event.tenant_id == world.tenant_a, Event.type == "sale.rehearsal")) == 1


def test_only_the_owner_rehearses_and_tenants_stay_apart(client, world, make_token):
    t = world.tenant_a
    assert client.post(f"/tenants/{t}/rehearsal/sale", json={},
                       headers=auth(make_token, world.carol)).status_code == 403
    assert client.post(f"/tenants/{t}/rehearsal/sale", json={},
                       headers=auth(make_token, world.bob)).status_code in (403, 404)


def test_the_real_webhook_ignores_a_rehearsal_body(client, world, owner_db, monkeypatch):
    """Someone posting a jackson.rehearsal body to the public webhook gets the same TEST
    treatment, never a payment."""
    from test_whop import SECRET, signed

    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    body, headers = signed({"type": "jackson.rehearsal", "data": {"id": "x", "total": 999}},
                           secret=SECRET)
    r = client.post(f"/webhooks/whop/{world.tenant_a}", content=body, headers=headers)
    assert r.status_code in (200, 401, 404), r.text
    owner_db.expire_all()
    assert _count(owner_db, RevenueEntry, world.tenant_a) == 0


def test_console_button_runs_it_and_shows_each_step(client, world, make_token, monkeypatch):
    from test_console_ui import console

    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    with console(client, world, make_token(world.alice),
                 viewport={"width": 390, "height": 844}) as (page, errors):
        page.evaluate("location.hash = 'more'")
        btn = page.wait_for_selector("#rehearse-go", state="attached", timeout=15_000)
        btn.scroll_into_view_if_needed()
        assert "TEST" in page.inner_text("#rehearse")
        btn.click()
        page.wait_for_selector("#rehearse-steps li[data-step=not_counted]", timeout=15_000)
        text = page.inner_text("#rehearse-steps")
        assert "Signature check skipped" in text and "Not counted" in text
        # ADR-210: the City link is there, but hidden until "Show City views" is ticked
        link = page.locator("#rehearse-steps li.city-only")
        assert link.count() == 1 and "Open the City" in link.text_content()
        assert "Open the City" not in text
        if SHOTS:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            page.locator("#rehearse").screenshot(path=str(Path(SHOTS) / "phone-rehearsal.png"))
        assert not errors, errors

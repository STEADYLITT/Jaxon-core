"""ADR-203: the seller form goes live only when the owner says so; each submission is a
lead with its consent record and instant follow-up drafts (the first text still gated and
waiting for a yes); marketing money needs a yes in Approvals first, a killed test gets no
more, and what Steady records can't exceed what was approved."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import auth, run_state
from sqlalchemy import select
from test_console_ui import console

from jackson_api import re_calls, re_funnel, re_gate, re_hub, re_skip
from jackson_api.models import Approval, ContentItem
from jackson_api.worker import Worker

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "203-re-funnel"
NOON_NY = datetime(2026, 12, 7, 17, 0, tzinfo=UTC)
LIVE = {"form_on": True, "company": "Steady Ventures", "phone": "717-555-0199",
        "your_name": "Steady"}
FORM = {"name": "Pat Owner", "phone": "717-555-0142", "email": "pat@example.test",
        "address": "12 Oak Ave, York, PA 17401", "condition": "Needs some work",
        "timeline": "1 to 3 months", "sms_consent": "on"}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


@pytest.fixture()
def noon(monkeypatch):
    monkeypatch.setattr(re_gate, "_now", lambda: NOON_NY)
    monkeypatch.setattr(re_calls, "_now", lambda: NOON_NY)


def live(client, world, h, **extra):
    r = client.put(u(world, "/funnel/settings"), headers=h, json={**LIVE, **extra})
    assert r.status_code == 200, r.text
    return r.json()["page"]


def test_the_form_is_off_until_the_owner_turns_it_on(client, world, make_token):
    h = auth(make_token, world.alice)
    o = client.get(u(world, "/funnel"), headers=h).json()
    assert o["page"] is None and "key" not in o["settings"]
    assert client.put(u(world, "/funnel/settings"), headers=h,
                      json={"form_on": True}).status_code == 422  # company and phone first
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/funnel/settings"), headers=carol,
                      json=LIVE).status_code == 403
    page = live(client, world, h)
    assert page.startswith(f"/f/{world.tenant_a}/") and len(page.rsplit("/", 1)[1]) >= 20
    r = client.get(page)
    assert r.status_code == 200 and "Steady Ventures" in r.text and "717-555-0199" in r.text
    assert f'action="{page}"' in r.text and 'name="website"' in r.text
    assert "sends nothing yet" not in r.text
    assert client.get(f"/f/{world.tenant_a}/wrong-key").status_code == 404
    client.put(u(world, "/funnel/settings"), headers=h, json={"form_on": False})
    assert client.get(page).status_code == 404  # off again: nothing public
    assert client.post(page, data=FORM).status_code == 404


def test_a_submission_is_a_lead_with_its_consent_record(client, world, make_token, owner_db,
                                                        noon):
    h = auth(make_token, world.alice)
    page = live(client, world, h)
    r = client.post(page, data=FORM)
    assert r.status_code == 200 and "Thanks, we got it" in r.text
    hub = re_hub.hub(owner_db, world.tenant_a)
    lead = next(ld for ld in hub["leads"] if ld["address"].startswith("12 Oak Ave"))
    assert lead["sources"] == ["seller_form"]
    t = next(x for x in re_skip.board(owner_db, world.tenant_a)["queue"]
             if x["lead_id"] == lead["id"])
    c = t["contacts"][0]
    assert c["consent"] == "written" and c["consent_how"] == re_funnel.CONSENT_HOW
    assert c["consent_at"] == datetime.now(UTC).date().isoformat()
    assert c["source"].startswith("Seller form on our site")
    drafts = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like("Seller form follow-up%"))).all()
    assert sorted(d.kind for d in drafts) == ["seller_email", "seller_text"]
    text = next(d for d in drafts if d.kind == "seller_text")
    assert "Hi Pat" in text.body and "12 Oak Ave" in text.body and "Steady Ventures" in text.body
    assert all(d.status == "in_review" for d in drafts)
    o = client.get(u(world, "/funnel"), headers=h).json()
    assert o["leads_today"] == 1 and o["leads"][0]["text_consent"] is True
    # no consent box: no text draft, and the contact has no text consent
    r = client.post(page, data={**FORM, "sms_consent": "", "phone": "717-555-0143",
                                "address": "14 Oak Ave, York, PA 17401", "email": ""})
    assert r.status_code == 200
    assert owner_db.scalar(select(ContentItem).where(
        ContentItem.title.like("Seller form follow-up text: Pat Owner, 14 Oak%"))) is None
    # missing fields, and the honeypot
    r = client.post(page, data={"name": "x"})
    assert r.status_code == 422 and "property address" in r.text
    n = len(re_hub.hub(owner_db, world.tenant_a)["leads"])
    assert client.post(page, data={**FORM, "website": "http://spam"}).status_code == 200
    assert len(re_hub.hub(owner_db, world.tenant_a)["leads"]) == n


def test_instant_text_is_gated_and_waits_for_the_yes(client, world, make_token, maker,
                                                    owner_db, drain, noon):
    h = auth(make_token, world.alice)
    client.put(u(world, "/calls/settings"), headers=h, json={"texts_on": True,
                                                            "texts_per_day": 5})
    client.put(u(world, "/gate/settings"), headers=h,
               json={"a2p_registered": True, "a2p_campaign": "C1234567"})
    page = live(client, world, h, auto_text=True)
    client.post(page, data=FORM)
    t = next(x for x in re_skip.board(owner_db, world.tenant_a)["queue"])
    # the gate still needs a Do-Not-Call check on the number before any text
    assert re_calls.dialed(owner_db, world.tenant_a) == []
    re_skip.update(owner_db, world.tenant_a, None, t["lead_id"], {"contact": {
        **{k: t["contacts"][0][k] for k in ("name", "phone", "email", "source", "consent",
                                             "consent_how", "consent_at")},
        "dnc": "clear", "dnc_checked": "2026-12-06"}})
    owner_db.commit()
    rec = {**re_funnel.form_leads(owner_db, world.tenant_a)[0]}
    t = next(x for x in re_skip.board(owner_db, world.tenant_a)["queue"])
    rec["contact_id"] = t["contacts"][-1]["id"]
    out = re_funnel.queue_text(owner_db, world.tenant_a, rec)
    owner_db.commit()
    assert "run_id" in out, out
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    ap = owner_db.scalar(select(Approval).where(
        Approval.run_id == uuid.UUID(out["run_id"]), Approval.status == "pending"))
    assert ap is not None and "Pat Owner" in ap.description and "this is Steady" in (
        ap.description)
    assert re_calls.dialed(owner_db, world.tenant_a) == []  # nothing sent before the yes


def _plan(client, world, h, budget=50_000):
    client.put(f"/tenants/{world.tenant_a}/app/flip/marketing", headers=h,
               json={"budget": budget})


def test_marketing_money_only_after_a_yes(client, world, make_token, maker, owner_db, drain):
    h = auth(make_token, world.alice)
    ask = {"test": "mail", "amount": 500, "what": "500 postcards to York tax list"}
    r = client.post(u(world, "/funnel/spend"), headers=h, json=ask)
    assert r.status_code == 409 and "marketing is $0" in r.text
    _plan(client, world, h)
    assert client.post(u(world, "/funnel/spend"), headers=h,
                       json={**ask, "test": "tv"}).status_code == 409
    r = client.post(u(world, "/funnel/spend"), headers=h, json={**ask, "amount": 3001})
    assert r.status_code == 409 and "over the mail test's limit" in r.text  # 30% of $10k
    r = client.post(u(world, "/funnel/paid"), headers=h, json={**ask, "amount": 100})
    assert r.status_code == 409 and "ask for a yes first" in r.text
    r = client.post(u(world, "/funnel/spend"), headers=h, json=ask)
    assert r.status_code == 202, r.text
    w = Worker(maker, retry_base_seconds=0)
    w.run_once()
    owner_db.expire_all()
    ap = owner_db.scalar(select(Approval).where(
        Approval.run_id == uuid.UUID(r.json()["run_id"]), Approval.status == "pending"))
    assert ap.category == "spend" and ap.amount_cents == 50_000
    assert "Jackson buys nothing" in ap.description
    client.post(f"/tenants/{world.tenant_a}/approvals/{ap.id}/decision", headers=h,
                json={"decision": "approve"})
    w.run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    t = next(x for x in client.get(u(world, "/funnel"), headers=h).json()["tests"]
             if x["key"] == "mail")
    assert (t["approved"], t["spent"], t["open"]) == (500, 0, 500)
    assert client.post(u(world, "/funnel/paid"), headers=h,
                       json={**ask, "amount": 501}).status_code == 409
    r = client.post(u(world, "/funnel/paid"), headers=h, json={**ask, "amount": 480})
    assert r.status_code == 200 and r.json() == {"recorded": 480, "open": 20}


def test_a_killed_test_gets_no_more_money(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    _plan(client, world, h)
    for _ in range(2):  # 2 x $1,500 recorded = the mail test's $3,000, no contract
        client.post(f"/tenants/{world.tenant_a}/app/flip/marketing/spend", headers=h,
                    json={"amount": 1500, "what": "postcards", "test": "mail"})
    r = client.post(u(world, "/funnel/spend"), headers=h,
                    json={"test": "mail", "amount": 100, "what": "more postcards"})
    assert r.status_code == 409 and "kill rule" in r.text


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_seller_marketing_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    _plan(client, world, h)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-funnel h4")
        assert "The form is off" in page.inner_text("#rehub192 .re-f-page")
        page.check("#rehub192 .re-f-on input")
        page.fill("#rehub192 .re-f-co", "Steady Ventures")
        page.fill("#rehub192 .re-f-phone", "717-555-0199")
        page.click("#rehub192 .re-f-save")
        page.wait_for_selector("#rehub192 .re-f-page a")
        assert "/f/" in page.inner_text("#rehub192 .re-f-page")
        assert page.locator("#rehub192 .re-ftest").count() == 5
        page.locator("#rehub192 .re-funnel").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

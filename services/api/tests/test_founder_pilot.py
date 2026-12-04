"""ADR-164: the Steady Ventures founder-led pilot. Steady calls by hand; Jackson scores public
leads, drafts free demos (Preview, never sent), keeps real call numbers (zeros are zeros),
tracks the warm lead's status only, and shows the stop rule. Reps wait for a paid deal."""

import uuid
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_whop import courses_biz

from jackson_api import pilot as P
from jackson_api.db import bind_tenant
from jackson_api.models import Approval, Contact, ContentItem, RevenueEntry

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "164-pilot"


def sv(owner_db, world):
    return courses_biz(owner_db, world, name="Steady Ventures")


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/pilot{p}"


def lead(owner_db, world, b, name, **d):
    bind_tenant(owner_db, world.tenant_a)
    c = Contact(tenant_id=world.tenant_a, business_id=b, name=name, company=name,
                phone=d.pop("phone", "+15550100"), industry=d.pop("industry", "HVAC contractor"),
                source_type="public_business_listing",
                source_ref=f"https://maps.google.com/?cid={uuid.uuid4().hex[:8]}",
                lawful_basis="legitimate_interest", score_detail=d,
                dedupe_key=f"t:{uuid.uuid4().hex}")
    owner_db.add(c)
    owner_db.commit()
    return c.id


def test_zeros_are_zeros_and_the_warm_lead_is_tracked_once(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    sv(owner_db, world)
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    client.get(f"/tenants/{world.tenant_a}/app/home", headers=h)
    p = home["pilot"]
    assert p["state"] == "not started" and p["city"] == "" and p["niche"] == P.NICHE["name"]
    assert set(p["numbers"]["total"].values()) == {0} and p["numbers"]["revenue"] == "$0.00"
    assert p["offer"]["name"] == "AI missed-call follow-up bundle"
    assert "ESTIMATE" in p["offer"]["price"] and len(p["offer"]["parts"]) == 3
    assert "200 calls" in p["stop"] and "change the offer" in p["stop"]
    warm = client.get(url(world), headers=h).json()["warm"]
    assert [w["name"] for w in warm] == ["Britney Worthington"]
    assert warm[0]["status"] == "interested" and "no research" in warm[0]["note"]
    rows = owner_db.scalars(select(Contact).where(Contact.tenant_id == world.tenant_a,
                                                  Contact.name == "Britney Worthington")).all()
    assert len(rows) == 1 and rows[0].email is None and rows[0].phone is None
    assert home["marketing"]["team"]["deferred"] is True


def test_no_steady_ventures_no_pilot(client, world, make_token):
    h = auth(make_token, world.alice)
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    assert home["pilot"] is None and home["marketing"] is None
    assert client.post(url(world, "/start"), headers=h, json={}).status_code == 404


def test_leads_are_scored_from_the_public_listing(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    b = sv(owner_db, world)
    good = lead(owner_db, world, b, "Cool Air HVAC", rating=4.2, reviews=40, website=None)
    weak = lead(owner_db, world, b, "Big Corp Plumbing", industry="Plumber", rating=4.9,
                reviews=900, website="https://bigcorp.example")
    nophone = lead(owner_db, world, b, "Quiet Heating", phone=None, rating=4.0, reviews=20)
    ls = client.get(url(world), headers=h).json()["leads"]
    order = [x["id"] for x in ls]
    assert order.index(str(good)) < order.index(str(weak))
    assert order.index(str(good)) < order.index(str(nophone))
    top = ls[0]
    assert top["id"] == str(good) and top["score"] == 100
    assert any("no website" in w for w in top["why"]) and top["source"].startswith("https://")


def test_lead_search_asks_for_the_cost_first(client, world, make_token, owner_db,
                                             monkeypatch):
    h = auth(make_token, world.alice)
    sv(owner_db, world)
    k = {"idempotency_key": "pilot-test-1"}
    r = client.post(url(world, "/leads/find"), headers=h, json=k)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "city_first"
    client.post(url(world, "/setup"), headers=h, json={"city": "Tampa, FL"})
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    r = client.post(url(world, "/leads/find"), headers=h, json=k)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "apify_missing"
    monkeypatch.setenv("APIFY_TOKEN", "apify_test")
    r = client.post(url(world, "/leads/find"), headers=h, json=k)
    assert r.status_code == 202 and r.json()["cap_usd"] == "0.50"
    assert "Waiting for your yes" in r.json()["message"]


def test_marking_leads_counts_real_numbers_and_dnc_sticks(client, world, make_token,
                                                          owner_db):
    h = auth(make_token, world.alice)
    b = sv(owner_db, world)
    a = lead(owner_db, world, b, "Cool Air HVAC")
    z = lead(owner_db, world, b, "Grumpy Pipes")
    client.post(url(world, "/start"), headers=h, json={})
    for what in ("answered", "interested", "booked"):
        assert client.post(url(world, f"/leads/{a}/mark"), headers=h,
                           json={"what": what}).status_code == 200
    r = client.post(url(world, f"/leads/{z}/mark"), headers=h, json={"what": "do_not_call"})
    assert r.json()["do_not_call"] is True
    client.post(url(world, "/log"), headers=h, json={"field": "calls"})
    p = client.get(url(world), headers=h).json()
    t = p["numbers"]["total"]
    assert t == {"calls": 2, "answered": 1, "interested": 1, "booked": 1, "demos": 0,
                 "closed": 0}
    assert p["numbers"]["today"]["calls"] == 2 and p["state"] == "day 1 of 14"
    assert p["leads"][-1]["id"] == str(z) and p["leads"][-1]["do_not_call"]
    client.post(url(world, "/log"), headers=h, json={"field": "calls", "n": -1})
    assert client.get(url(world), headers=h).json()["numbers"]["total"]["calls"] == 1
    assert client.post(url(world, "/log"), headers=h,
                       json={"field": "revenue"}).status_code == 422


def test_stop_rule_and_paid_deal_open_reps(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    b = sv(owner_db, world)
    client.post(url(world, "/start"), headers=h, json={})
    for _ in range(P.TARGETS["stop_calls"]):
        P.log(owner_db, world.tenant_a, None, "calls")
    owner_db.commit()
    p = client.get(url(world), headers=h).json()
    assert p["state"] == "stop rule" and "Change the offer" in p["line"]
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=b, kind="actual",
                              amount_cents=80000, period="2026-12", source="manual"))
    owner_db.commit()
    p = client.get(url(world), headers=h).json()
    assert p["state"] == "paid" and p["numbers"]["revenue"] == "$800.00"
    team = client.get(f"/tenants/{world.tenant_a}/app/marketing", headers=h).json()["team"]
    assert team["deferred"] is False


def test_demo_draft_waits_in_preview_and_is_never_sent(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    b = sv(owner_db, world)
    a = lead(owner_db, world, b, "Cool Air HVAC")
    r = client.post(url(world, f"/leads/{a}/demo"), headers=h, json={})
    again = client.post(url(world, f"/leads/{a}/demo"), headers=h, json={})
    assert r.json()["content_id"] == again.json()["content_id"]
    c = owner_db.get(ContentItem, uuid.UUID(r.json()["content_id"]))
    assert c.channel == "email" and c.kind == "demo" and "Cool Air HVAC" in c.body
    assert "PLACEHOLDER" in c.body and "[PRICE" in c.body
    items = client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()["items"]
    assert any(x["id"] == str(c.id) for x in items)
    no = client.post(f"/tenants/{world.tenant_a}/content/{c.id}/post", headers=h, json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    assert owner_db.scalar(select(Approval.id).where(
        Approval.tenant_id == world.tenant_a)) is None  # nothing asked to send


def test_script_is_one_page_with_objections_and_tcpa_rules(client, world, make_token):
    r = client.get(url(world, "/script.md"), headers=auth(make_token, world.alice))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    t = r.text
    assert "Dial by hand" in t and "Do not call" in t and "## Objections" in t
    assert t.count("- **\"") == len(P.SCRIPT["objections"]) >= 6
    assert "Demo builder checklist" in t and "Jackson never sends it" in t
    assert "%" not in t and "guarantee" not in t.lower()


def _shots(page, where, name):
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{where}-{name}.png"), full_page=False)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_pilot_card_on_home_desktop_and_phone(client, world, make_token, owner_db, where):
    b = sv(owner_db, world)
    a = lead(owner_db, world, b, "Cool Air HVAC", rating=4.2, reviews=40)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#pl164 .pl-line")
        assert "Not started" in page.text_content("#pl164 .pl-line")
        assert page.text_content("#pl164 [data-kpi='calls'] .v") == "0"
        assert page.text_content("#pl164 [data-kpi='revenue'] .v") == "$0.00"
        assert "200 calls" in page.text_content("#pl164 .pl-stop")
        page.wait_for_selector("#pl164 .pl-warm li:has-text('Britney Worthington')")
        assert page.locator("#pl164 .pl-warm .pl-answered").count() == 0
        page.fill("#pl-city", "Tampa, FL")
        page.click("#pl164 .pl-save")
        page.wait_for_selector("#toast44:has-text('Saved')")
        page.wait_for_selector("#pl164 .pl-start")
        page.click("#pl164 .pl-start")
        page.wait_for_selector("#ask44[open]:has-text('Start the pilot today?')")
        page.click("#ask44 button.ok")
        page.wait_for_selector("#pl164 .pl-line:has-text('day 1 of 14')")
        page.click("#pl164 .pl-list summary")
        row = f"#pl164 [data-lead='{a}']"
        page.wait_for_selector(row)
        page.click(f"{row} .pl-answered")
        page.wait_for_selector("#pl164 [data-kpi='answered'] .v:has-text('1')")
        assert page.text_content("#pl164 [data-kpi='calls'] .v") == "1"
        page.click("#pl164 [data-kpi='calls'] .pl-plus")
        page.wait_for_selector("#pl164 [data-kpi='calls'] .v:has-text('2')")
        page.locator("#pl164").scroll_into_view_if_needed()
        _shots(page, where, "pilot")
        page.click("#pl164 .pl-list summary")
        page.click(f"{row} .pl-demo")
        page.wait_for_selector("#toast44:has-text('Demo draft is in Preview')")
        page.click("#pl164 .pl-script summary")
        assert "We answer every call." in page.text_content("#pl164 .pl-script")
        page.locator("#pl164 .pl-script").scroll_into_view_if_needed()
        _shots(page, where, "script")
        assert errors == [], errors

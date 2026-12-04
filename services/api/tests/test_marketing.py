"""ADR-162: Marketing mode. The plans (Steady Ventures first, then the Replay trainer, then
classes and webinars) are pending ideas with their cost; Steady Ventures' first drafts wait
in Preview; Home shows "What Jackson would do this week", the 14-day plan with real counts
and the "Switch on Steady Sales Team" checklist (real zeros). Nothing posts, sends, calls or
pays: posts need the Preview yes and a real booking link, email drafts are never sent."""

import json
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_whop import courses_biz

from jackson_api import marketing as mk
from jackson_api.marketing_plans import PLANS, SALES_TEAM
from jackson_api.models import ContentItem, Opportunity, RevenueEntry

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "162-marketing"


def sv(owner_db, world):
    courses_biz(owner_db, world, name="Steady Trades University")
    return courses_biz(owner_db, world, name="Steady Ventures")


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/marketing{p}"


def test_plans_are_pending_ideas_in_order_with_cost(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    sv(owner_db, world)
    ideas = client.get(f"/tenants/{world.tenant_a}/app/ideas", headers=h).json()
    again = client.get(f"/tenants/{world.tenant_a}/app/ideas", headers=h).json()
    assert again == ideas  # added once
    rows = owner_db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == world.tenant_a,
        Opportunity.dedupe_key.like("idea:marketing:%"))).all()
    assert len(rows) == len(PLANS) == 3
    by = {r.dedupe_key.removeprefix("idea:marketing:"): r for r in rows}
    assert [p["key"] for p in sorted(PLANS, key=lambda p: p["order"])][0] == "steady-ventures"
    first = by["steady-ventures"]
    assert first.status == "new" and first.scores["probability"] is None
    m = first.scores["marketing"]
    assert len(m["hooks"]) == 10 and len(m["funnels"]) == 3
    names = " ".join(o["name"] for o in m["offers"])
    assert "AI sales coach" in names or "AI Sales Coach" in names
    assert all("ESTIMATE" in o["price"] or "estimate" in o["price"].lower() or "free" in
               o["price"].lower() for o in m["offers"])
    assert m["cost"]["usd"] == first.scores["plan"]["budget_usd"] > 0
    assert m["sprint"]["days"] == 14 and m["sprint"]["stop"] and m["sprint"]["metric"]
    assert any("wojo" in (s.get("fact") or "").lower() for s in first.sources)
    d = client.get(f"/tenants/{world.tenant_a}/app/ideas/{first.id}", headers=h).json()
    assert d["marketing"]["goal"] and d["probability"] is None


def test_drafts_wait_in_preview_and_cannot_go_out(client, world, make_token, owner_db,
                                                   monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    h = auth(make_token, world.alice)
    sv(owner_db, world)
    r = client.post(url(world, "/prepare"), headers=h, json={}).json()
    assert r["ideas_added"] == 3 and r["drafts_added"] == 6
    assert client.post(url(world, "/prepare"), headers=h, json={}).json()["drafts_added"] == 0
    items = client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()["items"]
    mine = [x for x in items if "ADR-162" in (x.get("title") or "")]
    assert len(mine) == 6
    post = next(x for x in mine if x["platform"].startswith("Facebook"))
    rules = {r["rule"]: r["ok"] for r in post["rules"]}
    assert rules["Real link (not a placeholder)"] is False
    refused = client.post(f"/tenants/{world.tenant_a}/content/{post['id']}/post", headers=h,
                          json={})
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "checkout_placeholder"
    email = owner_db.scalar(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.channel == "email",
        ContentItem.title.like("%ADR-162%")))
    assert "STOP" in email.body or "stop" in email.body.lower()
    no = client.post(f"/tenants/{world.tenant_a}/content/{email.id}/post", headers=h, json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"


def test_sprint_counts_are_real_and_the_stop_rule_shows(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    b = sv(owner_db, world)
    s = client.get(url(world), headers=h).json()["sprint"]
    assert s["state"] == "not started" and s["numbers"]["booked_calls"] == 0
    assert s["numbers"]["paid_projects"] == 0 and s["numbers"]["posts_out"] == 0
    s = client.post(url(world, "/sprint"), headers=h, json={}).json()
    assert s["state"] == "day 1 of 14" and s["numbers"]["drafts_waiting"] == 6
    s = client.post(url(world, "/booked"), headers=h, json={"who": "Ink & Co"}).json()
    assert s["numbers"]["booked_calls"] == 1 and s["state"] == "day 1 of 14"
    owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=b, kind="actual",
                              amount_cents=150000, period="2026-12",
                              source="manual"))
    owner_db.commit()
    s = client.get(url(world), headers=h).json()["sprint"]
    assert s["numbers"]["paid_projects"] == 1 and s["state"] == "success"
    # 15 days in with no booked call: the stop rule shows
    from datetime import UTC, datetime, timedelta

    from jackson_api.db import bind_tenant
    bind_tenant(owner_db, world.tenant_a)
    owner_db.query(RevenueEntry).filter(RevenueEntry.business_id == b).delete()
    from jackson_api.models import MemoryRecord
    for m in owner_db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == world.tenant_a,
            MemoryRecord.key.in_([mk.SPRINT_KEY, mk.BOOKED_KEY]))).all():
        if m.key == mk.BOOKED_KEY:
            owner_db.delete(m)
        else:
            ago = (datetime.now(UTC) - timedelta(days=15)).isoformat()
            m.content = json.dumps({"started": ago})
    owner_db.commit()
    s = client.get(url(world), headers=h).json()["sprint"]
    assert s["state"] == "stop rule" and s["numbers"]["booked_calls"] == 0


def test_no_business_no_plan(client, world, make_token, owner_db):
    client.get(f"/tenants/{world.tenant_a}/app/ideas", headers=auth(make_token, world.alice))
    assert owner_db.scalar(select(Opportunity.id).where(
        Opportunity.tenant_id == world.tenant_a,
        Opportunity.dedupe_key.like("idea:marketing:%"))) is None


def test_sales_team_is_zeros_and_the_checklist_ticks(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    t = client.get(url(world), headers=h).json()["team"]
    assert set(t["numbers"].values()) == {0} and t["done"] == 0 and t["total"] == len(SALES_TEAM)
    assert "real zeros" in t["note"] and "calls, texts or emails" in t["note"]
    t = client.post(url(world, "/team/booking_link"), headers=h, json={"done": True}).json()
    assert t["done"] == 1 and next(s for s in t["steps"] if s["key"] == "booking_link")["done"]
    t = client.post(url(world, "/team/booking_link"), headers=h, json={"done": False}).json()
    assert t["done"] == 0
    assert client.post(url(world, "/team/nope"), headers=h, json={"done": True}).status_code == 404


def test_offer_site_is_an_unpublished_draft(client, world, make_token):
    r = client.get(url(world, "/site.html"), headers=auth(make_token, world.alice))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.headers["x-robots-tag"] == "noindex" and 'content="noindex,nofollow"' in r.text
    assert "DRAFT preview, not published" in r.text and "ESTIMATES" in r.text
    assert "tattoo shop" in r.text and "Lana McKenna" in r.text
    assert "%" not in r.text.split("<body>")[1]  # no win-rate or income percentages


def test_week_card_says_what_waits_on_steady(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    sv(owner_db, world)
    client.post(url(world, "/prepare"), headers=h, json={})
    home = client.get(f"/tenants/{world.tenant_a}/app/home", headers=h).json()
    w = home["marketing"]["week"]
    assert w["focus"] == "Steady Ventures" and w["order"][0].startswith("Steady Ventures")
    whos = [x["who"] for x in w["items"]]
    assert whos[0] == "you" and "jackson" in whos
    assert any("6 Steady Ventures draft(s)" in x["what"] for x in w["items"])
    assert home["marketing"]["sprint"]["exists"] is True


def _shots(page, where, name):
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{where}-{name}.png"), full_page=False)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_marketing_cards_on_home_desktop_and_phone(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'ideas'")
        page.wait_for_selector("text=Steady Ventures: get the first booked calls")
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#wk162 .wk-list li")
        assert "What Jackson would do this week" in page.text_content("#wk162")
        assert "Steady Ventures" in page.text_content("#wk162")
        page.wait_for_selector("#sp162 .sp-start")
        assert page.text_content("#sp162 [data-kpi='booked_calls'] .v") == "0"
        assert "Stop rule" in page.text_content("#sp162")
        assert page.text_content("#tm162 [data-kpi='reps'] .v") == "0"
        page.locator("#wk162").scroll_into_view_if_needed()
        _shots(page, where, "home")
        page.click("#sp162 .sp-start")
        page.wait_for_selector("#ask44[open]:has-text('Start the 14-day plan?')")
        page.click("#ask44 button.ok")
        page.wait_for_selector("#toast44:has-text('Started')")
        page.wait_for_selector("#sp162 .sp-line:has-text('day 1 of 14')")
        page.check("#tm162 input[data-step='booking_link']")
        page.wait_for_selector("#tm162 .tm-count:has-text('1 of 8 done')")
        page.locator("#tm162").scroll_into_view_if_needed()
        _shots(page, where, "sales-team")
        assert errors == [], errors
    assert client.get(url(world), headers=auth(make_token, world.alice)).json()["team"]["done"] == 1

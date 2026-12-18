"""ADR-252: the Retention team (the Retention leg). Every switch starts off; the daily n8n
run does nothing until the Retention Lead is on; "Run once now" drafts check-ins, review
asks, win-back notes and held Discord welcomes into Preview, puts upsell picks on Sales'
CRM list, and lists churn from real Whop rows; nothing is sent or posted; keys are shown
as set or missing, never read out."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import func, select
from test_marketing import sv
from test_n8n import KEY, post

from jackson_api import n8n_bridge as B
from jackson_api import retention_team as RT
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import Business, Contact, ContentItem, OutreachMessage, WhopMember


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/retention/leg{p}"


def mine(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like(f"{RT.PREFIX} %"))).all()


def ago(days: float) -> str:
    return (datetime.now(UTC) - timedelta(days=days, hours=1)).isoformat()


def member(owner_db, world, mid, status, biz, buys, name=None, period_end=None,
           discord_id=None):
    owner_db.add(WhopMember(
        tenant_id=world.tenant_a, membership_id=mid, business_id=biz, status=status,
        name=name, username=mid.removeprefix("mem_"), period_end=period_end,
        discord_id=discord_id,
        purchases=[{"payment_id": f"pay_{mid}_{i}", "product": product, "amount_cents": 100,
                    "currency": "usd", "at": ago(days)}
                   for i, (product, days) in enumerate(buys)]))


def setup_people(owner_db, world):
    sv(owner_db, world)
    su = owner_db.scalar(select(Business.id).where(
        Business.tenant_id == world.tenant_a, Business.name == "Steady Trades University"))
    mi = owner_db.scalar(select(Business.id).where(
        Business.tenant_id == world.tenant_a, Business.name == "Steady Ventures"))
    course = "Steady Trades University"
    member(owner_db, world, "mem_day3", "active", su, [(course, 3)], name="Ann Day")
    member(owner_db, world, "mem_day8", "active", su, [(course, 8)], name="Bo Week")
    member(owner_db, world, "mem_repeat", "active", su, [(course, 10), (course, 40)],
           name="Cy Repeat")
    member(owner_db, world, "mem_left", "canceled", su, [(course, 60)], name="Dana Lee",
           period_end=ago(5))
    member(owner_db, world, "mem_failed", "past_due", su, [(course, 35)], name="Eli Late")
    member(owner_db, world, "mem_coached", "active", su, [("One-on-one coaching", 20)],
           name="Flo Coached")
    member(owner_db, world, "mem_new", "active", su, [(course, 2)], name="Gus New",
           discord_id="123456789")
    owner_db.add(Contact(tenant_id=world.tenant_a, business_id=mi, name="Hal Client",
                         email="hal@example.test", source_type="inbound",
                         source_ref="booked call", lawful_basis="consent", stage="won",
                         dedupe_key="email:hal@example.test"))
    owner_db.commit()
    return su, mi


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "secret-whop-value")
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in RT.AGENTS]
    assert len(d["agents"]) == 7
    assert not any(a["on"] for a in d["agents"])
    assert d["totals"]["on"] == 0 and d["churn"] is None
    ch = next(a for a in d["agents"] if a["key"] == "churn")
    assert {"name": "WHOP_API_KEY", "set": True} in ch["keys"]
    com = next(a for a in d["agents"] if a["key"] == "community")
    assert "DISCORD_BOT_TOKEN" in com["keys_missing"]
    assert com["state"] == "manual" and com["can_switch"] is False
    assert "secret-whop-value" not in str(d)


def test_only_the_owner_switches_and_the_community_helper_cant_be_switched_on(
        client, world, make_token):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(url(world, "/switch/community"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    r = client.post(url(world, "/switch/nobody"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["on"] is True
    assert next(a for a in r.json()["board"]["agents"] if a["key"] == "lead")["on"]
    r = client.post(url(world, "/switch/lead"), json={"on": False},
                    headers=auth(make_token, world.alice))
    assert r.json()["on"] is False
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["on"] == 0
    r = client.post(url(world, "/run-once"), headers=auth(make_token, world.carol))
    assert r.status_code == 403


def test_run_once_drafts_hands_to_sales_and_sends_nothing(client, world, make_token,
                                                          owner_db):
    setup_people(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.post(url(world, "/run-once"), headers=h)
    assert r.status_code == 200, r.text
    r = r.json()
    # day 3 + day 7 check-ins, SU + Make It review asks, one win-back, two Discord drafts
    assert r["followup"]["drafted"] == 2 and r["review"]["drafted"] == 2, r
    assert r["winback"]["drafted"] == 1 and r["community"]["drafted"] == 2, r
    assert r["drafted"] == 7 and r["handed"] == 2, r
    assert r["churn"] == {"failed": 1, "cancelled": 1, "refunds_7d": 0}
    again = client.post(url(world, "/run-once"), headers=h).json()
    assert again["drafted"] == 0 and again["handed"] == 0, again

    items = mine(owner_db, world)
    assert len(items) == 7
    assert all(c.status == "in_review" and not c.external_post_id for c in items)
    by = {(c.review["agent"], c.review.get("step")): c for c in items
          if c.review["agent"] != "community"}
    assert {x["membership_id"] for x in by[("followup", 3)].review["to"]} == {"mem_day3"}
    assert {x["membership_id"] for x in by[("followup", 7)].review["to"]} == {"mem_day8"}
    win = by[("winback", None)]
    assert "Hi Dana" in win.body and win.review["to"][0]["membership_id"] == "mem_left"
    asks = [c for c in items if c.review["agent"] == "review"]
    who = {x.get("membership_id") or x.get("name") for c in asks for x in c.review["to"]}
    assert who == {"mem_repeat", "Hal Client"}
    for c in items:
        body = c.body.lower()
        for bad in ("guarantee", "get rich", "$", "win rate", "base44", "testimonial:"):
            assert bad not in body, (c.title, bad)
        if c.channel == "email":
            assert "{postal_address}" in c.body and "Reply STOP" in c.body, c.title
            if "Steady Trades University" in c.title or c.review["agent"] == "winback":
                assert DISCLAIMER in c.body, c.title
        else:
            assert c.channel == "discord" and c.review.get("held"), c.title
    assert any("<@123456789>" in c.body for c in items if c.channel == "discord")
    assert owner_db.scalar(select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == world.tenant_a)) == 0

    picks = owner_db.scalars(select(Contact).where(
        Contact.tenant_id == world.tenant_a,
        Contact.notes.like(f"%{RT.MARK} upsell ready%"))).all()
    assert {c.name for c in picks} == {"Cy Repeat", "Hal Client"}
    cy = next(c for c in picks if c.name == "Cy Repeat")
    assert cy.source_type == "existing_customer" and "one-on-one coaching" in cy.notes
    hal = next(c for c in picks if c.name == "Hal Client")
    assert hal.stage == "won" and "monthly hosting" in hal.notes

    d = client.get(url(world), headers=h).json()
    assert d["totals"]["waiting"] == 7 and d["totals"]["handed"] == 2


def test_held_discord_drafts_cant_be_approved(client, world, make_token, owner_db):
    setup_people(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(url(world, "/run-once"), headers=h)
    held = next(c for c in mine(owner_db, world) if c.channel == "discord")
    from jackson_api.preview import sha

    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{held.id}/approve",
                    json={"hash": sha(held.body)}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"


def test_daily_n8n_run_does_nothing_until_the_lead_is_on(client, world, make_token,
                                                         owner_db, keyed):
    setup_people(owner_db, world)
    ev = {"type": "retention.run", "source": "n8n:retention-run", "event_id": "ret-1",
          "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert "switched off" in r.json()["recorded"]
    assert mine(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "ret-2"})
    assert mine(owner_db, world) == []  # the Lead is on, but no agent is
    client.post(url(world, "/switch/followup"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "ret-3"})
    items = mine(owner_db, world)
    assert len(items) == 2 and {c.review["agent"] for c in items} == {"followup"}
    assert owner_db.scalar(select(func.count()).select_from(Contact).where(
        Contact.tenant_id == world.tenant_a,
        Contact.notes.like(f"%{RT.MARK}%"))) == 0  # Upsell Picker is off
    client.post(url(world, "/switch/churn"), json={"on": True}, headers=h)
    d = client.get(url(world), headers=h).json()
    assert [x["membership_id"] for x in d["churn"]["failed"]] == ["mem_failed"]
    assert [x["membership_id"] for x in d["churn"]["cancelled"]] == ["mem_left"]


def test_console_shows_the_retention_team_card(client):
    page = client.get("/console").text
    assert "/console/retentionteam.js" in page
    js = client.get("/console/retentionteam.js")
    assert js.status_code == 200
    for needed in ("/app/retention/leg", "/app/retention/leg/switch/", "/leg/run-once"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "retentionTeamCard" in client.get("/console/jackson.js").text

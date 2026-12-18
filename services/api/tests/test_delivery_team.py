"""ADR-251: the Delivery team (the Delivery leg). Every switch starts off; the n8n run does
nothing until the Delivery Lead is on; "Run once now" drafts welcome emails, access plans,
build briefs, support answers and site updates into Preview, once; emails are never sent,
access plans and build briefs are held and can't be approved; buyer names only for the
owner; keys are shown as set or missing, never read out."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_marketing import sv
from test_n8n import KEY, post

from jackson_api import delivery_team as DT
from jackson_api import n8n_bridge as B
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import (
    Business,
    Contact,
    ContentItem,
    RevenueEntry,
    SiteProject,
    Ticket,
    WhopMember,
)


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/delivery/leg{p}"


def mine(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like(f"{DT.PREFIX} · %"))).all()


def shop(owner_db, world):
    """Two fresh paid orders (one SU buyer with an active membership, one Make It order
    Jackson can't match to a membership), one old backfilled sale, a Won Make It client
    with a built site, and three open tickets."""
    mk = sv(owner_db, world)
    su = owner_db.scalar(select(Business.id).where(
        Business.tenant_id == world.tenant_a, Business.name == "Steady Trades University"))
    now = datetime.now(UTC)
    t = world.tenant_a
    for ref, biz, cents, ago in (("pay_1", su, 9900, timedelta(hours=2)),
                                 ("pay_2", mk, 50000, timedelta(hours=3)),
                                 ("pay_old", su, 9900, timedelta(hours=1))):
        owner_db.add(RevenueEntry(tenant_id=t, business_id=biz, kind="actual",
                                  amount_cents=cents, currency="usd",
                                  period=(now - ago).strftime("%Y-%m"),
                                  source="whop", reference=f"whop:{ref}",
                                  created_at=now - ago))
    owner_db.add(WhopMember(
        tenant_id=t, membership_id="mem_1", business_id=su, status="active",
        name="Terry Buyer", purchases=[{"payment_id": "pay_1",
                                        "product": "Steady Trades University",
                                        "amount_cents": 9900, "currency": "usd",
                                        "at": (now - timedelta(hours=2)).isoformat()}]))
    owner_db.add(WhopMember(  # a sale a sync backfilled: paid long ago
        tenant_id=t, membership_id="mem_old", business_id=su, status="active",
        name="Old Buyer", purchases=[{"payment_id": "pay_old", "product": "Old thing",
                                      "amount_cents": 9900, "currency": "usd",
                                      "at": (now - timedelta(days=90)).isoformat()}]))
    owner_db.add(Contact(tenant_id=t, business_id=mk, name="Dana Client",
                         company="Dana's Bakery", email="dana@bakery.test", stage="won",
                         source_type="inbound", source_ref="test", lawful_basis="consent",
                         dedupe_key="dana@bakery.test",
                         notes="We bake bread and cakes. Want people to order online."))
    owner_db.add(SiteProject(tenant_id=t, business_id=mk, name="Dana's Bakery site",
                             requirements={"business_name": "Dana's Bakery",
                                           "tagline": "Fresh bread",
                                           "contact_email": "dana@bakery.test"},
                             status="ready"))
    for subj, body, mood in (("Course login", "Where do I get access to the course?", "calm"),
                             ("Money", "I want a refund please", "upset"),
                             ("Angry", "This is the worst", "angry")):
        owner_db.add(Ticket(tenant_id=t, business_id=su, channel="email",
                            from_address="stu@example.test", subject=subj, body=body,
                            mood=mood, mood_reasons=[], status="open"))
    owner_db.commit()


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           owner_db, monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "secret-whop-value")
    monkeypatch.delenv("NETLIFY_AUTH_TOKEN", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in DT.AGENTS]
    assert len(d["agents"]) == 6
    assert not any(a["on"] for a in d["agents"])
    assert d["totals"]["on"] == 0 and d["totals"]["orders"] == 0
    lead = next(a for a in d["agents"] if a["key"] == "lead")
    assert {"name": "WHOP_API_KEY", "set": True} in lead["keys"]
    st = next(a for a in d["agents"] if a["key"] == "status")
    assert "NETLIFY_AUTH_TOKEN" in st["keys_missing"]
    assert "secret-whop-value" not in str(d)


def test_only_the_owner_switches_and_impossible_agents_cant_be_switched_on(
        client, world, make_token, owner_db, monkeypatch):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(url(world, "/switch/nobody"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    monkeypatch.setitem(DT.BY_KEY, "ghost", {"key": "ghost", "name": "Ghost", "auto": None,
                                            "needs": ["an account that doesn't exist"]})
    r = client.post(url(world, "/switch/ghost"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "cant_switch"
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["on"] is True
    assert next(a for a in r.json()["board"]["agents"] if a["key"] == "lead")["on"]
    r = client.post(url(world, "/switch/lead"), json={"on": False},
                    headers=auth(make_token, world.alice))
    assert r.json()["on"] is False
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["on"] == 0


def test_the_lead_lists_orders_and_flags_them_read_only(client, world, make_token, owner_db):
    shop(owner_db, world)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["orders"] == 2  # the backfilled sale isn't a new order
    assert d["totals"]["flagged"] == 2 and d["totals"]["onboarded"] == 0
    assert d["totals"]["for_you"] == 2  # the refund and the angry customer
    by = {o["ref"]: o for o in d["orders"]}
    assert by["pay_1"]["access"] == "ok" and by["pay_1"]["welcome"] == "none"
    assert by["pay_1"]["buyer"] == "Terry Buyer"
    assert by["pay_2"]["access"] == "check"
    assert mine(owner_db, world) == []  # looking drafts nothing
    viewer = client.get(url(world), headers=auth(make_token, world.carol)).json()
    assert "Terry" not in str(viewer)  # buyer names only for the owner


def test_run_once_drafts_everything_once_and_nothing_goes_out(client, world, make_token,
                                                               owner_db):
    shop(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.post(url(world, "/run"), headers=h).json()
    # 2 welcomes, 1 access plan (pay_2), 1 build brief, 1 support answer, 1 site update
    assert r["drafted"] == 6, r
    assert len(r["for_you"]) == 2
    again = client.post(url(world, "/run"), headers=h).json()
    assert again["drafted"] == 0
    items = mine(owner_db, world)
    assert len(items) == 6
    assert all(c.channel == "email" and c.status == "in_review" for c in items)
    assert not any(c.external_post_id for c in items)
    held = [c for c in items if (c.review or {}).get("held")]
    assert sorted(c.review["agent"] for c in held) == ["access", "intake"]
    emails = [c for c in items if not (c.review or {}).get("held")]
    assert sorted(c.review["agent"] for c in emails) == ["status", "support", "welcome",
                                                          "welcome"]
    for c in emails:
        assert "Reply STOP" in c.body and "{postal_address}" in c.body, c.title
        for bad in ("guarantee", "get rich", "$", "win rate", "base44"):
            assert bad not in c.body.lower(), (c.title, bad)
    su = next(c for c in emails if c.title.endswith("pay_1"))
    assert DISCLAIMER in su.body and "university built for traders" in su.body
    assert "Hi Terry" in su.body
    mk = next(c for c in emails if c.title.endswith("pay_2"))
    assert DISCLAIMER not in mk.body and "Make It Command" in mk.body
    answer = next(c for c in emails if c.review["agent"] == "support")
    assert answer.review["to"] == "stu@example.test" and "whop.com/hub" in answer.body
    assert DISCLAIMER in answer.body
    update = next(c for c in emails if c.review["agent"] == "status")
    assert update.review["to"] == "dana@bakery.test" and "Dana's Bakery" in update.body
    brief = next(c for c in held if c.review["agent"] == "intake")
    assert "We bake bread" in brief.body and "GitHub" in brief.review["held"]
    tickets = owner_db.scalars(select(Ticket).where(Ticket.tenant_id == world.tenant_a)).all()
    assert all(t.status == "open" for t in tickets)  # Steady marks them answered
    d = client.get(url(world), headers=h).json()
    assert d["totals"]["waiting"] == 6 and d["totals"]["held"] == 2
    assert {o["welcome"] for o in d["orders"]} == {"waiting"}


def test_held_drafts_cant_be_approved(client, world, make_token, owner_db):
    shop(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(url(world, "/run"), headers=h)
    plan = next(c for c in mine(owner_db, world) if c.review.get("agent") == "access")
    from jackson_api.preview import sha

    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{plan.id}/approve",
                    json={"hash": sha(plan.body)}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"


def test_n8n_run_does_nothing_until_the_lead_is_on(client, world, make_token, owner_db,
                                                   keyed):
    shop(owner_db, world)
    ev = {"type": "delivery.run", "source": "n8n:delivery-run", "event_id": "dl-1",
          "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert "switched off" in r.json()["recorded"]
    assert mine(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "dl-2"})
    assert mine(owner_db, world) == []  # the Lead is on, but no agent is
    client.post(url(world, "/switch/welcome"), json={"on": True}, headers=h)
    r = post(client, world, {**ev, "event_id": "dl-3"})
    assert r.status_code == 200, r.text
    items = mine(owner_db, world)
    assert len(items) == 2 and {c.review["agent"] for c in items} == {"welcome"}


def test_console_shows_the_delivery_team_card(client):
    page = client.get("/console").text
    assert "/console/deliveryteam.js" in page
    js = client.get("/console/deliveryteam.js")
    assert js.status_code == 200
    for needed in ("/app/delivery/leg", "/app/delivery/leg/switch/", "/leg/run"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "deliveryTeamCard" in client.get("/console/jackson.js").text

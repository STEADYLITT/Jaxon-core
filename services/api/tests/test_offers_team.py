"""ADR-250: the Offers team (the Offers leg). Every switch starts off; only the owner
switches; the weekly n8n check drafts nothing until the Offer Lead is on; "Run once now"
drafts offer sheets, page drafts and checkout plans into Preview, held, once a week; nothing
goes public and no product, payment link, site or approval is created; keys are shown as
set or missing, never read out."""

import pytest
from conftest import auth
from sqlalchemy import func, select
from test_marketing import sv
from test_n8n import KEY, post

from jackson_api import n8n_bridge as B
from jackson_api import offers_team as OT
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import (
    Approval,
    Business,
    ContentItem,
    ShopProduct,
    SiteProject,
    WhopLink,
)


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/offers/leg{p}"


def mine(owner_db, world):
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like(f"{OT.PREFIX} %"))).all()


def count(owner_db, model):
    return owner_db.scalar(select(func.count()).select_from(model))


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           monkeypatch):
    monkeypatch.setenv("NETLIFY_AUTH_TOKEN", "secret-netlify-value")
    monkeypatch.delenv("WHOP_API_KEY", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in OT.AGENTS]
    assert len(d["agents"]) == 4
    assert not any(a["on"] for a in d["agents"])
    assert d["totals"]["on"] == 0 and d["totals"]["offers"] == 3
    pb = next(a for a in d["agents"] if a["key"] == "page_builder")
    assert {"name": "NETLIFY_AUTH_TOKEN", "set": True} in pb["keys"]
    cb = next(a for a in d["agents"] if a["key"] == "checkout_builder")
    assert "WHOP_API_KEY" in cb["keys_missing"]
    assert "secret-netlify-value" not in str(d)
    make_it = next(o for o in d["offers"] if o["key"] == "make-it")
    assert make_it["cta"] == "Book a call" and "no prices" in make_it["checkout"].lower()


def test_only_the_owner_switches_and_unknown_agents_are_refused(client, world, make_token):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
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


def test_an_agent_with_nothing_to_run_cant_be_switched_on(monkeypatch):
    monkeypatch.setitem(OT.BY_KEY, "ghost", {"key": "ghost", "name": "Ghost", "auto": None,
                                             "needs": ["an account"]})
    with pytest.raises(OT.Refused):
        OT.set_switch(None, None, None, "ghost", True)


def test_run_once_drafts_held_drafts_and_creates_nothing(client, world, make_token,
                                                         owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    before = {m: count(owner_db, m) for m in (ShopProduct, WhopLink, SiteProject, Approval)}
    r = client.post(url(world, "/run"), headers=h).json()
    # 3 offer sheets + 3 page drafts + 2 checkout plans (Make It has no checkout by rule)
    assert r["drafted"] == 3 + 3 + 2, r
    assert r["missing_businesses"] == []
    assert any("Make It Command" in s for s in r["skipped"])
    assert len(r["live_offers"]) == 3
    again = client.post(url(world, "/run"), headers=h).json()
    assert again["drafted"] == 0
    items = mine(owner_db, world)
    assert len(items) == 8
    assert {c.kind for c in items} == {"offer_copy", "page_draft", "checkout_plan"}
    for c in items:
        assert c.status == "in_review" and c.channel == "blog", c.title
        assert (c.review or {}).get("held"), c.title
        assert not c.external_post_id and c.approved_by is None
        assert c.review["claims"] == [], c.title
        for bad in ("guarantee", "get rich", "$", "win rate", "base44"):
            assert bad not in c.body.lower(), (c.title, bad)
        if "Steady Trades University" in c.title or "Replay Trainer" in c.title:
            assert DISCLAIMER in c.body, c.title
    pages = [c for c in items if c.kind == "page_draft"]
    assert all(c.review["checks"]["passed"] for c in pages), [c.review for c in pages]
    sheet = next(c for c in items if c.kind == "offer_copy" and "Make It" in c.title)
    assert "Book a call: https://www.makeitcommand.com" in sheet.body
    su = next(c for c in items if c.kind == "offer_copy" and "University" in c.title)
    assert "Not just some Zoom one-on-one session" in su.body
    assert "https://steadytradesuniversity.com/apply?offer=one_on_one" in su.body
    # nothing public, no product, payment link, site or approval was made
    owner_db.expire_all()
    after = {m: count(owner_db, m) for m in (ShopProduct, WhopLink, SiteProject, Approval)}
    assert after == before
    d = client.get(url(world), headers=h).json()
    assert d["totals"]["waiting"] == 8
    by = {a["key"]: a["waiting"] for a in d["agents"]}
    assert by == {"lead": 0, "offer_writer": 3, "page_builder": 3, "checkout_builder": 2}


def test_held_drafts_cant_be_approved(client, world, make_token, owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(url(world, "/run"), headers=h)
    held = next(c for c in mine(owner_db, world) if c.kind == "page_draft")
    from jackson_api.preview import sha

    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{held.id}/approve",
                    json={"hash": sha(held.body)}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"


def test_an_offer_with_a_checkout_link_gets_no_checkout_plan(client, world, make_token,
                                                             owner_db):
    sv(owner_db, world)
    stu = owner_db.scalar(select(Business.id).where(
        Business.tenant_id == world.tenant_a, Business.name == "Steady Trades University"))
    owner_db.add(WhopLink(tenant_id=world.tenant_a, business_id=stu,
                          variant_id="plan_abc", checkout_id="ch_1",
                          purchase_url="https://whop.com/checkout/plan_abc"))
    owner_db.commit()
    h = auth(make_token, world.alice)
    r = client.post(url(world, "/run"), headers=h).json()
    assert r["drafted"] == 6  # sheets and pages only
    assert not [c for c in mine(owner_db, world) if c.kind == "checkout_plan"]
    d = client.get(url(world), headers=h).json()
    assert d["totals"]["checkouts"] == 2  # SU and the Replay Trainer share the business
    su = next(o for o in d["offers"] if o["key"] == "steady-university")
    assert "https://whop.com/checkout/plan_abc" in su["checkout"]


def test_run_without_the_businesses_drafts_nothing(client, world, make_token, owner_db):
    r = client.post(url(world, "/run"), headers=auth(make_token, world.alice)).json()
    assert r["drafted"] == 0
    assert r["missing_businesses"] == ["Steady Trades University", "Steady Ventures"]
    assert mine(owner_db, world) == []


def test_weekly_n8n_check_drafts_nothing_until_the_lead_is_on(client, world, make_token,
                                                              owner_db, keyed):
    sv(owner_db, world)
    ev = {"type": "offers.run", "source": "n8n:offers-run", "event_id": "off-1", "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert mine(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "off-2"})
    assert mine(owner_db, world) == []  # the Lead is on, but no worker is
    client.post(url(world, "/switch/offer_writer"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "off-3"})
    items = mine(owner_db, world)
    assert len(items) == 3 and {c.kind for c in items} == {"offer_copy"}


def test_console_shows_the_offers_team_card(client):
    page = client.get("/console").text
    assert "/console/offersteam.js" in page
    js = client.get("/console/offersteam.js")
    assert js.status_code == 200
    for needed in ("/app/offers/leg", "/app/offers/leg/switch/", "/leg/run"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "offersTeamCard" in client.get("/console/jackson.js").text

"""ADR-248: the Sales team (the Sales leg). Every switch starts off; agents that need a
missing account (Instantly, Retell) or that run through their own n8n workflow can't be
switched on; "Run once now" drafts a lead list, booking follow-ups, call briefs and
payment-link emails into Preview over the existing sales code, once; nothing is sent; the
weekday n8n run does nothing until the Sales Manager is on; keys are shown as set or
missing, never read out."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_make_it_sales import QUOTED, reply
from test_n8n import KEY, biz, post

from jackson_api import n8n_bridge as B
from jackson_api import sales_team as ST
from jackson_api.crm import address_hash
from jackson_api.models import Contact, ContentItem, KnowledgeDoc, Suppression


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/sales/leg{p}"


def mine(owner_db, world):
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like(f"{ST.PREFIX} %"))).all()


def sv(owner_db, world):
    return biz(owner_db, world, "steady-ventures", "Steady Ventures")


def lead(owner_db, world, bid, email, stage="new", company="", notes="", industry="",
         region="", name="Pat Lee", key=None):
    owner_db.add(Contact(tenant_id=world.tenant_a, business_id=bid, name=name,
                         company=company, email=email, industry=industry, region=region,
                         source_type="public_business_listing", source_ref="test list",
                         lawful_basis="legitimate_interest", stage=stage,
                         dedupe_key=key or f"email:{email}", notes=notes))
    owner_db.commit()


def said(days_ago: int, label: str, words: str = "") -> str:
    day = (datetime.now(UTC).date() - timedelta(days=days_ago)).isoformat()
    return f"{day} cold email reply ({label}) [abcdef1234]" + (f": {words}" if words else "")


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           owner_db, monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "secret-whop-value")
    monkeypatch.delenv("INSTANTLY_API_KEY", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in ST.AGENTS]
    assert len(d["agents"]) == 10
    assert not any(a["on"] for a in d["agents"])
    assert d["totals"]["on"] == 0 and d["say"] == []
    co = next(a for a in d["agents"] if a["key"] == "checkout_sender")
    assert {"name": "WHOP_API_KEY", "set": True} in co["keys"]
    lb = next(a for a in d["agents"] if a["key"] == "lead_list_builder")
    assert "INSTANTLY_API_KEY" in lb["keys_missing"]
    assert "secret-whop-value" not in str(d)
    by = {a["key"]: a for a in d["agents"]}
    assert by["callback_caller"]["state"] == "blocked"
    assert by["callback_caller"]["can_switch"] is False
    assert by["cold_emailer"]["state"] == "manual"
    assert by["reply_sorter"]["state"] == "n8n" and by["reply_writer"]["state"] == "n8n"
    assert all(by[k]["state"] == "off" for k in ("lead", "lead_list_builder", "lead_cleaner",
                                                 "call_booker", "call_prep",
                                                 "checkout_sender"))


def test_only_the_owner_switches_and_blocked_agents_cant_be_switched_on(
        client, world, make_token, owner_db):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    for key in ("callback_caller", "cold_emailer", "reply_sorter", "reply_writer", "nobody"):
        r = client.post(url(world, f"/switch/{key}"), json={"on": True},
                        headers=auth(make_token, world.alice))
        assert r.status_code == 422, key
        assert r.json()["detail"]["code"] == "cant_switch"
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["on"] is True
    assert next(a for a in r.json()["board"]["agents"] if a["key"] == "lead")["on"]
    r = client.post(url(world, "/switch/lead"), json={"on": False},
                    headers=auth(make_token, world.alice))
    assert r.json()["on"] is False
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["on"] == 0


def test_run_once_drafts_each_piece_once_and_nothing_goes_out(client, world, make_token,
                                                              owner_db):
    bid = sv(owner_db, world)
    lead(owner_db, world, bid, "al@oneroofing.test", company="One Roofing",
         industry="roofing", region="PA", name="Al One")
    lead(owner_db, world, bid, "bo@twosalon.test", company="Two Salon", industry="salon")
    lead(owner_db, world, bid, "cy@oneroofing.test", company="One Roofing")  # repeat company
    lead(owner_db, world, bid, "not-an-email", company="Bad Email Co", key="name:bad")
    lead(owner_db, world, bid, "di@optedout.test", company="Opted Out LLC")
    owner_db.add(Suppression(tenant_id=world.tenant_a, channel="email",
                             value_hash=address_hash("di@optedout.test"), reason="reply_stop"))
    lead(owner_db, world, bid, "ed@interested.test", stage="replied", company="Ed's Shop",
         name="Ed Park", notes=said(5, "interested", "yes please"))
    lead(owner_db, world, bid, "fay@fresh.test", stage="replied", company="Fresh Co",
         notes=said(0, "interested"))
    lead(owner_db, world, bid, "gil@gee.test", stage="meeting", company="Gee Plumbing",
         name="Gil Gee", notes=said(3, "asked a question", "how long does it take?"))
    lead(owner_db, world, bid, "hal@prop.test", stage="proposal", company="Hal HVAC")
    owner_db.add(KnowledgeDoc(tenant_id=world.tenant_a, business_id=bid, folder="offer",
                              title="Checkout link", body="https://whop.com/checkout/plan_t",
                              written_by="steady"))
    owner_db.commit()
    h = auth(make_token, world.alice)

    r = client.post(url(world, "/run"), headers=h, json={})
    assert r.status_code == 200, r.text
    d = r.json()
    # 3 sequence emails + 1 lead list + 1 follow-up + 1 brief + 1 payment-link email
    assert d["sequence"] == 3 and d["list"]["listed"] == 2
    assert d["nudges"] == 1 and d["briefs"] == 1 and d["checkout"]["drafted"] == 1
    assert d["drafted"] == 7
    again = client.post(url(world, "/run"), headers=h, json={}).json()
    assert again["drafted"] == 0

    items = mine(owner_db, world)
    assert len(items) == 4
    assert all(c.status == "in_review" and c.channel == "email" for c in items)
    assert not any(c.external_post_id for c in items)
    lst = next(c for c in items if c.kind == "lead_list")
    assert (lst.review or {}).get("held") and len(lst.review["contact_ids"]) == 2
    assert "al@oneroofing.test" in lst.body and "bo@twosalon.test" in lst.body
    for out in ("cy@oneroofing.test", "not-an-email", "di@optedout.test"):
        assert out not in lst.body, out
    nudge = next(c for c in items if (c.review or {}).get("agent") == "nudge")
    assert nudge.review["to"] == "ed@interested.test" and "Hi Ed," in nudge.body
    assert "{booking_link}" in nudge.body and "{postal_address}" in nudge.body
    assert "Reply STOP" in nudge.body
    brief = next(c for c in items if c.kind == "call_brief")
    assert (brief.review or {}).get("held") and "Gee Plumbing" in brief.body
    assert "how long does it take?" in brief.body
    pay = next(c for c in items if (c.review or {}).get("agent") == "checkout")
    assert pay.review["to"] == "hal@prop.test"
    assert "https://whop.com/checkout/plan_t" in pay.body and "Reply STOP" in pay.body
    for c in items:
        for bad in ("guarantee", "base44", "win rate"):
            assert bad not in c.body.lower(), (c.title, bad)
    seq = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like("%(ADR-244)"))).all()
    assert len(seq) == 3

    # email drafts can't be posted; held drafts can't even be approved
    no = client.post(f"/tenants/{world.tenant_a}/content/{nudge.id}/post", headers=h, json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    from jackson_api.preview import sha

    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{brief.id}/approve",
                    json={"hash": sha(brief.body)}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"
    # no contact moved: nothing was sent and no deal was marked won
    stages = dict(owner_db.execute(select(Contact.email, Contact.stage).where(
        Contact.tenant_id == world.tenant_a)).all())
    assert stages["hal@prop.test"] == "proposal" and "won" not in stages.values()
    b = client.get(url(world), headers=h).json()
    by = {a["key"]: a for a in b["agents"]}
    assert by["lead_list_builder"]["waiting"] == 1 and by["cold_emailer"]["waiting"] == 3
    assert by["lead_cleaner"]["extra"].startswith("0 ready to list, 1 opted out, 1 bad email")


def test_no_checkout_link_means_no_payment_email(client, world, make_token, owner_db):
    bid = sv(owner_db, world)
    lead(owner_db, world, bid, "hal@prop.test", stage="proposal", company="Hal HVAC")
    d = client.post(url(world, "/run"), headers=auth(make_token, world.alice),
                    json={}).json()
    assert d["checkout"]["drafted"] == 0 and d["checkout"]["problem"]
    assert not any((c.review or {}).get("agent") == "checkout"
                   for c in mine(owner_db, world))


def test_weekday_n8n_run_does_nothing_until_the_manager_is_on(client, world, make_token,
                                                              owner_db, keyed):
    bid = sv(owner_db, world)
    lead(owner_db, world, bid, "al@oneroofing.test", company="One Roofing")
    ev = {"type": "sales.run", "source": "n8n:sales-run", "event_id": "sr-1", "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert "switched off" in r.json()["recorded"]
    assert mine(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "sr-2"})
    assert mine(owner_db, world) == []  # the Manager is on, but no worker is
    client.post(url(world, "/switch/lead_list_builder"), json={"on": True}, headers=h)
    r = post(client, world, {**ev, "event_id": "sr-3"})
    items = mine(owner_db, world)
    assert len(items) == 1 and items[0].kind == "lead_list", r.text
    # the scheduled run only runs the workers that are on: no sequence drafts
    assert owner_db.scalar(select(ContentItem.id).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like("%(ADR-244)"))) is None
    assert "sales.run" in B.EVENTS
    t = B.templates()["sales-run"]
    assert t["meta"]["reaches_people"] is False and t["meta"]["event"] == "sales.run"


def test_real_replies_show_on_the_board(client, world, make_token, owner_db, keyed):
    sv(owner_db, world)
    assert post(client, world, reply("Yes, I'm interested." + QUOTED)).status_code == 200
    assert post(client, world, reply("STOP" + QUOTED, email="amy@shop.test")
                ).status_code == 200
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    by = {a["key"]: a for a in d["agents"]}
    assert by["reply_sorter"]["extra"].startswith("2 replies filed, 1 opted out")
    assert by["reply_writer"]["waiting"] == 1
    assert d["stages"]["replied"] == 1 and d["stages"]["lost"] == 1


def test_the_manager_suggests_a_pause_by_its_rule(client, world, make_token, owner_db):
    bid = sv(owner_db, world)
    for i in range(ST.PAUSE_MIN_REPLIES):
        label = "said STOP (opted out)" if i % 2 else "not interested (opted out)"
        lead(owner_db, world, bid, f"n{i}@no.test", stage="lost", notes=said(1, label))
    h = auth(make_token, world.alice)
    assert client.get(url(world), headers=h).json()["say"] == []  # the Manager is off
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    say = client.get(url(world), headers=h).json()["say"]
    assert any("pause the campaign" in s for s in say)


def test_console_shows_the_sales_team_card(client):
    page = client.get("/console").text
    assert "/console/salesteam.js" in page
    js = client.get("/console/salesteam.js")
    assert js.status_code == 200
    for needed in ("/app/sales/leg", "/app/sales/leg/switch/", "/app/sales/leg/run"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "salesTeamCard" in client.get("/console/jackson.js").text

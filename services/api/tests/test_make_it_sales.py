"""ADR-244: the Make It Command sales team's first piece. A lawful three-email cold sequence
as Preview drafts, and Instantly replies (via n8n) filed by Jackson: STOP and "not
interested" opted out for good, interested leads and questions answered with a draft in
Preview. Nothing is ever sent."""

import json
import re

import pytest
from conftest import auth
from sqlalchemy import select
from test_marketing import sv
from test_n8n import KEY, biz, post

from jackson_api import make_it_sales as M
from jackson_api import n8n_bridge as B
from jackson_api.crm import address_hash
from jackson_api.models import Contact, ContentItem, Event, Suppression


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


QUOTED = ("\n\nOn Tue, Dec 16, 2026 at 9:00 AM Steady wrote:\n> Hi Ray,\n> "
          "Reply STOP and I won't email you again.")


def test_the_sequence_is_lawful_and_claims_nothing():
    assert [e["day"] for e in M.SEQUENCE["emails"]] == [1, 3, 8]
    for e in M.SEQUENCE["emails"]:
        assert M.OPT_OUT in e["body"] and "{postal_address}" in e["body"]
        assert "{booking_link}" in e["body"] and "Make It Command" in e["body"]
        assert not re.search(r"\$|%|\b(revenue|guarantee|clients?)\b", e["body"], re.I)


def test_replies_are_sorted_from_their_own_words():
    cases = {"Yes, I'm interested. When can we talk?" + QUOTED: "interested",
             "STOP" + QUOTED: "stop", "please remove me from your list": "stop",
             "Not interested, thanks" + QUOTED: "not_interested",
             "We're all set with our website.": "not_interested",
             "How much does a site cost?" + QUOTED: "question",
             "Maybe after the holidays": "not_now",
             "I'm out of the office until Jan 3.": "out_of_office",
             "Wrong person, try our office manager": "wrong_person",
             "Thanks" + QUOTED: "other", "": "other"}
    for text, kind in cases.items():
        assert M.classify(text) == kind, text
    # our own quoted opt-out line never reads as the lead saying STOP
    assert M.own_words("Hello" + QUOTED) == "Hello"
    assert M.classify("anything", "lead_unsubscribed") == "stop"
    assert M.classify("", "email_bounced") == "bounced"


def test_drafts_wait_in_preview_and_cannot_be_sent(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/marketing/make-it/prepare"
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 0
    sv(owner_db, world)
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 3
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 0
    rows = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like("%(ADR-244)"))).all()
    assert len(rows) == 3 and all(r.body.startswith("Subject: ") for r in rows)
    no = client.post(f"/tenants/{world.tenant_a}/content/{rows[0].id}/post", headers=h,
                     json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    assert client.post(u, headers=auth(make_token, world.carol), json={}).status_code == 403


def reply(text="", event_type="reply_received", email="ray@ortizroofing.test", ts="t1"):
    return {"type": "sales.reply", "source": "n8n:sales-instantly-replies",
            "event_id": f"{event_type}|{email}|{ts}",
            "data": {"business": "steady-ventures", "event_id": f"{event_type}|{email}|{ts}",
                     "event_type": event_type, "lead_email": email, "first_name": "Ray",
                     "last_name": "Ortiz", "company": "Ortiz Roofing",
                     "campaign_name": "Make It Command test", "timestamp": ts,
                     "reply_subject": "Re: Ortiz Roofing's website", "reply_text": text,
                     "unibox_url": "https://app.instantly.ai/unibox/example"}}


def test_an_interested_reply_is_drafted_once_and_never_sent(client, world, make_token,
                                                            owner_db, keyed):
    biz(owner_db, world, "steady-ventures", "Steady Ventures")
    ev = reply("Yes, I'm interested. Can we talk Thursday?" + QUOTED)
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert r.json()["recorded"] == "Ortiz Roofing: interested; reply drafted in Preview"
    again = post(client, world, ev)  # the same webhook twice
    assert again.status_code == 200 and again.json()["recorded"].startswith("already filed")
    c = owner_db.scalar(select(Contact).where(Contact.tenant_id == world.tenant_a,
                                              Contact.email == "ray@ortizroofing.test"))
    assert c.stage == "replied" and c.lawful_basis == "legitimate_interest"
    assert c.source_type == "public_business_listing" and "interested" in c.notes
    drafts = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like("%reply to%"))).all()
    assert len(drafts) == 1
    d = drafts[0]
    assert d.channel == "email" and d.status == "in_review"
    assert d.body.startswith("Subject: Re: Ortiz Roofing's website\n\nHi Ray,")
    assert "{booking_link}" in d.body and d.review["to"] == "ray@ortizroofing.test"
    no = client.post(f"/tenants/{world.tenant_a}/content/{d.id}/post",
                     headers=auth(make_token, world.alice), json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    ev_ = owner_db.scalar(select(Event).where(Event.tenant_id == world.tenant_a,
                                              Event.type == "sales.reply"))
    assert ev_.payload["kind"] == "interested" and ev_.payload["drafted"] is True


def test_stop_and_not_interested_are_opted_out_for_good(client, world, owner_db, keyed):
    biz(owner_db, world, "steady-ventures", "Steady Ventures")
    assert post(client, world, reply("STOP" + QUOTED)).json()["kind"] == "stop"
    assert post(client, world, reply("No thanks, we're set.", email="amy@shop.test")
                ).json()["kind"] == "not_interested"
    assert post(client, world, reply("", "lead_unsubscribed", email="kim@shop.test")
                ).json()["kind"] == "stop"
    hashes = set(owner_db.scalars(select(Suppression.value_hash).where(
        Suppression.tenant_id == world.tenant_a, Suppression.channel == "email")).all())
    for e in ("ray@ortizroofing.test", "amy@shop.test", "kim@shop.test"):
        assert address_hash(e) in hashes
    lost = owner_db.scalars(select(Contact.stage).where(
        Contact.tenant_id == world.tenant_a)).all()
    assert set(lost) == {"lost"}
    assert owner_db.scalar(select(ContentItem.id).where(
        ContentItem.tenant_id == world.tenant_a)) is None  # no drafts for a no


def test_a_reply_needs_an_email_and_a_known_business(client, world, owner_db, keyed):
    biz(owner_db, world, "steady-ventures", "Steady Ventures")
    assert post(client, world, reply("hi", email="not-an-email")).status_code == 422
    ev = reply("hi")
    ev["data"]["business"] = "nope"
    assert post(client, world, ev).status_code == 422
    assert "sales.reply" in B.EVENTS


def test_the_reply_template_reaches_nobody():
    t = B.templates()["sales-instantly-replies"]
    assert t["meta"]["reaches_people"] is False and t["meta"]["event"] == "sales.reply"
    wf = B.fill(t, hook="https://j.example.test/hooks/n8n/T", cred_id="c1")
    s = json.dumps(wf)
    assert "steady-ventures" in s and "sales.reply" in s and "__" not in s

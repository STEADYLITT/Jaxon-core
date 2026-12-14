"""ADR-235: the wholesaling machine. Seller follow-up touches on a cadence and buyer email
drafts for each BUY, all into Preview; nothing is sent. Made-up leads, people and comps
(test_county_comps' York records): nothing reaches a real site."""

from datetime import date

from sqlalchemy import select
from test_county_comps import fake
from test_re_verdict import _york_lead

from jackson_api import flip_research as fr
from jackson_api import re_dispo, re_hub, re_pipeline, re_skip, re_wholesale
from jackson_api.models import ContentItem


def ev(kind, day, lead="L1"):
    return {"lead_id": lead, "kind": kind, "date": day, "logged": day}


def test_cadence_from_the_logged_outcomes():
    today = date(2026, 11, 10)
    assert re_dispo.plan([], today) is None  # never contacted: the daily run's first letter
    p = re_dispo.plan([ev("sent", "2026-11-01")], today)
    assert p["stage"] == "cold" and p["touch"] == 2 and p["channel"] == "call"
    assert p["due"] == "2026-11-04" and p["overdue"] == 6
    p = re_dispo.plan([ev("sent", "2026-11-01"), ev("sent", "2026-11-04")], today)
    assert p["touch"] == 3 and p["channel"] == "text" and p["due"] == "2026-11-08"
    sent7 = [ev("sent", "2026-01-01")] * len(re_dispo.CADENCE)
    assert re_dispo.plan(sent7, today)["stage"] == "done"
    assert re_dispo.plan([ev("sent", "2026-11-01"), ev("dead", "2026-11-02")], today) is None
    w = re_dispo.plan([ev("sent", "2026-10-01"), ev("replied", "2026-11-01")], today)
    assert w["stage"] == "warm" and w["due"] == "2026-11-08" and w["channel"] == "call"


def test_a_touch_falls_back_to_a_letter_without_consent_or_dnc():
    today = date(2026, 11, 10)
    mail_only = {"id": "c1", "name": "A", "mail": "1 Main St", "phone": "7175550100",
                 "dnc": "unknown", "consent": "none"}
    ch, c, why = re_dispo.channel_for("text", [mail_only], today)
    assert ch == "letter" and c["id"] == "c1" and "consent" in why
    ok = mail_only | {"dnc": "clear", "dnc_checked": "2026-11-01", "consent": "written"}
    assert re_dispo.channel_for("text", [ok], today)[0] == "text"
    assert re_dispo.channel_for("call", [ok], today)[0] == "call"
    assert re_dispo.channel_for("call", [], today)[0] is None


def test_due_touches_become_numbered_drafts_once(owner_db, world):
    db, t = owner_db, world.tenant_a
    re_hub.import_rows(db, t, None, "address,owner\n9 OAK ST YORK PA 17401,A OWNER\n",
                       "probate", "York")
    ld = re_hub.hub(db, t)["leads"][0]
    re_skip.queue(db, t, None, ld["id"])
    re_skip.update(db, t, None, ld["id"], {"contact": {
        "name": "A Owner", "mail": "9 Oak St, York PA 17401",
        "source": "county assessment page (made up)"}})
    re_pipeline.log_outcome(db, t, None, {"lead_id": ld["id"], "kind": "sent",
                                          "channel": "mail", "date": "2026-11-01"})
    f = re_dispo.followups(db, t, date(2026, 11, 10))
    assert len(f["due"]) == 1 and f["due"][0]["touch"] == 2
    assert f["due"][0]["use"] == "letter" and "DNC" in f["due"][0]["why"]
    out = re_dispo.draft_due(db, t, date(2026, 11, 10))
    assert len(out["drafted"]) == 1 and out["drafted"][0]["channel"] == "letter"
    assert "touch 2" in out["drafted"][0]["title"]
    assert re_dispo.draft_due(db, t, date(2026, 11, 10))["drafted"] == []  # not twice
    item = db.scalar(select(ContentItem).where(ContentItem.tenant_id == t,
                                               ContentItem.title == out["drafted"][0]["title"]))
    assert item.status == "in_review"  # a draft for his yes, never sent
    db.rollback()


def test_a_buy_drafts_one_email_per_fitting_buyer(owner_db, world, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    db, t = owner_db, world.tenant_a
    _york_lead(db, world)
    for b in ({"name": "Pat Flipper", "email": "pat@example.com", "counties": "York",
               "max_price": 150000, "opted_in": True},
              {"name": "No Mail", "counties": "York", "opted_in": True},
              {"name": "Dauphin Only", "email": "d@example.com", "counties": "Dauphin",
               "opted_in": True}):
        re_wholesale.save_buyer(db, t, None, b)
    ld = re_hub.hub(db, t)["leads"][0]
    out = re_dispo.blast(db, t, ld["id"])
    terms = out["terms"]
    assert terms["buyer_price"] == round(terms["contract"] + terms["fee"], -2)
    assert terms["contract"] <= 0.7 * terms["arv"] - terms["rehab"] - terms["fee"] + 100
    assert [d["buyer"] for d in out["drafted"]] == ["Pat Flipper"]
    why = {s["buyer"]: s["why"] for s in out["skipped"]}
    assert why["No Mail"] == "no email on file" and "Dauphin" in why["Dauphin Only"]
    assert out["internal_only"] is True
    item = db.scalar(select(ContentItem).where(ContentItem.tenant_id == t,
                                               ContentItem.kind == "deal_blast"))
    assert item.status == "in_review" and item.body.startswith("INTERNAL ONLY")
    assert "To: pat@example.com" in item.body and "ESTIMATE" in item.body
    assert re_dispo.blast(db, t, ld["id"])["drafted"][0]["new"] is False  # not twice
    board = re_dispo.board(db, t)
    d0 = board["deals"][0]  # No Mail fits the box but has no email to send to
    assert d0["buyers_fit"] == 2 and d0["buyers_email"] == 1
    assert board["licensed"] is False
    db.rollback()


def test_buyers_import_from_a_spreadsheet(owner_db, world):
    db, t = owner_db, world.tenant_a
    text = ("Name,Email,County,Max Price,Agreed\n"
            "Pat Flipper,pat@example.com,York;Lancaster,\"$150,000\",yes\n"
            "Cold Lead,cold@example.com,York,90000,\n"
            ",nobody@example.com,York,90000,yes\n")
    out = re_dispo.import_buyers(db, t, None, text)
    assert out["added"] == 1 and out["updated"] == 0 and len(out["skipped"]) == 2
    why = {s["row"]: s["why"] for s in out["skipped"]}
    assert "agreed" in why[3] and "name" in why[4]
    b = re_wholesale.buyers(db, t)[0]
    assert b["counties"] == ["York", "Lancaster"] and b["max_price"] == 150_000
    again = re_dispo.import_buyers(db, t, None, "name,email,max price,agreed\n"
                                   "Pat Flipper,PAT@example.com,175000,y\n")
    assert again["updated"] == 1 and len(re_wholesale.buyers(db, t)) == 1
    assert re_wholesale.buyers(db, t)[0]["max_price"] == 175_000
    db.rollback()

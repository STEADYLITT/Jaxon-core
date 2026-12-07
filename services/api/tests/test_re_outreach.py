"""ADR-194: seller outreach drafts. Letters, texts and call scripts go to Preview only; DNC
and consent from the trace record decide what can be drafted for a person; legal wording
is a bracket flagged for a lawyer; no claims."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console

from jackson_api import re_outreach as ro
from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "194-outreach"
PROBATE = ("Property Address\tOwner Name\tCounty\n"
           "77 Oak Ave, Lancaster 17602\tESTATE OF J DOE\tLancaster\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_every_template_is_clean_and_bracketed():
    t = ro.templates()
    assert len(t["templates"]) == len(ro.TYPES)
    for x in t["templates"]:
        for ch in ("letter", "text", "call"):
            assert not ro.check(x[ch]), (x["type"], ch)
        if x["type"] != "mls":
            assert ro.LAWYER in x["letter"] and "Equal Housing Opportunity" in x["letter"]
            assert "STOP" in x["text"] and "Do-Not-Call" in x["call"]
            assert "may get you more" in x["letter"]
    fc = next(x for x in t["templates"] if x["type"] == "foreclosure")
    assert "housing counselor" in fc["letter"]
    mls = next(x for x in t["templates"] if x["type"] == "mls")
    assert "listing agent" in mls["letter"] and "listing agent" in mls["call"]
    assert ro.check("We pay the HIGHEST PRICE and can stop foreclosure") == [
        "highest price", "stop foreclosure"]


def test_drafts_follow_the_contact_rules(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    lead = client.post(u(world, "/hub/import"), headers=h, json={
        "text": PROBATE, "list_type": "probate"}).json()["hub"]["leads"][0]["id"]
    # a letter to the owner of record needs no contact
    r = client.post(u(world, "/outreach/draft"), headers=h,
                    json={"lead_id": lead, "channel": "letter"})
    assert r.status_code == 200 and r.json()["added"]
    assert "estate notice" in r.json()["body"] and "Dear Property Owner" in r.json()["body"]
    assert not client.post(u(world, "/outreach/draft"), headers=h,
                           json={"lead_id": lead, "channel": "letter"}).json()["added"]
    # texts and calls need a traced contact
    assert client.post(u(world, "/outreach/draft"), headers=h,
                       json={"lead_id": lead, "channel": "text"}).status_code == 422
    client.post(u(world, "/skip/queue"), headers=h, json={"lead_id": lead})
    today = datetime.now(UTC).date().isoformat()
    b = client.put(u(world, f"/skip/{lead}"), headers=h, json={"contact": {
        "id": "ann", "name": "Ann Doe", "role": "executor", "phone": "717-555-0100",
        "mail": "1 Main St, Lancaster PA", "source": "Estate notice"}}).json()
    assert b["queue"][0]["contacts"][0]["allowed"] == {
        "mail": True, "call": False, "text": False,
        "why": ["check the Do-Not-Call lists first (every 31 days)"]}
    no = client.post(u(world, "/outreach/draft"), headers=h,
                     json={"lead_id": lead, "contact_id": "ann", "channel": "call"})
    assert no.status_code == 422 and "Do-Not-Call" in no.text
    client.put(u(world, f"/skip/{lead}"), headers=h, json={"contact": {
        "id": "ann", "name": "Ann Doe", "role": "executor", "phone": "717-555-0100",
        "mail": "1 Main St, Lancaster PA", "source": "Estate notice", "dnc": "clear",
        "dnc_checked": today}})
    call = client.post(u(world, "/outreach/draft"), headers=h,
                       json={"lead_id": lead, "contact_id": "ann", "channel": "call"}).json()
    assert "Hi, is this Ann Doe?" in call["body"]
    assert client.post(u(world, "/outreach/draft"), headers=h, json={
        "lead_id": lead, "contact_id": "ann", "channel": "text"}).status_code == 422
    client.put(u(world, f"/skip/{lead}"), headers=h, json={"contact": {
        "id": "ann", "name": "Ann Doe", "role": "executor", "phone": "717-555-0100",
        "source": "Estate notice", "dnc": "clear", "dnc_checked": today,
        "consent": "written"}})
    txt = client.post(u(world, "/outreach/draft"), headers=h, json={
        "lead_id": lead, "contact_id": "ann", "channel": "text"}).json()
    assert txt["body"].startswith("Hi Ann,") and "STOP" in txt["body"]
    items = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.kind.like("seller_%"))).all()
    assert {i.kind for i in items} == {"seller_letter", "seller_call", "seller_text"}
    assert all(i.status == "in_review" and i.channel == "email" for i in items)
    assert any("To: 717-555-0100" in i.body for i in items)
    assert client.post(u(world, "/outreach/draft"), headers=h, json={
        "lead_id": lead, "channel": "fax"}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.post(u(world, "/outreach/draft"), headers=carol, json={
        "lead_id": lead, "channel": "letter"}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_outreach_on_home(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-import")
        page.select_option("#rehub192 .re-type", "probate")
        page.fill("#rehub192 .re-text", PROBATE)
        page.click("#rehub192 .re-import")
        page.wait_for_selector("#rehub192 .re-best .re-letter")
        page.click("#rehub192 .re-best .re-letter >> nth=0")
        page.wait_for_selector("#rehub192 .re-shown >> text=Dear Property Owner")
        page.wait_for_selector("#rehub192 .re-tpl")
        page.locator("#rehub192 .re-out").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

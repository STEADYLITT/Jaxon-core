"""ADR-185: Steady types his mailing address once and every Steady Ventures email draft
shows it. Nothing is sent; changed drafts lose their approval."""

from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_marketing import sv

from jackson_api.booking import ADDRESS
from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "185-postal-address"
ADDR = "PO Box 123, Springfield, IL 62701"


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/marketing{p}"


def emails(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.channel == "email")).all()


def test_one_address_fills_every_email_draft(client, world, make_token, owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    for p in ("/prepare", "/emails/prepare", "/consult/prepare"):
        client.post(u(world, p), headers=h, json={})
    b = client.get(u(world, "/booking"), headers=h).json()
    assert b["address"] is None and b["address_waiting"] >= 9
    week = client.get(u(world, ""), headers=h).json()["week"]["items"]
    assert any("mailing address" in i["what"] for i in week)
    r = client.put(u(world, "/address"), headers=h, json={"address": " PO Box 123\n"
                                                                      "Springfield, IL 62701 "})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["address"] == ADDR and out["filled"] == b["address_waiting"]
    assert out["waiting"] == 0
    rows = emails(owner_db, world)
    assert not any(ADDRESS.search(c.body) for c in rows)
    assert sum(ADDR in c.body for c in rows) == b["address_waiting"]
    assert not any(c.approved_by for c in rows) and all(c.status != "sent" for c in rows)
    # the booking placeholder is untouched until the link is pasted
    assert any("{booking_link}" in c.body for c in rows)
    week = client.get(u(world, ""), headers=h).json()["week"]["items"]
    assert not any("mailing address" in i["what"] for i in week)
    # a new address replaces the old one; drafts made later get it
    new = "42 Main St, Suite 5, Springfield, IL 62701"
    assert client.put(u(world, "/address"), headers=h, json={"address": new}).json()[
        "filled"] == b["address_waiting"]
    owner_db.execute(ContentItem.__table__.delete().where(
        ContentItem.title.like("%(ADR-181)")))
    owner_db.commit()
    assert client.post(u(world, "/emails/prepare"), headers=h, json={}).json()[
        "drafts_added"] == 6
    rows = emails(owner_db, world)
    assert all(new in c.body and ADDR not in c.body for c in rows if "{postal" not in c.body)
    assert not any(ADDRESS.search(c.body) for c in rows)


@pytest.mark.parametrize("bad", ["", "Springfield", "no digits here at all, ok",
                                 "{postal_address} 12345", "<b>1 Main St, Town</b>",
                                 "1" * 201])
def test_bad_addresses_are_refused(client, world, make_token, owner_db, bad):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.put(u(world, "/address"), headers=h, json={"address": bad})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_an_address"
    assert client.get(u(world, "/booking"), headers=h).json()["address"] is None


def test_viewer_cannot_set_the_address(client, world, make_token):
    r = client.put(u(world, "/address"), headers=auth(make_token, world.carol),
                   json={"address": ADDR})
    assert r.status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_address_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(u(world, "/emails/prepare"), headers=h, json={})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-address-save")
        page.wait_for_selector("text=No mailing address yet: 6 email draft(s) need one")
        page.fill("#kt175 .kt-address", ADDR)
        page.click("#kt175 .kt-address-save")
        page.wait_for_selector("text=6 draft(s) now show your address")
        page.wait_for_selector("text=Address saved. 0 email draft(s) still wait for it.")
        page.locator("#kt175 .kt-address").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        assert errors == [], errors

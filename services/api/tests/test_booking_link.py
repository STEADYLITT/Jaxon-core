"""ADR-184: Steady pastes his booking link once and every Steady Ventures draft gets it.
Nothing is posted; changed drafts lose their approval; held stays held; a prospect's demo
placeholder is never touched."""

from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_marketing import sv

from jackson_api.booking import STEADYS
from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "184-booking-link"
LINK = "https://cal.example.com/steady/15min"


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/marketing{p}"


def drafts(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a)).all()


def test_one_link_fills_every_steady_draft(client, world, make_token, owner_db, monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    for p in ("/prepare", "/tests/prepare", "/posts/prepare", "/emails/prepare",
              "/consult/prepare"):
        assert client.post(u(world, p), headers=h, json={}).status_code == 200
    b = client.get(u(world, "/booking"), headers=h).json()
    assert b["link"] is None and b["waiting"] > 20
    week = client.get(u(world, ""), headers=h).json()["week"]["items"]
    assert any("Paste your booking link" in i["what"] for i in week)
    post = next(c for c in drafts(owner_db, world) if c.title.endswith("(ADR-183)"))
    no = client.post(f"/tenants/{world.tenant_a}/content/{post.id}/post", headers=h, json={})
    assert no.json()["detail"]["code"] == "checkout_placeholder"
    # a prospect's demo keeps its own placeholder
    demo = ContentItem(tenant_id=world.tenant_a, business_id=post.business_id,
                       channel="email", kind="demo", title="Demo for Joe's Plumbing",
                       body="book here: [BOOKING LINK: PLACEHOLDER demo page]", hashtags=[],
                       assets=[], status="in_review", review={"passed": True})
    owner_db.add(demo)
    owner_db.commit()

    r = client.put(u(world, "/booking"), headers=h, json={"url": LINK})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["link"] == LINK and out["filled"] == b["waiting"] and out["waiting"] == 0
    rows = drafts(owner_db, world)
    assert not any(STEADYS.search(c.body or "") for c in rows)
    assert sum(LINK in (c.body or "") for c in rows) == b["waiting"]
    held = [c for c in rows if (c.review or {}).get("held")]
    assert held and all(LINK in c.body for c in held)  # held stays held
    assert next(c for c in rows if c.id == demo.id).body.endswith("[BOOKING LINK: "
                                                                  "PLACEHOLDER demo page]")
    # no longer refused for the placeholder, but still needs Steady's yes in Preview
    no = client.post(f"/tenants/{world.tenant_a}/content/{post.id}/post", headers=h, json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "preview_first"
    assert not any(c.status == "published" for c in rows)
    week = client.get(u(world, ""), headers=h).json()["week"]["items"]
    assert not any("Paste your booking link" in i["what"] for i in week)
    assert LINK in client.get(u(world, "/site.html"), headers=h).text
    assert LINK in client.get(u(world, "/portfolio.html"), headers=h).text


def test_new_link_replaces_old_and_later_drafts_get_it(client, world, make_token, owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(u(world, "/posts/prepare"), headers=h, json={})
    assert client.put(u(world, "/booking"), headers=h, json={"url": LINK}).json()["filled"] == 8
    new = "https://cal.example.com/steady/consult"
    assert client.put(u(world, "/booking"), headers=h, json={"url": new}).json()["filled"] == 8
    r = client.post(u(world, "/emails/prepare"), headers=h, json={}).json()
    assert r["drafts_added"] == 6
    rows = [c for c in drafts(owner_db, world) if c.title.endswith(("(ADR-183)", "(ADR-181)"))]
    assert len(rows) == 14 and all(new in c.body and LINK not in c.body for c in rows)
    got = client.get(u(world, "/booking"), headers=h).json()
    assert got["link"] == new and got["waiting"] == 0


@pytest.mark.parametrize("bad", ["http://cal.example.com/x", "cal.example.com", "",
                                 "https://cal.example.com/a b", "https://localhost",
                                 "https://x.com/[BOOKING LINK]", "javascript:alert(1)"])
def test_bad_links_are_refused(client, world, make_token, owner_db, bad):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.put(u(world, "/booking"), headers=h, json={"url": bad})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "not_a_link"
    assert client.get(u(world, "/booking"), headers=h).json()["link"] is None


def test_viewer_cannot_set_the_link(client, world, make_token):
    r = client.put(u(world, "/booking"), headers=auth(make_token, world.carol),
                   json={"url": LINK})
    assert r.status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_booking_link_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(u(world, "/posts/prepare"), headers=h, json={})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-booking-save")
        page.wait_for_selector("text=Not pasted yet: 8 draft(s) wait for it.")
        page.fill("#kt175 .kt-booking-url", LINK)
        page.click("#kt175 .kt-booking-save")
        page.wait_for_selector("text=8 draft(s) now carry your link")
        page.wait_for_selector("text=Saved. 0 draft(s) still wait for it.")
        page.locator("#kt175 .kt-booking").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        assert errors == [], errors

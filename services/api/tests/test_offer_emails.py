"""ADR-181: cold-email sequences for custom builds and the AI sales coach. Three emails each,
CAN-SPAM opt-out and postal address in every one, no amounts or results; Preview drafts
Jackson can never send."""

import re
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_marketing import sv

from jackson_api.models import ContentItem
from jackson_api.offer_emails import OPT_OUT, SEQUENCES
from jackson_api.offer_tests import OFFERS

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "181-emails"


def test_sequences_are_lawful_and_claim_nothing():
    assert {s["offer"] for s in SEQUENCES} == {o["key"] for o in OFFERS} - {"missed-call"}
    for s in SEQUENCES:
        assert [e["day"] for e in s["emails"]] == [1, 3, 8]
        for e in s["emails"]:
            assert OPT_OUT in e["body"] and "{postal_address}" in e["body"]
            assert "{booking_link}" in e["body"]
            assert not re.search(r"\$|%|\b(revenue|guarantee|clients?)\b", e["body"], re.I)


def test_drafts_wait_in_preview_and_cannot_be_sent(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/marketing/emails/prepare"
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 0
    sv(owner_db, world)
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 6
    assert client.post(u, headers=h, json={}).json()["drafts_added"] == 0
    rows = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like("%(ADR-181)"))).all()
    assert len(rows) == 6 and {r.channel for r in rows} == {"email"}
    assert all(r.body.startswith("Subject: ") for r in rows)
    no = client.post(f"/tenants/{world.tenant_a}/content/{rows[0].id}/post", headers=h,
                     json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    assert client.post(u, headers=auth(make_token, world.carol), json={}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_cold_email_button_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-emails-prepare")
        page.click("#kt175 .kt-emails-prepare")
        page.wait_for_selector("text=6 email drafts in Preview")
        page.locator("#kt175 .kt-emails-prepare").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-kit.png"), full_page=False)
        assert errors == [], errors

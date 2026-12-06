"""ADR-178: the consult kit. A question sheet whose answers feed the proposal (ADR-176),
and three follow-up emails as Preview drafts that Jackson can never send."""

import re
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console
from test_marketing import sv

from jackson_api.consult_kit import FOLLOWUPS, QUESTIONS, consult_md
from jackson_api.models import ContentItem
from jackson_api.proposal import SECTIONS

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "178-consult"


def test_every_question_block_feeds_a_real_proposal_section():
    numbers = {t.split(".")[0] for t, _ in SECTIONS}
    for _title, feeds, qs in QUESTIONS:
        assert feeds.startswith("Proposal ") and qs
        cited = set(re.findall(r"\b\d+\b", feeds.split(":")[0]))
        assert cited and cited <= numbers
    md = consult_md()
    assert md.startswith("# Steady Ventures: 15-minute consult sheet")
    assert "Don't promise a price or a result" in md and "$" not in md


def test_followups_never_name_an_amount():
    for e in FOLLOWUPS:
        assert "$" not in e["body"] and "{postal_address}" in e["body"]
    assert "[PRICE]" in FOLLOWUPS[0]["body"]


def test_followups_wait_in_preview_and_cannot_be_sent(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/marketing/consult"
    assert client.post(f"{u}/prepare", headers=h, json={}).json()["drafts_added"] == 0
    sv(owner_db, world)
    assert client.post(f"{u}/prepare", headers=h, json={}).json()["drafts_added"] == 3
    assert client.post(f"{u}/prepare", headers=h, json={}).json()["drafts_added"] == 0
    rows = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.title.like("%(ADR-178)"))).all()
    assert len(rows) == 3 and {r.channel for r in rows} == {"email"}
    no = client.post(f"/tenants/{world.tenant_a}/content/{rows[0].id}/post", headers=h,
                     json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    assert client.post(f"{u}/prepare", headers=auth(make_token, world.carol),
                       json={}).status_code == 403
    r = client.get(f"{u}.md", headers=h)
    assert r.status_code == 200 and r.text == consult_md()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_consult_buttons_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-consult-prepare")
        with page.expect_download() as d:
            page.click("#kt175 .kt-consult-dl")
        assert "consult sheet" in Path(d.value.path()).read_text()
        page.click("#kt175 .kt-consult-prepare")
        page.wait_for_selector("text=3 email drafts in Preview")
        page.locator("#kt175 .kt-proposal").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-kit.png"), full_page=False)
        assert errors == [], errors

"""ADR-176: the custom-build scope-and-proposal template. Every amount stays [PRICE] for
Steady; client and project names are plain text; it downloads as a draft."""

import re
from datetime import date
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_marketing import sv

from jackson_api.proposal import PRICE, proposal_md

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "176-proposal"


def test_every_amount_is_a_price_placeholder():
    md = proposal_md(today=date(2026, 12, 6))
    assert md.startswith("# Scope and proposal: [PROJECT] for [CLIENT]")
    assert md.count(PRICE) == 5  # four amounts and the note and "2026-12-06" in md
    assert not re.search(r"\$\s?\d", md)  # no amount is ever written by Jackson
    for h in ("What we'll build (in scope)", "Not included (out of scope)", "Timeline",
              "Price", "Changes", "Who owns what", "Next step"):
        assert h in md
    assert "Jackson never charges" in md and "not legal advice" in md


def test_names_are_plain_text_and_price_cannot_be_filled():
    md = proposal_md("Ink & Co\n# <b>x</b>", "Booking [PRICE] site|", date(2026, 1, 1))
    first = md.splitlines()[0]
    assert first == "# Scope and proposal: Booking PRICE site for Ink & Co b x /b"
    assert md.count(PRICE) == 5  # four amounts and the note
    assert proposal_md("   ", "", date(2026, 1, 1)).splitlines()[0].endswith(
        "[PROJECT] for [CLIENT]")


def test_download(client, world, make_token):
    r = client.get(f"/tenants/{world.tenant_a}/app/marketing/proposal.md",
                   params={"client": "Ink & Co", "project": "Booking site"},
                   headers=auth(make_token, world.alice))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.text.startswith("# Scope and proposal: Booking site for Ink & Co")
    assert r.text.count(PRICE) == 5  # four amounts and the note
    assert client.get(f"/tenants/{world.tenant_b}/app/marketing/proposal.md",
                      headers=auth(make_token, world.alice)).status_code in (403, 404)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_proposal_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-proposal-dl")
        page.fill("#kt175 .kt-client", "Ink & Co")
        page.fill("#kt175 .kt-project", "Booking site")
        with page.expect_download() as d:
            page.click("#kt175 .kt-proposal-dl")
        text = Path(d.value.path()).read_text()
        assert text.startswith("# Scope and proposal: Booking site for Ink & Co")
        page.locator("#kt175 .kt-proposal").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-kit.png"), full_page=False)
        assert errors == [], errors

"""ADR-182: objection answers for custom builds and the AI sales coach; no numbers, no
claims, every answer moves toward the consult or a written price."""

import re
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_marketing import sv

from jackson_api.objections import SHEETS, sheet_md

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}


def test_answers_claim_nothing():
    assert [s["offer"] for s in SHEETS] == ["custom-builds", "sales-coach"]
    for s in SHEETS:
        assert len(s["objections"]) == 6
        for o in s["objections"]:
            text = re.sub(r"\b(15|Ten) minutes?\b|15-minute", "", o["you"])
            assert not re.search(r"\$|%|\d|\b(guarantee|revenue|clients)\b", text, re.I)
    md = sheet_md()
    assert md.startswith("# Steady Ventures: objection answers") and md.count('- **"') == 12


def test_download(client, world, make_token):
    r = client.get(f"/tenants/{world.tenant_a}/app/marketing/objections.md",
                   headers=auth(make_token, world.alice))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.text == sheet_md()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_objections_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-objections-dl")
        with page.expect_download() as d:
            page.click("#kt175 .kt-objections-dl")
        assert "objection answers" in Path(d.value.path()).read_text()
        assert errors == [], errors

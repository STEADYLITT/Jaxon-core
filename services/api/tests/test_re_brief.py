"""ADR-196: the Real Estate morning brief. Only what the hub, the deal desk and Steady
entered; $0 until entered; what needs his yes is listed, nothing is added."""

from datetime import date
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import re_brief, re_hub

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "196-re-brief"
SHERIFF = ("12/14/2026, 45 PINE RD, YORK PA 17401, $60,000\n"
           "2026-12-09, 1234 N 15th St, Philadelphia, PA 19121\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_empty_brief_is_all_zero(owner_db, world):
    b = re_brief.brief(owner_db, world.tenant_a, date(2026, 12, 8))
    assert b["leads"] == {"total": 0, "new": 0, "counts": {}}
    assert b["fund"]["total"] == 0 and not b["fund"]["entered"]
    assert b["marketing"]["budget"] == 0 and "$0 until" in b["marketing"]["line"]
    assert b["next"][0].startswith("Import a list")
    assert any("$250k" in n for n in b["next"]) and any("Marketing is $0" in n for n in b["next"])
    assert not any("$50k" in n for n in b["next"])
    assert all(n["cost"] for n in b["needs_yes"]) and not b["licensed"]
    owner_db.rollback()


def test_brief_from_real_rows(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None, SHERIFF, "sheriff", "York")
    b = re_brief.brief(owner_db, world.tenant_a, date(2026, 12, 8))
    assert b["leads"]["total"] == 2 and b["leads"]["counts"] == {"sheriff": 2}
    assert [s["sale_date"] for s in b["sales_this_week"]] == ["2026-12-09", "2026-12-14"]
    assert any(n.startswith("Sheriff sale 2026-12-09") for n in b["next"])
    assert b["best"][0]["needs"] == "type ARV and rehab"
    owner_db.rollback()


def test_route_reads_for_viewers(client, world, make_token):
    carol = auth(make_token, world.carol)
    r = client.get(u(world, "/brief"), headers=carol)
    assert r.status_code == 200 and r.json()["pipeline"]["deals"] == 0


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_brief_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    client.post(u(world, "/hub/import"), headers=h,
                json={"text": SHERIFF, "list_type": "sheriff"})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rebrief196 .re-next li")
        page.wait_for_selector("#rebrief196 .re-fund >> text=$0 everywhere")
        page.locator("#rebrief196").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

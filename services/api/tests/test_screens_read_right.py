"""ADR-230: the screens Steady uses (Home, Real estate, More and everything under it), with
real-estate rows (two York sheriff leads with county comps, two Dauphin leads with none, one
typed address), desktop and phone. No page errors, no failed calls, no sideways scrolling, and
the words make sense: addresses read like addresses, counts add up, nothing contradicts the
BUY cards. Comps are faked: nothing reaches a real site."""

import os
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from test_county_comps import fake
from test_qa_crawl import browse, overflow, rich  # noqa: F401

from jackson_api import flip_research as fr
from jackson_api import re_hub

SHOTS = os.environ.get("NIGHT_SHOTS")


def _ahead(days: int) -> str:
    """A sheriff sale date `days` from today (UTC), so the lead stays an upcoming sale as
    the calendar moves on."""
    return (datetime.now(UTC).date() + timedelta(days=days)).strftime("%m/%d/%Y")


def _leads(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       "sale date,address,judgment\n"
                       f"{_ahead(15)},45 PINE RD YORK PA 17401,61000\n"
                       f"{_ahead(22)},47 PINE RD YORK PA 17401,88000\n", "sheriff", "York")
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       "sale date,address,judgment\n"
                       f"{_ahead(18)},119 E DAUPHIN ST HARRISBURG PA 17102,42000\n"
                       f"{_ahead(18)},1 FRONT ST HARRISBURG PA 17101,50000\n", "sheriff",
                       "Dauphin")
    re_hub.research(owner_db, world.tenant_a, None, client=fake())
    owner_db.commit()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_every_screen_reads_right(client, rich, make_token, owner_db, monkeypatch,  # noqa: F811
                                  where):
    world = rich
    monkeypatch.setattr(fr, "_client", lambda: fake())
    _leads(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/app/re/intake", headers=h,
                json={"address": "45 Pine Road, York, PA 17401", "asking_price": 45000,
                      "sqft": 1400, "scope": "cosmetic"})
    text = {}
    with browse(client, where) as (page, bad):
        page.goto("http://console.test/console#more")
        page.fill("#token", make_token(world.alice))
        page.fill("#tenant", str(world.tenant_a))
        page.click("#go")
        page.wait_for_selector("#dash:not([hidden])")
        for tab, ready in [("start", "#s44-best .s44-buy"), ("re", "#d44-best li"),
                           ("more", "#more223"), ("home", "#tab-home"),
                           ("ideas", "#tab-ideas"), ("ops", "#tab-ops"),
                           ("spend", "#tab-spend"), ("more/ap-h", "#ap-h")]:
            page.evaluate(f"location.hash = '{tab}'")
            page.wait_for_selector(ready, state="attached")
            page.wait_for_timeout(600)
            text[tab] = page.inner_text("#dash")
            assert overflow(page) <= 1, (tab, overflow(page))
            if SHOTS:
                os.makedirs(SHOTS, exist_ok=True)
                page.screenshot(path=f"{SHOTS}/{where}-{tab.replace('/', '-')}.png",
                                full_page=True)
        assert bad == [], bad
    home, re_screen = text["start"], text["re"]
    # 4 sheriff leads + 1 typed address, every one judged, and the counts add up
    assert "5 checked: 3 BUY, 2 MAYBE, 0 PASS." in home
    # sheriff lists shout; the screens don't
    assert "45 PINE RD YORK PA" not in home and "45 PINE RD YORK PA" not in re_screen
    assert "45 Pine Rd, York, PA 17401" in home and "BUY: 45 Pine Rd - ARV $210,000" in home
    assert "119 E Dauphin St, Harrisburg, PA 17102" in re_screen
    # the send box doesn't say 'nothing to send' under two BUY cards
    assert "No deal is ready to send yet." not in home
    assert "Press Send to investor on a BUY above" in home
    # a MAYBE says why in whole sentences
    assert ("Dauphin County doesn't publish sale prices for free; Jackson fills the ARV in "
            "once RentCast (paid) is connected. Rehab:") in re_screen
    # ADR-231: 47 Pine Rd's size isn't on record: sized like its comps, and it says so
    assert "47 Pine Rd - ARV" in re_screen and "size assumed about 1,400 sqft" in re_screen
    # never asks Steady to type the ARV
    assert "type the ARV there" not in re_screen
    # More: nothing is posted yet, so the last first-sale step doesn't claim it is
    assert "the posts are out" not in text["more"]
    assert "Waits for the step above" in text["more"]
    # Ideas: 'this week' (all sales) vs a test's own count say which window they mean
    assert "Since the test started:" in text["ideas"]

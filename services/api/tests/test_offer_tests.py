"""ADR-175: a Wojo-style ad test plan per Steady Ventures offer (missed-call bundle, custom
builds, AI sales coach). Many creatives, small paused tests, kill and scale rules, public
sources. Round 1 goes to Preview as held drafts that can never go out as posts."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_marketing import sv

from jackson_api import offer_tests as ot

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "175-ad-tests"


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/marketing/tests{p}"


def test_three_offers_many_creatives_small_tests_and_sources(client, world, make_token):
    r = client.get(url(world), headers=auth(make_token, world.alice)).json()
    plans = r["plans"]
    assert [p["key"] for p in plans] == ["missed-call", "custom-builds", "sales-coach"]
    assert plans[0]["pilot"] is True and sum(p["pilot"] for p in plans) == 1
    for p in plans:
        assert p["status"] == "draft" and "your yes" in p["needs"]
        assert len(p["creatives"]) == 12  # 4 angles x 3 formats
        assert len({c["id"] for c in p["creatives"]}) == 12
        assert sum(c["round"] == 1 for c in p["creatives"]) == 4
        t = p["test"]
        assert t["budget_usd"] == t["daily_usd"] * t["days"] == 70
        assert "Kill" in t["kill"] and "70%" in t["round_2"] and "yes" in t["scale"]
        assert "booked consult" in t["metric"]
        assert any("wojomedia.com" in s["url"] for s in p["sources"])
        assert all(s["url"].startswith("https://") for s in p["sources"])
        text = " ".join([p["promise"], p["price"]] + [c["hook"] for c in p["creatives"]])
        assert "%" not in text  # no invented results
    assert "[PRICE]" in plans[1]["price"]
    assert "ESTIMATE" in plans[0]["price"] and "ESTIMATE" in plans[2]["price"]
    assert r["counts"] == {"exists": False, "drafts_in_preview": 0, "launched": 0,
                           "spent_usd": 0}


def test_round_one_is_held_in_preview_and_cannot_go_out(client, world, make_token, owner_db,
                                                        monkeypatch):
    monkeypatch.delenv("UPLOADPOST_API_KEY", raising=False)
    h = auth(make_token, world.alice)
    assert client.post(url(world, "/prepare"), headers=h, json={}).json()["drafts_added"] == 0
    sv(owner_db, world)
    r = client.post(url(world, "/prepare"), headers=h, json={}).json()
    assert r["drafts_added"] == 12 and r["counts"]["drafts_in_preview"] == 12
    assert client.post(url(world, "/prepare"), headers=h, json={}).json()["drafts_added"] == 0
    items = client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()["items"]
    mine = [x for x in items if "ADR-175" in (x.get("title") or "")]
    assert len(mine) == 12 and all(x["held"] for x in mine)
    assert all(x["passed"] is False for x in mine)
    no = client.post(f"/tenants/{world.tenant_a}/content/{mine[0]['id']}/post", headers=h,
                     json={})
    assert no.status_code == 409 and no.json()["detail"]["code"] == "held"


def test_plan_downloads_as_a_draft(client, world, make_token):
    r = client.get(url(world, ".md"), headers=auth(make_token, world.alice))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.text.startswith("# Steady Ventures: ad test plans (DRAFT for your yes)")
    assert r.text.count("| 12 |") == 3 and "wojomedia.com" in r.text
    assert ot.plan_md() == r.text


def test_viewer_cannot_prepare(client, world, make_token, owner_db):
    sv(owner_db, world)
    r = client.post(url(world, "/prepare"), headers=auth(make_token, world.carol), json={})
    assert r.status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_kit_card_on_home_desktop_and_phone(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-offers li")
        assert page.locator("#kt175 .kt-offers li").count() == 3
        assert "test first" in page.text_content("#kt175 [data-offer='missed-call']")
        assert page.text_content("#kt175 [data-kpi='launched'] .v") == "0"
        page.click("#kt175 .kt-prepare")
        page.wait_for_selector("#kt175 [data-kpi='drafts_in_preview'] .v:text-is('12')")
        page.locator("#kt175").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-home.png"), full_page=False)
        assert errors == [], errors

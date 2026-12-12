"""ADR-214: Steady's target market, south-central PA. Six counties are the default in the
Lead Source Hub, the daily run, the analyzer and the morning brief; every county gets a
source checklist that stays UNVERIFIED until Steady confirms each link; leads rank by
distance to Harrisburg and by price band. Lists still come in by paste or CSV: nothing is
scraped and no lead, comp or price is invented."""

import json
from pathlib import Path
from urllib.parse import urlparse

import pytest
from conftest import auth
from sqlalchemy import text
from test_console_ui import console
from test_flip_research import carto

from jackson_api import flip_research as fr
from jackson_api import re_brief, re_hub, re_market, re_pipeline

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "214-target-market"
SIX = ("Cumberland", "Dauphin", "Perry", "York", "Lancaster", "Franklin")
# fixture rows in a county sheriff-list shape (addresses are made up for the test)
LIST = ("Address,City,Zip,Opening Bid\n"
        "9 Test St,Chambersburg,17201,\"$70,000\"\n"
        "12 Test St,Harrisburg,17101,\"$60,000\"\n"
        "5 Test Ave,Camp Hill,17011,\"$180,000\"\n"
        "3 Test Rd,Pittsburgh,15222,\"$40,000\"\n"
        "7 Test Ln,Somewhere,,\"$50,000\"\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_six_counties_and_their_zips():
    assert re_market.TARGET_COUNTIES == SIX
    assert {c for _, c, _, _ in re_market.ZIPS.values()} == set(SIX)
    hbg = re_market.locate("12 Market St, Harrisburg, PA 17101")
    assert hbg["county"] == "Dauphin" and hbg["from"] == "ZIP 17101"
    assert re_market.miles(hbg["point"], re_market.HBG) < 1
    ch = re_market.locate("9 Main St, Chambersburg, PA 17201")
    assert ch["county"] == "Franklin" and 40 < re_market.miles(ch["point"], re_market.HBG) < 55
    assert re_market.locate("45 Pine Rd, Mechanicsburg PA")["from"] == "town Mechanicsburg"
    assert re_market.locate("17101 Oak Ln, Camp Hill PA 17011")["zip"] == "17011"
    assert re_market.locate("1 Elm St, Pittsburgh PA 15222") is None
    assert re_market.locate("45 Paradise Rd, Pittsburgh PA") is None  # a street isn't a town
    assert re_market.band(120_000)[1] == "under $150k"
    assert re_market.band(None) is None


def test_checklist_every_county_every_source_unverified(client, world, make_token):
    h = auth(make_token, world.carol)  # viewers can read it
    k = client.get(u(world, "/market/sources"), headers=h).json()
    assert [c["county"] for c in k["counties"]] == list(SIX)
    for c in k["counties"]:
        assert [i["key"] for i in c["items"]] == list(re_market.SOURCE_TYPES)
        for i in c["items"]:
            assert i["how"]
            assert i["status"] == ("UNVERIFIED" if i["url"] else "no link found"), i
    assert k["confirmed"] == 0 and k["links"] >= 30
    assert "UNVERIFIED" in k["rule"] and "doesn't scrape" in k["rule"]


def test_links_are_official_pages_only():
    ok = (".gov", ".org", ".us", ".devnetwedge.com")  # the counties' own tax-portal vendor
    for county, src in re_market.SOURCES.items():
        for key, e in src.items():
            if isinstance(e, dict) and e.get("url"):
                host = urlparse(e["url"]).hostname
                assert e["url"].startswith("https://") and host.endswith(ok), (county, key)
                assert "realforeclose" not in host and "bid4assets" not in host


def test_steady_confirms_a_link(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/market/sources/Dauphin/sheriff"), headers=h, json={"ok": True})
    assert r.status_code == 200, r.text
    item = next(i for i in r.json()["counties"][1]["items"] if i["key"] == "sheriff")
    assert item["status"] == "confirmed" and item["confirmed_at"]
    assert r.json()["confirmed"] == 1
    row = owner_db.execute(text("select data from audit_events where action = "
                                "'re.source_confirmed' order by created_at desc limit 1")).scalar()
    det = row if isinstance(row, dict) else json.loads(row)
    assert det == {"county": "Dauphin", "source": "sheriff"}
    r = client.post(u(world, "/market/sources/Dauphin/sheriff"), headers=h, json={"ok": "yes"})
    assert r.json()["confirmed"] == 0  # only a real true confirms
    assert client.post(u(world, "/market/sources/Narnia/sheriff"), headers=h,
                       json={"ok": True}).status_code == 404
    assert client.post(u(world, "/market/sources/Perry/code"), headers=h,
                       json={"ok": True}).status_code == 422  # nothing to confirm
    assert client.post(u(world, "/market/sources/Dauphin/sheriff"),
                       headers=auth(make_token, world.carol),
                       json={"ok": True}).status_code == 403


def test_settings_counties_and_medians(client, world, make_token):
    h = auth(make_token, world.alice)
    s = client.get(u(world, "/market"), headers=h).json()
    assert s["counties"] == list(SIX) and s["default"] is True and s["zip_medians"] == {}
    r = client.put(u(world, "/market"), headers=h, json={
        "zip_medians": {"17101": "95,000"}, "zip_notes": {"17101": "Akeem's MLS, 12 months"}})
    assert r.status_code == 200, r.text
    assert r.json()["zip_medians"]["17101"] == {"median": 95_000,
                                                "note": "Akeem's MLS, 12 months"}
    assert client.put(u(world, "/market"), headers=h, json={
        "zip_medians": {"1710": 1}}).status_code == 422
    assert client.put(u(world, "/market"), headers=h, json={
        "counties": ["Narnia"]}).status_code == 422
    r = client.put(u(world, "/market"), headers=h, json={"counties": ["york county", "Adams"]})
    assert r.json()["counties"] == ["York", "Adams"]
    k = client.get(u(world, "/market/sources"), headers=h).json()
    assert k["counties"][1]["county"] == "Adams" and k["counties"][1]["items"] == []
    assert client.put(u(world, "/market"), headers=auth(make_token, world.carol),
                      json={"counties": ["York"]}).status_code == 403


def test_hub_places_and_ranks_leads(client, world, make_token):
    h = auth(make_token, world.alice)
    o = client.post(u(world, "/hub/import"), headers=h,
                    json={"text": LIST, "list_type": "sheriff"}).json()
    assert o["added"] == 5
    hub = o["hub"]
    by = {ld["address"].split(",")[0]: ld for ld in hub["leads"]}
    assert by["12 Test St"]["county"] == "Dauphin"  # from the ZIP, saved on the lead
    assert by["9 Test St"]["market"]["county"] == "Franklin"
    assert by["3 Test Rd"]["market"]["in_target"] is None  # Pittsburgh: not placed
    assert by["7 Test Ln"]["market"]["miles"] is None
    assert "no ZIP or known town" in by["7 Test Ln"]["market"]["located_from"]
    assert by["5 Test Ave"]["market"]["band"] == "$150k to $250k"
    assert "list price" in by["5 Test Ave"]["market"]["band_basis"]
    assert hub["market"]["by_county"]["Dauphin"] == 1 and hub["market"]["unplaced"] == 2
    d = client.get(u(world, "/hub?sort=distance"), headers=h).json()
    order = [ld["address"].split(",")[0] for ld in d["leads"]]
    assert order[:3] == ["12 Test St", "5 Test Ave", "9 Test St"]  # nearest first
    assert d["sort"] == "distance"
    client.put(u(world, "/market"), headers=h, json={"zip_medians": {"17201": 400_000}})
    b = client.get(u(world, "/hub?sort=band"), headers=h).json()
    order = [ld["address"].split(",")[0] for ld in b["leads"]]
    assert order[:3] == ["12 Test St", "5 Test Ave", "9 Test St"]
    ch = next(ld for ld in b["leads"] if ld["address"].startswith("9 Test St"))
    assert ch["market"]["band"] == "$350k and up"
    assert "neighborhood median $400,000 for ZIP 17201" in ch["market"]["band_basis"]
    assert client.get(u(world, "/hub?sort=nonsense"), headers=h).json()["sort"] == "score"


def test_run_and_brief_follow_the_market(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None, LIST, "sheriff")
    rec = re_pipeline.run(owner_db, world.tenant_a, None)
    first = rec["steps"][0]
    assert "3 of 5 in your target counties (Cumberland, Dauphin, Perry, York, " \
           "Lancaster, Franklin)" in first["did"]
    assert "Other counties stay paste-only" in first["note"]  # ADR-221
    assert "closest to Harrisburg" in rec["steps"][3]["note"]
    b = re_brief.brief(owner_db, world.tenant_a)
    assert b["market"]["counties"] == list(SIX)
    assert [d["address"].split(",")[0] for d in b["market"]["nearest"]] == [
        "12 Test St", "5 Test Ave", "9 Test St"]
    assert any("confirm the county source links" in n for n in b["next"])


def test_empty_tenant_gets_no_invented_leads(owner_db, world):
    re_pipeline.run(owner_db, world.tenant_a, None)
    b = re_brief.brief(owner_db, world.tenant_a)
    assert b["leads"]["total"] == 0 and b["market"]["nearest"] == []
    assert "Cumberland, Dauphin, Perry, York, Lancaster, Franklin" in b["next"][0]


def test_analyzer_defaults_for_the_counties():
    r = fr.research({"address": "12 Market St, Harrisburg, PA 17101"}, carto())
    assert r["pa"]["county"] == "Dauphin" and r["counties"][:6] == SIX
    assert "dauphinpa.devnetwedge.com" in r["pa"]["why"][-1]
    assert r["comps"]["comps"] == []  # no comps outside Philadelphia; none invented
    lan = fr.research({"address": "100 W King St, Lancaster, PA 17603"}, carto())["pa"]
    assert lan["county"] == "Lancaster" and lan["transfer_tax_pct"] == 2.0
    assert "School District of Lancaster" in lan["why"][1] and "township" in lan["why"][1]
    assert "3.201 mills for 2026" in lan["why"][-1]
    cum = fr.research({"address": "5 Test Ave, Camp Hill, PA 17011"}, carto())["pa"]
    assert cum["county"] == "Cumberland" and "split between the school district" in \
        cum["why"][1]
    own = fr.research({"address": "12 Market St, Harrisburg, PA 17101", "annual_tax": 2400,
                       "local_transfer_tax_pct": 2.5}, carto())["pa"]
    assert own["transfer_tax_pct"] == 3.5 and "devnetwedge" not in own["why"][-1]


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_market_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    client.post(u(world, "/hub/import"), headers=h, json={"text": LIST, "list_type": "sheriff"})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-mk-head")
        assert "Dauphin 1" in page.inner_text("#rehub192 .re-mk-head")
        assert "mi to Harrisburg" in page.inner_text("#rehub192 .re-best")
        page.click("#rehub192 .re-more > summary")
        page.select_option("#rehub192 .re-sort", "distance")
        page.wait_for_selector("#rehub192 .re-more[open] .re-all .re-lead")
        first = page.locator("#rehub192 .re-all .re-lead").first.inner_text()
        assert "12 Test St" in first
        page.click("#remarket214 > summary")
        page.click("#remarket214 .re-mk-county[data-county=Dauphin] > summary")
        item = "#remarket214 .re-mk-county[data-county=Dauphin] [data-source=sheriff]"
        assert "UNVERIFIED" in page.inner_text(item)
        page.click(f"{item} .re-mk-confirm")
        page.wait_for_selector("text=Confirmed.")
        assert "confirmed" in page.inner_text(
            "#remarket214 .re-mk-county[data-county=Dauphin] [data-source=sheriff]")
        page.wait_for_selector("#rebrief196 .re-bmk")
        assert "Source links confirmed" in page.inner_text("#rebrief196 .re-bmk")
        page.locator("#remarket214").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

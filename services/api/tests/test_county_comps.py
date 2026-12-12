"""ADR-225: free comps outside Philadelphia. York and Adams publish each parcel's last sale
in open county records; Jackson places the address with the Census Bureau's geocoder, reads
the sales within a mile and turns them into an ARV. Counties that don't publish sale prices
say so. Tests never reach the real sites: every answer here is faked."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
from conftest import auth

from jackson_api import county_comps as cc
from jackson_api import flip_research as fr
from jackson_api import re_hub

NOW = datetime.now(UTC).date()


def ago(days, fmt="%d-%b-%Y"):
    return (NOW - timedelta(days=days)).strftime(fmt).upper()


def geo(county="York", match=True):
    return {"result": {"addressMatches": [{
        "matchedAddress": "45 PINE RD, YORK, PA, 17401",
        "coordinates": {"x": -76.72, "y": 39.96},
        "geographies": {"Counties": [{"BASENAME": county, "STATE": "42"}]}}] if match
        else []}}


YORK = [  # PROPADR, SALEDT, PRICE, RES_LIVING_AREA
    ("45 PINE RD", ago(400), 60000, 1400),          # the subject: its size, not a comp
    ("10 PINE RD", ago(30), 210000, 1400),          # $150/sqft
    ("12 PINE RD", ago(60), 196000, 1400),          # $140/sqft
    ("14 PINE RD", ago(90), 224000, 1400),          # $160/sqft
    ("16 PINE RD", ago(120), 182000, 1400),         # $130/sqft
    ("18 PINE RD", ago(150), 238000, 1400),         # $170/sqft
    ("20 PINE RD", ago(900), 300000, 1400),         # too old
    ("22 PINE RD", ago(20), 250000, None),          # no size: no $ per sqft
    ("24 PINE RD", ago(10), 900000, 6000),          # far bigger than the subject
]
ADAMS = [  # ADDRESS_2, SALE_DATE, SALE_PRICE
    ("1 MAIN ST", ago(30, "%m/%d/%Y"), 200000),
    ("3 MAIN ST", ago(60, "%m/%d/%Y"), 240000),
    ("5 MAIN ST", ago(90, "%m/%d/%Y"), 280000),
    ("7 MAIN ST", ago(800, "%m/%d/%Y"), 150000),  # too old
]


RENTCAST = {"price": 215000, "priceRangeLow": 190000, "priceRangeHigh": 240000,
            "subjectProperty": {"formattedAddress": "12 Oak St, Carlisle, PA 17013",
                                "squareFootage": 1400, "county": "Cumberland"},
            "comparables": [{"formattedAddress": f"{n} Oak St, Carlisle, PA 17013",
                             "price": p, "squareFootage": 1400, "status": "Inactive",
                             "removedDate": f"{ago(40, '%Y-%m-%d')}T00:00:00.000Z",
                             "distance": 0.2}
                            for n, p in ((2, 196000), (4, 210000), (6, 224000), (8, 182000),
                                         (10, 238000))]}


def fake(geo_body=None, york=YORK, adams=ADAMS, seen=None, county_status=200):
    def h(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if seen is not None:
            seen.append(url)
        if "geocoding.geo.census.gov" in url:
            return httpx.Response(200, json=geo_body or geo())
        if county_status != 200:
            return httpx.Response(county_status)
        if "ycpc.org" in url:
            feats = [{"attributes": {"PROPADR": a, "SALEDT": d, "PRICE": p,
                                     "RES_LIVING_AREA": s, "PIDN": f"P{i}"}}
                     for i, (a, d, p, s) in enumerate(york)]
            return httpx.Response(200, json={"features": feats})
        if "adamscountypa.gov" in url:
            feats = [{"attributes": {"ADDRESS_2": a, "SALE_DATE": d, "SALE_PRICE": p,
                                     "Parcel_ID": f"A{i}"}}
                     for i, (a, d, p) in enumerate(adams)]
            return httpx.Response(200, json={"features": feats})
        if "api.rentcast.io" in url:
            assert req.headers.get("X-Api-Key") == "test-key"
            return httpx.Response(200, json=RENTCAST)
        raise AssertionError(f"unexpected call {url}")
    return httpx.Client(transport=httpx.MockTransport(h))


def test_york_gives_comps_an_arv_and_the_rehab_from_county_records():
    seen = []
    r = fr.research({"address": "45 Pine Road, York, PA 17401"}, fake(seen=seen))
    c = r["comps"]
    assert c["source"].startswith("York County Planning Commission")
    assert r["sqft"] == 1400 and c["subject"]["sqft"] == 1400  # filled from the record
    assert [x["address"] for x in c["comps"]] == [
        "10 PINE RD", "12 PINE RD", "14 PINE RD", "16 PINE RD", "18 PINE RD"]
    assert r["arv"]["base"] == 210_000 and r["arv"]["per_sqft"]["base"] == 150
    assert r["arv"]["low"] == 196_000 and r["arv"]["high"] == 224_000
    assert r["rehab"]["base"] == 70_000 and r["prefill"]["arv"] == 210_000
    assert r["mao_70"]["base"]["mao_70"] == round(0.7 * 210_000 - 70_000)
    county_call = parse_qs(urlparse(next(u for u in seen if "ycpc" in u)).query)
    assert "OWNER" not in county_call["outFields"][0]  # no owner names or mail addresses
    assert county_call["inSR"] == ["4326"] and county_call["distance"] == ["1"]


def test_adams_is_found_by_the_geocoder_and_priced_by_sale_prices():
    r = fr.research({"address": "2 Main St, Gettysburg, PA 17325"},
                    fake(geo_body=geo("Adams")))
    assert r["pa"]["county"] == "Adams"  # not in the ZIP table: the geocoder named it
    assert r["comps"]["source"].startswith("Adams County")
    assert len(r["comps"]["comps"]) == 3 and r["comps"]["comps"][0]["sqft"] is None
    assert r["arv"]["base"] == 240_000 and r["arv"]["per_sqft"] is None
    assert "not adjusted for size" in r["arv"]["basis"]
    assert "no living area" in r["comps"]["note"]


def test_few_recent_sales_look_back_24_months():
    york = [YORK[0], ("10 PINE RD", ago(30), 210000, 1400),
            ("12 PINE RD", ago(500), 196000, 1400), ("14 PINE RD", ago(600), 224000, 1400)]
    r = fr.research({"address": "45 Pine Road, York, PA 17401"}, fake(york=york))
    assert len(r["comps"]["comps"]) == 3 and r["comps"]["months"] == 24
    assert "24 months" in r["comps"]["note"] and r["arv"] is not None


def test_failures_say_so_and_never_make_up_a_number():
    r = fr.research({"address": "45 Pine Road, York, PA 17401"},
                    fake(geo_body=geo(match=False)))
    assert r["arv"] is None and "geocoder couldn't place" in r["comps"]["note"]
    r = fr.research({"address": "45 Pine Road, York, PA 17401"}, fake(county_status=503))
    assert r["arv"] is None and "didn't answer" in r["comps"]["note"]
    r = fr.research({"address": "45 Pine Road, York, PA 17401"}, fake(york=YORK[:1]))
    assert r["arv"] is None and "No home sales" in r["comps"]["note"]


def test_counties_without_free_sale_records_call_nothing():
    for addr, county in (("1 Front St, Harrisburg, PA 17101", "Dauphin"),
                         ("1 Main St, Carlisle, PA 17013", "Cumberland"),
                         ("1 Main St, Chambersburg, PA 17201", "Franklin")):
        seen = []
        r = fr.research({"address": addr}, fake(seen=seen))
        assert seen == [] and r["arv"] is None
        assert f"{county} County doesn't publish sale prices" in r["comps"]["note"]
    assert cc.free_counties() == ("York", "Adams")


def test_the_daily_research_fills_york_leads(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       "12/14/2026, 45 PINE RD, YORK PA 17401, $60,000\n", "sheriff", "York")
    assert re_hub.research(owner_db, world.tenant_a, None, client=fake()) == {
        "looked_up": 1, "arv_found": 1}
    ld = re_hub.hub(owner_db, world.tenant_a)["leads"][0]
    assert ld["arv"] == 210_000 and ld["sqft"] == 1400 and ld["rehab"] == 70_000
    assert ld["arv_is"] == "ESTIMATE from 5 public sold comps"
    owner_db.rollback()


def test_the_desk_checks_a_york_address_with_nothing_typed(client, world, make_token,
                                                           monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    h = auth(make_token, world.alice)
    d = client.post(f"/tenants/{world.tenant_a}/app/re/desk/check", headers=h,
                    json={"address": "45 Pine Road, York, PA 17401",
                          "asking_price": 90000}).json()
    assert d["arv"]["base"] == 210_000 and "York County" in d["arv"]["source"]
    assert d["rehab"]["base"] == 70_000 and d["missing"] == []
    assert d["profit"]["base"] is not None and len(d["comps"]) == 5


def test_rentcast_fills_the_other_counties_up_to_the_monthly_limit(client, world, make_token,
                                                                   monkeypatch):
    monkeypatch.setenv("RENTCAST_API_KEY", "test-key")
    monkeypatch.setenv("RENTCAST_MONTHLY_CALLS", "1")
    monkeypatch.setattr(fr, "_client", lambda: fake())
    h = auth(make_token, world.alice)
    body = {"address": "12 Oak St, Carlisle, PA 17013", "asking_price": 90000}
    d = client.post(f"/tenants/{world.tenant_a}/app/re/desk/check", headers=h,
                    json=body).json()
    assert d["arv"]["base"] == 210_000 and "RentCast" in d["arv"]["source"]
    assert d["rehab"]["base"] == 70_000 and d["missing"] == []
    assert "not closed sales" in d["comps_note"]
    d = client.post(f"/tenants/{world.tenant_a}/app/re/desk/check", headers=h,
                    json=body).json()  # the month's one lookup is spent
    assert d["arv"] is None and any("used up" in m for m in d["missing"])
    b = client.get(f"/tenants/{world.tenant_a}/app/re/desk", headers=h).json()
    assert b["comps_source"]["rentcast"]["mode"] == "ready"
    assert b["comps_source"]["rentcast"]["used"] == 1


def test_rentcast_stays_off_without_a_monthly_limit(monkeypatch):
    from jackson_api import rentcast_comps

    monkeypatch.setenv("RENTCAST_API_KEY", "test-key")
    monkeypatch.delenv("RENTCAST_MONTHLY_CALLS", raising=False)
    assert rentcast_comps.status()["mode"] == "needs_limit"
    seen = []
    r = fr.research({"address": "1 Front St, Harrisburg, PA 17101"}, fake(seen=seen),
                    paid=lambda: True)
    assert seen == [] and "doesn't publish sale prices" in r["comps"]["note"]

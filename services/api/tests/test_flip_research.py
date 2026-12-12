"""ADR-190: address first. Jackson proposes ARV only from sold comps it actually found in
free public records (each with its link), a rehab range by scope and a timeline, all
labelled ESTIMATE and editable. No comps found means it says so and leaves ARV blank."""

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip_research as fr

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "190-flip-research"
ADDR = "1234 North 15th Street, Philadelphia, PA 19121"
SUBJECT = {"location": "1234 N 15TH ST", "zip_code": "191212345",
           "total_livable_area": 1200, "parcel_number": "881234500"}
COMPS = [{"location": f"{1200 + i} N 16TH ST", "sale_price": p, "sale_date":
          f"2026-0{i + 1}-15T00:00:00Z", "total_livable_area": 1000, "parcel_number":
          f"88100{i}"} for i, p in enumerate((150000, 180000, 200000, 220000, 250000))]
COMPS.append({"location": "1 N 17TH ST", "sale_price": 1, "sale_date": "2026-03-01",
              "total_livable_area": 1000, "parcel_number": "1"})  # $1 deed: not a comp


def carto(subject=(SUBJECT,), comps=COMPS, seen=None, status=200):
    def h(req: httpx.Request) -> httpx.Response:
        q = parse_qs(urlparse(str(req.url)).query)["q"][0]
        if seen is not None:
            seen.append(q)
        if status != 200:
            return httpx.Response(status)
        rows = list(subject) if "LIMIT 1" in q else list(comps)
        return httpx.Response(200, json={"rows": rows})
    return httpx.Client(transport=httpx.MockTransport(h))


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def test_philly_comps_give_an_arv_range_with_links():
    seen = []
    r = fr.research({"address": ADDR, "scope": "mid"}, carto(seen=seen))
    assert "location = '1234 N 15TH ST'" in seen[0]
    assert "zip_code LIKE '19121%'" in seen[1] and "BETWEEN 900 AND 1500" in seen[1]
    assert r["label"] == "ESTIMATE, verify with Akeem's comps and a contractor bid"
    c = r["comps"]
    assert len(c["comps"]) == 5 and c["subject"]["sqft"] == 1200
    assert c["comps"][0]["link"] == "https://property.phila.gov/?p=881000"
    # $/sqft 150..250: p25 180, median 200, p75 220, times 1200 sqft
    assert r["arv"] == {**r["arv"], "low": 216_000, "base": 240_000, "high": 264_000}
    assert r["rehab"]["base"] == 60_000 and r["rehab"]["low"] == 42_000
    assert r["months"] == {"low": 4, "base": 6, "high": 8}
    assert r["prefill"] == {**r["prefill"], "arv": 240_000, "rehab": 60_000, "months": 6}
    assert r["mao_70"]["base"]["mao_70"] == 108_000
    assert r["mao_70"]["low"]["mao_70"] == round(0.7 * 216_000 - 78_000)
    assert r["cases"] == {}  # no asking price typed yet


def test_cases_and_typed_numbers_win():
    r = fr.research({"address": ADDR, "asking_price": 100000, "rehab": 50000,
                     "selling_pct": 8, "investor_split_pct": 50, "scope": "cosmetic",
                     "per_sqft": {"low": 10, "base": 20, "high": 30}}, carto())
    assert r["rehab"]["base"] == 24_000 and r["rehab"]["per_sqft"]["base"] == 20
    lo, base, hi = (r["cases"][k] for k in ("low", "base", "high"))
    assert base["costs"]["rehab"] == lo["costs"]["rehab"] == 50_000  # typed wins
    assert lo["profit"] < base["profit"] < hi["profit"]
    assert base["months"] == 4 and lo["months"] == 5 and hi["months"] == 3


@pytest.mark.parametrize("client,note", [
    (lambda: carto(comps=[]), "No sales of $20,000+ in ZIP 19121"),
    (lambda: carto(status=500), "didn't answer (HTTPStatusError)"),
    (lambda: carto(comps=COMPS[:2]), "Fewer than 3 comps"),
])
def test_no_comps_means_no_arv(client, note):
    r = fr.research({"address": ADDR}, client())
    assert r["arv"] is None and r["prefill"]["arv"] is None
    assert note in r["comps"]["note"]


def test_a_county_without_free_sale_records_says_so_and_calls_nothing():
    def boom(req):
        raise AssertionError("no lookup where no free source exists")
    r = fr.research({"address": "9 Elm St, Harrisburg, PA 17101", "sqft": 1500},
                    httpx.Client(transport=httpx.MockTransport(boom)))
    assert r["comps"]["comps"] == [] and r["arv"] is None
    assert "Dauphin County doesn't publish sale prices" in r["comps"]["note"]
    assert r["rehab"]["base"] == 75_000 and r["prefill"]["rehab"] == 75_000
    assert r["rehab"]["items"][0]["item"] == "Kitchen"


def test_street_is_normalised_and_quotes_escaped():
    assert fr.opa_street(ADDR) == "1234 N 15TH ST"
    assert fr.opa_street("5 O'Neil Avenue, Phila") == "5 O NEIL AVE"
    seen = []
    fr.research({"address": "5 Smith' OR 1=1, Philadelphia 19104"}, carto(seen=seen))
    assert "'5 SMITH OR 1 1'" in seen[0]


@pytest.mark.parametrize("bad", [{"address": ""}, {"scope": "gut"}, {"sqft": "big"},
                                 {"per_sqft": {"low": 5000}}])
def test_bad_research_input(client, world, make_token, bad):
    r = client.post(u(world, "/research"), headers=auth(make_token, world.alice),
                    json={"address": ADDR, **bad})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_input"


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_lookup_fills_the_form(client, world, make_token, monkeypatch, where):
    monkeypatch.setattr(fr, "_client", lambda: carto())
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-lk-go")
        page.fill("#flip186 .fl-lk-addr", ADDR)
        page.click("#flip186 .fl-lk-go")
        page.wait_for_selector("#flip186 >> text=ESTIMATE, VERIFY WITH AKEEM'S COMPS")
        assert page.input_value("#flip186 input[name=arv]") == "240000"
        assert page.input_value("#flip186 input[name=rehab]") == "60000"
        assert page.input_value("#flip186 input[name=months]") == "6"
        assert page.input_value("#flip186 input[name=address]") == ADDR
        assert page.locator("#flip186 .fl-comps a").count() == 5
        page.fill("#flip186 input[name=asking_price]", "100000")
        page.click("#flip186 .fl-run")
        page.wait_for_selector("#flip186 .fl-result")
        page.locator("#flip186 .fl-lookup").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors


def test_pennsylvania_defaults_are_labelled_and_editable():
    r = fr.research({"address": ADDR, "asking_price": 100000, "annual_tax": 2400}, carto())
    pa = r["pa"]
    assert pa["county"] == "Philadelphia" and pa["transfer_tax_pct"] == 4.578
    assert pa["closing_buy_pct"] == 3.289 and pa["closing_buy"] == 3_289
    assert pa["selling_pct"] == 8.29 and pa["holding_monthly"] == 475
    assert "not data about this house" in pa["label"]
    assert any("City of Philadelphia" in w for w in pa["why"])
    assert r["prefill"]["selling_pct"] == 8.29
    base = r["cases"]["base"]
    assert base["costs"]["closing_buy"] == 3_289 and base["missing"] == [
        "the investor's profit split %"]
    o = fr.research({"address": "9 Elm St, Reading, PA 19601", "county": "Berks",
                     "sqft": 1500}, carto())["pa"]
    assert o["county"] == "Berks" and o["transfer_tax_pct"] == 2.0
    assert o["closing_buy"] is None and "check your municipality" in o["why"][0]
    assert "type the annual tax" in o["why"][3] and o["holding_monthly"] == 275
    own = fr.research({"address": "9 Elm St, Reading, PA", "county": "Berks",
                       "local_transfer_tax_pct": "1.5", "selling_pct": 6}, carto())
    assert own["pa"]["transfer_tax_pct"] == 2.5 and "your rate" in own["pa"]["why"][0]
    pgh = fr.research({"address": "100 Main St, Pittsburgh, PA 15222", "county": "Allegheny"},
                      carto())["pa"]
    assert pgh["transfer_tax_pct"] == 2.0 and "City of Pittsburgh limits" in pgh["why"][1]


def test_bad_county_refused(client, world, make_token):
    r = client.post(u(world, "/research"), headers=auth(make_token, world.alice),
                    json={"address": ADDR, "county": "Narnia"})
    assert r.status_code == 422 and "county" in r.json()["detail"]["message"]

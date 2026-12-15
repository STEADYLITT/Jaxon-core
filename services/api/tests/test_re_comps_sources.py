"""ADR-237: sold comps from a PropStream or Propwire export instead of the MLS, and
RealEstateAPI as an optional feed that stays off until a key exists. Made-up files and
answers; nothing reaches a real site."""

import json
from datetime import date, timedelta

import httpx
from conftest import auth
from test_county_comps import fake
from test_re_verdict import _york_lead

from jackson_api import flip, re_diligence, reapi_feed
from jackson_api import flip_research as fr

TODAY = date(2026, 12, 14)


def d(n, today=TODAY):
    return (today - timedelta(days=n)).strftime("%m/%d/%Y")


def propstream(today=TODAY, sold=5):
    """Columns in PropStream's style: split address, deed sale, MLS status and amount."""
    rows = [f"{10 + 2 * i} Oak St,York,PA,17401,3,1.5,1400,{d(30 + 40 * i, today)},"
            f"\"${200_000 + 5000 * i:,}\",," for i in range(sold)]
    return ("Address,City,State,Zip,Bedrooms,Total Bathrooms,Building Sqft,"
            "Last Sale Recording Date,Last Sale Amount,MLS Status,MLS Amount\n"
            + "\n".join(rows) + "\n"
            f"30 Oak St,York,PA,17401,3,1,1350,{d(60, today)},$1,,\n"          # family deed
            f"32 Oak St,York,PA,17401,3,1,1400,{d(1200, today)},95000,,\n"     # years ago
            f"34 Oak St,York,PA,17401,3,2,1450,{d(900, today)},150000,Active,\"229,900\"\n"
            f"36 Oak St,York,PA,17401,3,2,1400,,,Failed,219000\n")


def test_a_propstream_export_is_read():
    p = re_diligence.parse_comps(propstream(), "propstream")
    c = p["columns"]
    assert c["address"] == "Address" and c["price"] == "Last Sale Amount"
    assert c["date"] == "Last Sale Recording Date" and c["sqft"] == "Building Sqft"
    assert c["baths"] == "Total Bathrooms" and c["status"] == "MLS Status"
    assert p["source"] == "propstream" and p["low_sales"] == 1
    first = p["rows"][0]
    assert first["address"] == "10 Oak St, York, PA 17401" and first["price"] == 200_000
    assert first["status"] == "sold" and first["date"] == (TODAY - timedelta(days=30)).isoformat()
    active = next(r for r in p["rows"] if r["address"].startswith("34 Oak"))
    assert active["price"] == 229_900  # a listing uses its list price, not an old deed
    s = re_diligence.summary(p)
    assert s["counts"] == {"sold": 6, "active": 1, "pending": 0, "other": 1}
    assert s["source_label"] == "your PropStream export"
    recent = re_diligence.recent_sold(p, TODAY)
    assert len(recent) == 5  # the sale from years ago is left out of a deed list
    assert not any(r["address"].startswith("32 Oak") for r in recent)


def test_a_propwire_export_and_odd_names():
    text = ("Property Address,Property City,Property State,Property Zip,Living Square Feet,"
            "Last Sale Date,Last Sale Price,Bedrooms,Bathrooms\n"
            f"5 Elm Ave,York,PA,17403,1200,{d(20)},185000,3,1\n"
            f"7 Elm Ave,York,PA,17403,1250,{d(80)},190000,3,1\n")
    p = re_diligence.parse_comps(text, "propwire")
    assert p["columns"]["sqft"] == "Living Square Feet" and len(p["rows"]) == 2
    assert p["rows"][0]["address"] == "5 Elm Ave, York, PA 17403"
    # names no list has: found by their key words
    q = re_diligence.parse_comps("Situs Address,Sale Amt Price,Sale Dt,Bldg Area SqFt\n"
                                 f"9 Elm Ave York PA,201000,{d(10)},1300\n")
    assert q["rows"][0]["price"] == 201_000 and q["rows"][0]["sqft"] == 1300
    assert q["source"] == "other"
    try:
        re_diligence.parse_comps("Owner Name,Mailing Address\nA,1 Main\n", "propstream")
        raise AssertionError("no price column")
    except flip.Refused:
        pass


def test_a_deed_list_needs_five_sales_to_be_trusted():
    p = re_diligence.parse_comps(propstream(sold=4), "propstream")
    sec = re_diligence._comps_section({"sqft": 1400}, p, TODAY)
    arv = next(i for i in sec["items"] if i["label"].startswith("ARV"))
    assert sec["source"] == "your PropStream export" and arv["confidence"] == "medium"
    assert "renovated" in sec["note"]
    p5 = re_diligence.parse_comps(propstream(sold=5), "propstream")
    sec = re_diligence._comps_section({"sqft": 1400}, p5, TODAY)
    arv = next(i for i in sec["items"] if i["label"].startswith("ARV"))
    assert arv["confidence"] == "high" and arv["value"] == 210_000


def test_realestateapi_is_off_without_a_key(monkeypatch):
    monkeypatch.delenv("REALESTATEAPI_KEY", raising=False)
    assert reapi_feed.status()["mode"] == "off"

    def boom(req):
        raise AssertionError("no call while it's off")
    client = httpx.Client(transport=httpx.MockTransport(boom))
    out = reapi_feed.fetch("45 Pine Rd, York, PA", client)
    assert out["ok"] is False and out["rows"] == []


def test_realestateapi_comps_when_a_key_is_set(monkeypatch):
    monkeypatch.setenv("REALESTATEAPI_KEY", "test-key")
    seen = {}

    def h(req):
        seen["key"] = req.headers.get("x-api-key")
        seen["body"] = json.loads(req.content)
        assert str(req.url) == reapi_feed.URL and req.method == "POST"
        return httpx.Response(200, json={"data": [
            {"address": {"address": "10 Oak St", "city": "York", "state": "PA",
                         "zip": "17401"}, "lastSaleAmount": "205000",
             "lastSaleDate": "2026-11-01", "squareFeet": 1400, "bedrooms": 3},
            {"address": "12 Oak St York PA", "lastSaleAmount": 1},
            {"address": None, "lastSaleAmount": 200000}]})
    out = reapi_feed.fetch("45 Pine Rd, York, PA", httpx.Client(transport=httpx.MockTransport(h)),
                           today=TODAY)
    assert seen["key"] == "test-key" and seen["body"]["radius"] == 0.5
    assert seen["body"]["sale_date_min"] == "2025-12-13"
    assert out["ok"] and len(out["rows"]) == 1
    assert out["rows"][0] == {"address": "10 Oak St, York PA 17401", "status": "sold",
                              "price": 205_000, "date": "2026-11-01", "sqft": 1400,
                              "beds": 3, "baths": None, "dom": None}

    def no(req):
        return httpx.Response(401, json={"error": "bad key"})
    bad = reapi_feed.fetch("x", httpx.Client(transport=httpx.MockTransport(no)))
    assert bad["ok"] is False and "REALESTATEAPI_KEY" in bad["line"]


def test_loading_a_propstream_file_on_a_deal(client, owner_db, world, make_token, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    monkeypatch.delenv("REALESTATEAPI_KEY", raising=False)
    _york_lead(owner_db, world)
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/re"
    lead_id = client.get(u + "/guard", headers=h).json()["deals"][0]["lead_id"]
    o = client.post(f"{u}/deal/{lead_id}/comps/import", headers=h,
                    json={"csv": propstream(date.today()), "source": "propstream"}).json()
    assert o["source"] == "propstream" and o["counts"]["sold"] == 6
    assert o["report"]["sections"][0]["source"] == "your PropStream export"
    assert "PropStream" in (o["report"]["guard"].get("arv_source") or "")
    assert o["report"]["reapi"]["mode"] == "off"
    assert client.post(f"{u}/deal/{lead_id}/comps/import", headers=h,
                       json={"csv": propstream(), "source": "zillow"}).status_code == 422
    # no key: the pull button's route refuses and makes no call
    r = client.post(f"{u}/deal/{lead_id}/comps/pull", headers=h, json={})
    assert r.status_code == 422 and "RealEstateAPI" in r.text
    assert client.post(f"{u}/deal/nope/comps/pull", headers=h, json={}).status_code == 404
    carol = auth(make_token, world.carol)
    assert client.post(f"{u}/deal/{lead_id}/comps/pull", headers=carol,
                       json={}).status_code == 403

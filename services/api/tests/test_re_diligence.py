"""ADR-236: the research report on one deal, an agent's MLS export (CSV) and the Bright MLS
feed that stays off until the broker is licensed. Made-up leads, comps and flood answers;
nothing reaches a real site."""

from datetime import date, timedelta

import httpx
from conftest import auth
from test_county_comps import fake
from test_re_verdict import _york_lead

from jackson_api import flip, mls_feed, re_diligence, re_guard
from jackson_api import flip_research as fr


def csv_rows(today=None):
    d = lambda n: (today or date.today()) - timedelta(days=n)  # noqa: E731
    return ("Full Address,Standard Status,Close Price,List Price,Close Date,Living Area,"
            "Days On Market\n"
            f"10 Pine Rd York PA,Closed,\"210,000\",,{d(30)},1400,21\n"
            f"12 Pine Rd York PA,Closed,196000,,{d(90)},1400,35\n"
            f"14 Pine Rd York PA,Sold,224000,,{d(200)},1400,14\n"
            f"16 Pine Rd York PA,Closed,182000,,{d(300)},1300,60\n"
            "20 Pine Rd York PA,Active,,229000,,1450,5\n"
            "22 Pine Rd York PA,Pending,,215000,,1400,9\n"
            ",Closed,1,,,,\n")


def test_an_mls_export_is_read_whatever_its_column_names():
    p = re_diligence.parse_comps(csv_rows())
    assert p["columns"]["address"] == "Full Address" and p["columns"]["sqft"] == "Living Area"
    assert len(p["rows"]) == 6 and p["dropped"] == 1
    assert p["rows"][0]["price"] == 210_000 and p["rows"][0]["status"] == "closed"
    s = re_diligence.summary(p)
    assert s["counts"] == {"sold": 4, "active": 1, "pending": 1, "other": 0}
    for bad in ("", "name,phone\nA,1\n"):
        try:
            re_diligence.parse_comps(bad)
            raise AssertionError(bad)
        except flip.Refused:
            pass


def test_the_bright_feed_is_off_without_a_license(monkeypatch):
    monkeypatch.delenv("BRIGHT_RESO_URL", raising=False)
    monkeypatch.delenv("BRIGHT_RESO_TOKEN", raising=False)
    assert mls_feed.status()["mode"] == "off" and "data license" in mls_feed.status()["line"]

    def boom(req):
        raise AssertionError("no call while it's off")
    out = mls_feed.fetch("17401", httpx.Client(transport=httpx.MockTransport(boom)))
    assert out["ok"] is False and out["rows"] == []
    q = mls_feed.query("17401", today=date(2026, 12, 14))
    assert "PostalCode eq '17401'" in q["$filter"] and "CloseDate ge 2025-12-" in q["$filter"]
    rows = mls_feed.to_rows({"value": [
        {"UnparsedAddress": "10 Pine Rd", "StandardStatus": "Closed", "ClosePrice": 210000,
         "CloseDate": "2026-11-12T00:00:00Z", "LivingArea": 1400},
        {"UnparsedAddress": "20 Pine Rd", "StandardStatus": "Active", "ListPrice": 229000}]})
    assert rows[0]["status"] == "sold" and rows[0]["date"] == "2026-11-12"
    assert rows[1]["status"] == "active" and rows[1]["price"] == 229_000


def test_flood_zone_from_femas_map():
    def h(req):
        assert "hazards.fema.gov" in str(req.url) and "esriGeometryPoint" in str(req.url)
        return httpx.Response(200, json={"features": [{"attributes": {
            "FLD_ZONE": "AE", "SFHA_TF": "T"}}]})
    out = re_diligence.flood_lookup(39.96, -76.73, httpx.Client(transport=httpx.MockTransport(h)))
    assert out["zone"] == "AE" and out["high_risk"] and "flood insurance" in out["line"]


def test_the_report_and_the_comps_import(client, owner_db, world, make_token, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    _york_lead(owner_db, world)
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/re"
    lead_id = client.get(u + "/guard", headers=h).json()["deals"][0]["lead_id"]
    r = client.get(f"{u}/deal/{lead_id}/report", headers=h).json()
    titles = [s["title"] for s in r["sections"]]
    assert titles[:4] == ["Sold comps", "Competition and market", "Rent (if you keep it)",
                          "Public records"]
    assert "Sheriff sale terms" in titles and "Flood, permits and code" in titles
    for s in r["sections"]:
        for i in s["items"]:
            assert i["confidence"] in ("high", "medium", "low", "none")
            assert i["confidence"] != "none" or i["fill"]  # every gap says how to fill it
    assert "Other liens and mortgages" in r["gaps"] and r["agent_comps"] is None
    assert r["guard"]["decision"] in re_guard.DECISIONS
    assert "never signs in to the MLS" in r["mls_line"]
    assert client.get(f"{u}/deal/nope/report", headers=h).status_code == 404
    # an agent's export: the market section fills in and the ARV comes from it
    o = client.post(f"{u}/deal/{lead_id}/comps/import", headers=h,
                    json={"csv": csv_rows()}).json()
    assert o["rows"] == 6 and o["counts"]["sold"] == 4
    comps, market = o["report"]["sections"][0], o["report"]["sections"][1]
    assert comps["source"] == "the agent's MLS export" and len(comps["rows"]) == 4
    found = {i["label"]: i for i in market["items"]}
    assert found["Homes for sale nearby"]["value"] == 1
    assert found["Homes under contract nearby"]["value"] == 1
    assert found["Median days on market (sold)"]["value"] == 28
    g = o["report"]["guard"]
    assert "MLS export" in (g.get("arv_source") or "")
    assert client.post(f"{u}/deal/{lead_id}/comps/import", headers=h,
                       json={"csv": "x,y\n1,2\n"}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.post(f"{u}/deal/{lead_id}/comps/import", headers=carol,
                       json={"csv": csv_rows()}).status_code == 403


def test_a_real_estate_login_sees_no_money(client, world, make_token):
    from test_real_estate_area import joined

    h, _ = joined(client, world, make_token)
    u = f"/tenants/{world.tenant_a}/app/re"
    assert client.get(u + "/guard", headers=h).status_code == 403
    assert client.put(u + "/guard/settings", headers=h,
                      json={"capital_total": 1}).status_code == 403

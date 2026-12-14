"""ADR-221: the Deal Finder reads the sheriff's public sale list (CountySuite Sheriff pages in
Dauphin, Cumberland and Franklin; York, Lancaster and Perry since ADR-234) into the Lead
Hub, and the investor portal shows which deals are ready to present. Fixture pages only:
every name, address and number here is made up. No real county site is called in tests."""

from datetime import UTC, date, datetime

import httpx
import pytest
from conftest import auth

from jackson_api import flip, re_finder, re_hub, re_pipeline
from jackson_api.models import Tenant

TODAY = date(2026, 12, 11)
DAUPHIN = re_finder.FEEDS["Dauphin"]

PAGE = """<html><body>
<select class="form-control" id="SaleCategory" name="SaleCategory">
<option selected="selected" value="8">Real Estate Sale</option></select>
<select class="form-control" id="SaleId" name="SaleId" onchange="refreshList();">
<option value="58">Thursday, November 12, 2026</option>
<option selected="selected" value="60">Thursday, January 14, 2027</option>
<option value="61">Thursday, March 11, 2027</option>
<option value="70">Thursday, April 15, 2027</option>
</select></body></html>"""


def _row(case, parties, street, town, upi, amount, status, poster):
    return f"""<tr>
<td class="ws-nw">{case}<br>(3)</td>
<td class="ws-w">{parties[0]}<br> vs. <br>{parties[1]}</td>
<td class="ws-w">TEST LAW GROUP<br>555-010-0000</td>
<td class="ws-w">{street}<br>{town}<br>TEST TOWNSHIP<br>UPI#: {upi}</td>
<td class="ta-r">&#x24;{amount}</td>
<td class="ws-w">{status}</td>
<td class="ta-c"><a href="/SaleListing/PropertySales/Poster/{poster}" title="View Handbill">
<span class="sr-only">view handbill</span></a></td></tr>"""


LISTING = f"""<table class="ts-table"><thead><tr><th>Case No.</th><th>Case Participants</th>
<th>Attorney</th><th>Property Address</th><th>Judgment</th><th>Status</th><th></th></tr>
</thead><tbody>
{_row("2026-CV-00001", ("TEST BANK NA", "DOE, JANE Q."), "12 Test St", "Harrisburg, PA 17104",
      "01-001-001", "84,120.55", "Active", 900001)}
{_row("2026-CV-00002", ("TEST MORTGAGE LLC", "ROE, RICHARD"), "9 Sample Ave",
      "Steelton, PA 17113", "02-002-002", "61,000.00", "Postponed<br>(3/11/2027)", 900002)}
{_row("2026-CV-00003", ("TEST CREDIT UNION", "POE, PAT"), "5 Fixture Rd",
      "Hummelstown, PA 17036", "03-003-003", "2,625.86", "Cancelled<br>(12/1/2026)", 900003)}
</tbody></table>"""


def county_site(seen=None, down=(), up=()):
    """Dauphin answers; the counties in `down` fail. York, Lancaster and Perry (ADR-234)
    answer 404 unless named in `up`, so the older tests keep one county's rows."""
    def h(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if seen is not None:
            seen.append(url)
        for name, host in (("york", "yorkcountypa"), ("lancaster", "lancaster.pa"),
                           ("perry", "perry.pa")):
            if host in url and name not in up:
                return httpx.Response(404)
        if "cumberland" in url and "cumberland" in down:
            return httpx.Response(500)
        if "franklin" in url and "franklin" in down:
            raise httpx.ConnectError("down", request=req)
        if url.endswith("PropertySales"):
            return httpx.Response(200, text=PAGE)
        if "SaleListingDetails" in url:
            return httpx.Response(200, text=LISTING if "id=60" in url else "<table></table>")
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(h))


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_reads_the_page_and_keeps_only_what_it_prints():
    sales = re_finder.parse_sales(PAGE)
    assert [(s["id"], s["date"]) for s in sales] == [
        ("58", "2026-11-12"), ("60", "2027-01-14"), ("61", "2027-03-11"), ("70", "2027-04-15")]
    rows = re_finder.parse_listing(LISTING, DAUPHIN)
    assert len(rows) == 3  # the header row is skipped
    r = rows[0]
    assert r == {"case": "2026-CV-00001", "plaintiff": "TEST BANK NA",
                 "defendant": "DOE, JANE Q.", "address": "12 Test St, Harrisburg, PA 17104",
                 "municipality": "TEST TOWNSHIP", "upi": "01-001-001", "judgment": 84120.55,
                 "status": "active", "status_note": "",
                 "handbill": "https://sheriffportal.dauphinc.org/SaleListing/PropertySales/"
                             "Poster/900001"}
    assert rows[1]["status"] == "postponed" and rows[1]["status_note"] == "3/11/2027"
    assert rows[2]["status"] == "cancelled"


def test_finder_fills_the_hub_from_target_counties(owner_db, world):
    seen = []
    rec = re_finder.run(owner_db, world.tenant_a, None, TODAY,
                        county_site(seen, down=("cumberland", "franklin")))
    by = {c["county"]: c for c in rec["counties"]}
    d = by["Dauphin"]
    # only the next two sale dates, and the past one is skipped: 1 page + 2 lists
    assert sum("dauphinc" in x for x in seen) == 3
    assert [s["date"] for s in d["sales"]] == ["2027-01-14", "2027-03-11"]
    assert (d["added"], d["skipped"], d["read"]) == (2, 1, True)
    assert by["Cumberland"]["error"] == "the county site answered 500"
    assert by["Franklin"]["error"] == "the county site didn't answer (ConnectError)"
    for c in ("York", "Lancaster", "Perry"):  # ADR-234: read too (404 in this fixture)
        assert by[c]["error"] == "the county site answered 404"
    assert rec["line"].startswith("2 new sheriff-sale lead(s) from Dauphin; Cumberland:")
    h = re_hub.hub(owner_db, world.tenant_a, TODAY)
    ld = next(x for x in h["leads"] if x["address"].startswith("12 Test St"))
    assert ld["sources"] == ["sheriff"] and ld["county"] == "Dauphin"
    assert ld["owner"] == "DOE, JANE Q." and ld["case"] == "2026-CV-00001"
    assert ld["judgment"] == 84121 and ld["sale_date"] == "2027-01-14"
    assert "UPI 01-001-001" in ld["notes"] and "Poster/900001" in ld["notes"]
    assert not ld.get("price") and not ld.get("arv")  # a judgment is not a price
    moved = next(x for x in h["leads"] if x["address"].startswith("9 Sample Ave"))
    assert moved["sale_date"] == "2027-03-11"  # postponed to the date the page printed
    assert not any(x["address"].startswith("5 Fixture") for x in h["leads"])
    # a second look merges, never duplicates
    again = re_finder.run(owner_db, world.tenant_a, None, TODAY, county_site(down=(
        "cumberland", "franklin")))
    assert again["added"] == 0 and again["merged"] == 2
    assert len(re_finder.runs(owner_db, world.tenant_a)) == 1  # one record a day
    owner_db.rollback()


def test_a_cancelled_sale_already_in_the_hub_is_named(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       'Address\n"5 Fixture Rd, Hummelstown, PA 17036"\n', "sheriff")
    rec = re_finder.run(owner_db, world.tenant_a, None, TODAY, county_site(down=(
        "cumberland", "franklin")))
    off = next(c for c in rec["counties"] if c["county"] == "Dauphin")["now_off"]
    assert [(x["address"], x["status"]) for x in off] == [
        ("5 Fixture Rd, Hummelstown, PA 17036", "cancelled")]
    owner_db.rollback()


def test_global_stop_stops_the_finder(owner_db, world):
    owner_db.get(Tenant, world.tenant_a).stopped_at = datetime.now(UTC)
    owner_db.flush()
    with pytest.raises(re_finder.Stopped):
        re_finder.run(owner_db, world.tenant_a, None, TODAY, county_site())
    owner_db.rollback()


def test_pipeline_runs_the_finder_only_when_automatic(owner_db, world, monkeypatch):
    monkeypatch.setattr(re_hub, "research", lambda *a, **k: {"looked_up": 0, "arv_found": 0})
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY,
                          finder_client=county_site())
    assert rec["steps"][0]["key"] == "ingested"  # off by default: no read
    re_finder.save_settings(owner_db, world.tenant_a, None, {"auto": True})
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY,
                          finder_client=county_site(down=("cumberland", "franklin")))
    assert rec["steps"][0]["key"] == "found"
    assert rec["steps"][0]["did"].startswith("2 new sheriff-sale lead(s) from Dauphin")
    rec = re_pipeline.run(owner_db, world.tenant_a, None, TODAY,
                          finder_client=county_site())
    assert rec["steps"][0]["key"] == "ingested"  # once a day
    with pytest.raises(flip.Refused):  # settings take a real true or false
        re_finder.save_settings(owner_db, world.tenant_a, None, {"auto": "yes"})
    owner_db.rollback()


def test_finder_api_and_lead_to_property_record(client, world, make_token, monkeypatch):
    monkeypatch.setattr(re_finder, "_client", lambda: county_site(down=("cumberland",
                                                                       "franklin")))
    h = auth(make_token, world.alice)
    b = client.get(u(world, "/finder"), headers=h).json()
    assert b["settings"] == {"auto": False} and b["runs"] == []
    reads = [f["county"] for f in b["feeds"] if f["reads"]]
    assert sorted(reads) == ["Cumberland", "Dauphin", "Franklin", "Lancaster", "Perry",
                             "York"]
    r = client.put(u(world, "/finder"), headers=h, json={"auto": True})
    assert r.status_code == 200 and r.json()["settings"]["auto"] is True
    assert client.put(u(world, "/finder"), headers=h, json={"auto": 1}).status_code == 422
    r = client.post(u(world, "/finder/run"), headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["run"]["added"] >= 2 and r.json()["ran_today"]
    hub = client.get(u(world, "/hub"), headers=h).json()
    lead = next(x for x in hub["leads"] if x["address"].startswith("12 Test St"))
    r = client.post(u(world, f"/hub/leads/{lead['id']}/record"), headers=h)
    assert r.status_code == 201, r.text
    prop = r.json()
    assert prop["address"] == lead["address"] and prop["source"] == "lead_hub"
    assert "case 2026-CV-00001" in prop["notes"][0]["text"]
    again = client.post(u(world, f"/hub/leads/{lead['id']}/record"), headers=h).json()
    assert again["id"] == prop["id"]  # same record, not a copy
    hub = client.get(u(world, "/hub"), headers=h).json()
    ld = next(x for x in hub["leads"] if x["id"] == lead["id"])
    assert ld["status"] == "deal" and ld["prop_id"] == prop["id"]
    assert client.post(u(world, "/hub/leads/nope/record"), headers=h).status_code == 404


DEAL = {"address": "12 Test St, Harrisburg, PA 17104", "asking_price": 100_000,
        "arv": 240_000, "rehab": 40_000, "investor_terms": "flat",
        "wf": {"fee": 10_000, "return_pct": 15}}


def test_portal_lists_what_is_ready_to_present(client, world, make_token):
    h = auth(make_token, world.alice)
    f = f"/tenants/{world.tenant_a}/app/flip"
    flat = client.post(f + "/deals", headers=h, json=DEAL).json()["id"]
    split = client.post(f + "/deals", headers=h, json={
        **DEAL, "address": "9 Sample Ave, Steelton, PA 17113",
        "investor_terms": "split", "investor_split_pct": 50}).json()["id"]
    st = client.get(f + "/portal", headers=h).json()
    assert flat in [x["id"] for x in st["ready"]]
    nope = next(x for x in st["not_yet"] if x["id"] == split)
    assert "switch the funding to fixed-return terms" in nope["needs"]
    assert st["shared"] == []  # listing is not sharing: presenting is still his tap
    r = client.put(f + f"/deals/{flat}/portal", headers=h, json={"share": True})
    assert r.status_code == 200, r.text
    assert flat not in [x["id"] for x in r.json()["ready"]]
    assert flat in [x["id"] for x in r.json()["shared"]]


YORK_ROW = """<tr><td class="ws-nw">2026-SU-000999</td>
<td class="ws-w">TEST MORTGAGE LLC<br>vs.<br>DOE, JOHN</td>
<td class="ws-w">TEST LAW GROUP<br>555-010-0000</td>
<td class="ws-w">77 FIXTURE ROAD<br>YORK, PA 17402<br>YORK TOWNSHIP</td>
<td class="ta-r">$99,000.00</td><td class="ws-w">Active</td>
<td class="ta-c"><a href="https://attorneyportal.yorkcountypa.gov/Sheriff.SaleListing/\
PropertySales/Poster/700001" title="View Handbill">view handbill</a></td></tr>"""
LANCASTER_ROW = """<tr><td>CI-26-00001</td><td>TEST BANK<br>vs.<br>ROE, RITA</td>
<td>TEST LAW<br>555-010-0001</td>
<td>8 W MAIN ST<br>REINHOLDS, PA 17569<br>WEST COCALICO TOWNSHIP<br>UPI#: 090-00000-0-0000</td>
<td>$150,000.00</td><td>Active</td>
<td><a href="https://portal.lancaster.pa.countysuite-azuregov.us/sheriff.salelisting/\
PropertySales/Poster/966700">view handbill</a></td></tr>"""


def test_new_counties_read_with_the_same_parser():
    """ADR-234: York, Lancaster and Perry use the same CountySuite table (as printed on
    their portals, Dec 13-14, 2026: full absolute Poster links, UPI#: in Lancaster)."""
    y = re_finder.parse_listing(f"<table>{YORK_ROW}</table>", re_finder.FEEDS["York"])
    assert y[0]["address"] == "77 FIXTURE ROAD, YORK, PA 17402"
    assert y[0]["municipality"] == "YORK TOWNSHIP" and y[0]["judgment"] == 99000.0
    assert y[0]["defendant"] == "DOE, JOHN" and y[0]["status"] == "active"
    assert y[0]["handbill"].startswith("https://attorneyportal.yorkcountypa.gov/")
    la = re_finder.parse_listing(f"<table>{LANCASTER_ROW}</table>",
                                 re_finder.FEEDS["Lancaster"])
    assert la[0]["upi"] == "090-00000-0-0000"
    assert la[0]["address"] == "8 W MAIN ST, REINHOLDS, PA 17569"
    assert la[0]["handbill"].endswith("/Poster/966700")
    for c in ("York", "Lancaster", "Perry"):
        assert re_finder.FEEDS[c].startswith("https://")
    assert "York" not in re_finder.NO_FEED


def test_finder_reads_york_when_its_site_answers(owner_db, world):
    rec = re_finder.run(owner_db, world.tenant_a, None, TODAY,
                        county_site(down=("cumberland", "franklin"), up=("york",)))
    by = {c["county"]: c for c in rec["counties"]}
    assert by["York"]["read"] is True and by["York"]["error"] is None
    owner_db.rollback()

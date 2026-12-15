"""ADR-238: a PropStream or Propwire seller list in the Lead Hub. Each row's own flags
(pre-foreclosure, vacant, absentee, equity, years owned) count as lists, so stacked rows
rise; low equity costs points; phone and email columns are left out. Made-up rows."""

from conftest import auth
from test_re_comps_fix import _ahead

from jackson_api import re_hub

LIST = (
    "Address,City,State,Zip,Owner 1 First Name,Owner 1 Last Name,Mailing Address,"
    "Mailing City,Mailing State,Mailing Zip,Owner Occupied,Vacant,Pre-Foreclosure,"
    "Tax Delinquent,Est. Value,Est. Equity,Est. Remaining Balance of Open Loans,"
    "Last Sale Recording Date,Last Sale Amount,Building Sqft,Lot Size Sqft,Bedrooms,"
    "Total Bathrooms,MLS Status,Phone 1,Email 1\n"
    "12 Oak St,York,PA,17401,JANE,DOE,400 Lake Dr,Miami,FL,33101,No,Yes,Yes,No,"
    "\"$180,000\",\"$120,000\",\"$60,000\",03/02/2005,\"$90,000\",1400,6000,3,1.5,,"
    "717-555-0100,jd@example.com\n"
    "14 Oak St,York,PA,17401,BOB,ROE,14 Oak St,York,PA,17401,Yes,No,Yes,No,"
    "\"$150,000\",\"$15,000\",\"$135,000\",06/01/2022,\"$140,000\",1200,5000,3,1,,,\n"
    "16 Oak St,York,PA,17401,ANN,LEE,16 Oak St,York,PA,17401,Yes,No,No,No,"
    "\"$200,000\",\"$200,000\",$0,01/01/1990,\"$40,000\",1500,7000,3,2,Expired,,\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_a_seller_list_row_keeps_its_flags_and_equity():
    a, b, c = re_hub.parse_rows(LIST)
    assert a["address"] == "12 Oak St, York, 17401" and a["owner"] == "JANE DOE"
    assert a["flags"] == ["absentee", "foreclosure", "high_equity", "long_owned", "vacant"]
    assert (a["est_value"], a["est_equity"], a["open_loans"]) == (180_000, 120_000, 60_000)
    assert a["equity_pct"] == 67 and a["sqft"] == 1400 and a["baths"] == 1.5
    assert a["last_sale_date"] == "2005-03-02" and a["last_sale_amount"] == 90_000
    # the last sale is history, not an upcoming sale date or an asking price
    assert "sale_date" not in a and "price" not in a
    assert not any("555" in str(v) or "@" in str(v) for v in a.values())
    assert "mailing" not in a  # used to spot an absentee owner, not kept
    assert b["flags"] == ["foreclosure"] and b["equity_pct"] == 10
    assert c["flags"] == ["expired", "free_clear", "high_equity", "long_owned"]
    assert re_hub.contact_columns(LIST) == ["Phone 1", "Email 1"]


def test_stacked_rows_rise_and_low_equity_sinks():
    s, why = re_hub.score({"sources": ["export", "absentee", "vacant", "foreclosure",
                                       "high_equity"], "sqft": 1400, "equity_pct": 67})
    assert s == 30 + 3 and "stacked on 4 lists" in why
    s2, why2 = re_hub.score({"sources": ["export", "foreclosure"], "sqft": 1200,
                             "equity_pct": 10, "est_value": 150_000})
    assert s2 == 15 + 3 - 10
    assert any(w.startswith("low equity (~10%") for w in why2)
    assert any("not an ARV" in w for w in why2)
    assert re_hub.score({"sources": ["export"], "equity_pct": 5})[0] == 0  # never below 0


def test_old_lists_read_as_before():
    rows = re_hub.parse_rows("Property Address,Owner,Sale Date,Case,Judgment,County,Notes\n"
                             "45 PINE RD YORK PA 17401,J DOE,2026-12-14,2026-123,61000,York,"
                             "Sheriff sale\n")
    assert rows == [{"address": "45 PINE RD YORK PA 17401", "judgment": 61_000,
                     "owner": "J DOE", "case": "2026-123", "notes": "Sheriff sale",
                     "county": "York", "sale_date": "2026-12-14"}]


def test_importing_a_seller_list(client, world, make_token):
    h = auth(make_token, world.alice)

    def seller_list_done():
        k = client.get(u(world, "/team"), headers=h).json()["checklist"]
        return {i["key"]: i for g in k["groups"] for i in g["items"]}["sellerlist"]["done"]

    assert seller_list_done() is False
    r = client.post(u(world, "/hub/import"), headers=h,
                    json={"text": LIST, "list_type": "export"})
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["added"] == 3 and o["contacts_left_out"] == ["Phone 1", "Email 1"]
    leads = {ld["address"][:8]: ld for ld in o["hub"]["leads"]}
    best = o["hub"]["best"]
    assert {x["address"][:6] for x in best[:2]} == {"12 Oak", "16 Oak"}
    assert best[0]["score"] == best[1]["score"] == 33
    assert leads["12 Oak S"]["sources"] == ["absentee", "export", "foreclosure",
                                            "high_equity", "long_owned", "vacant"]
    assert leads["14 Oak S"]["score"] == 8
    assert o["hub"]["counts"]["vacant"] == 1 and o["hub"]["counts"]["foreclosure"] == 2
    assert "flags" not in leads["12 Oak S"]
    # the sheriff list names 14 Oak too: it stacks and keeps its equity
    r = client.post(u(world, "/hub/import"), headers=h, json={
        "text": f"Property Address,Sale Date\n14 Oak St York PA 17401,{_ahead(15)}\n",
        "list_type": "sheriff"}).json()
    oak = next(ld for ld in r["hub"]["leads"] if ld["address"].startswith("14 Oak"))
    assert r["merged"] == 1 and "sheriff" in oak["sources"] and oak["equity_pct"] == 10
    keys = [t["key"] for t in r["hub"]["list_types"]]
    assert "export" in keys and "vacant" in keys
    # the morning checklist ticks once a real seller list is in
    assert seller_list_done() is True

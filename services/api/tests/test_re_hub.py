"""ADR-192: the Real Estate Lead Source Hub. Any list by paste or CSV, merged by address,
analyzed when the numbers are there, scored and ranked; county guides point at official
pages only. Nothing is scraped, looked up about a person, called, mailed or bid."""

from datetime import date
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_flip_research import carto

from jackson_api import flip_research as fr
from jackson_api import re_guides, re_hub

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "192-re-hub"
MLS = ("MLS #,Address,City,Zip,List Price,Sqft,Beds,Baths,DOM,Remarks\n"
       "PA1,45 Pine Road,York,17401,\"$120,000\",1400,3,1.5,94,As-is estate sale\n"
       "PA2,9 Elm St,Reading,19601,\"$210,000\",1800,4,2,12,Updated\n")
SHERIFF = ("12/14/2026, 45 PINE RD, YORK PA 17401, $60,000\n"
           "2026-12-09, 1234 N 15th St, Philadelphia, PA 19121\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_keys_match_the_same_house():
    a = re_hub.norm_key("45 Pine Road, York, PA 17401")
    assert a == re_hub.norm_key("45 PINE RD YORK PA 17401") == "45 PINE RD|17401"
    assert re_hub._same(a, re_hub.norm_key("45 Pine Rd"))
    assert not re_hub._same(a, re_hub.norm_key("45 Pine Rd, Lancaster, PA 17602"))
    assert re_hub.parse_date("Dec 14, 2026") == "2026-12-14"
    assert re_hub.parse_date("12/14/26") == "2026-12-14" and re_hub.parse_date("soon") is None


def test_csv_columns_are_read_as_printed():
    rows = re_hub.parse_rows(MLS)
    assert rows[0] == {"address": "45 Pine Road, York, 17401", "price": 120_000, "sqft": 1400,
                       "beds": 3, "baths": 1.5, "dom": 94, "notes": "As-is estate sale"}
    s = re_hub.parse_rows(SHERIFF)
    assert s[0] == {"address": "45 PINE RD, YORK PA 17401", "price": 60_000,
                    "sale_date": "2026-12-14"}
    assert s[1]["sale_date"] == "2026-12-09" and "price" not in s[1]
    tab = re_hub.parse_rows("Property Address\tOwner Name\tUpset Price\n"
                            "77 Oak Ave, Lancaster\tESTATE OF J DOE\t15000\n")
    assert tab == [{"address": "77 Oak Ave, Lancaster", "price": 15_000,
                    "owner": "ESTATE OF J DOE"}]


def test_import_merges_stacks_scores_and_ranks(client, world, make_token):
    h = auth(make_token, world.alice)
    assert client.get(u(world, "/hub"), headers=h).json()["total"] == 0
    r = client.post(u(world, "/hub/import"), headers=h, json={"text": MLS, "list_type": "mls"})
    assert r.status_code == 200, r.text
    assert (r.json()["added"], r.json()["merged"]) == (2, 0)
    r = client.post(u(world, "/hub/import"), headers=h,
                    json={"text": SHERIFF, "list_type": "sheriff", "county": "York"}).json()
    assert (r["added"], r["merged"]) == (1, 1)  # 45 Pine is now on two lists
    hub = r["hub"]
    pine = next(ld for ld in hub["leads"] if ld["address"].startswith("45 Pine"))
    assert pine["sources"] == ["mls", "sheriff"] and pine["price"] == 120_000  # kept
    assert pine["sale_date"] == "2026-12-14" and pine["analysis"] is None
    assert any("distress 19/30" in w for w in pine["why"])
    # Steady types his ARV and rehab: the analyzer runs and the lead moves to the top
    r = client.put(u(world, f"/hub/leads/{pine['id']}"), headers=h,
                   json={"arv": "230,000", "rehab": 40000}).json()
    top = r["best"][0]
    assert top["id"] == pine["id"] and top["arv_is"] == "your estimate"
    assert top["analysis"]["mao_70"] == 121_000 and top["analysis"]["profit"] > 0
    assert top["score"] > r["best"][1]["score"]
    # dismissed leads leave the list
    elm = next(ld for ld in r["leads"] if ld["address"].startswith("9 Elm"))
    r = client.put(u(world, f"/hub/leads/{elm['id']}"), headers=h,
                   json={"status": "dismissed"}).json()
    assert r["dismissed"] == 1 and all(ld["id"] != elm["id"] for ld in r["leads"])
    assert client.put(u(world, f"/hub/leads/{elm['id']}"), headers=h,
                      json={"status": "maybe"}).status_code == 422
    assert client.post(u(world, "/hub/import"), headers=h,
                       json={"text": MLS, "list_type": "zillow"}).status_code == 422


def test_score_rule_parts():
    today = date(2026, 12, 7)
    s, why = re_hub.score({"sources": ["sheriff", "tax", "code"], "sale_date": "2026-12-14",
                           "price": 50000}, today)
    assert s == 30 + 10 + 3 and "sale in 7 day(s)" in why
    s2, _ = re_hub.score({"sources": ["mls"], "sale_date": "2026-12-01"}, today)
    assert s2 == 4


def test_sales_this_week(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None, SHERIFF, "sheriff")
    h = re_hub.hub(owner_db, world.tenant_a, today=date(2026, 12, 8))
    assert [x["sale_date"] for x in h["sales_this_week"]] == ["2026-12-09", "2026-12-14"]
    owner_db.rollback()


def test_research_proposes_arv_only_from_public_comps(owner_db, world, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: carto())
    re_hub.import_rows(owner_db, world.tenant_a, None, SHERIFF, "sheriff")
    out = re_hub.research(owner_db, world.tenant_a, None)
    # Philadelphia and York have free records; the York lookup can't place the address
    # here (the fake answers only Philadelphia's records), so only one ARV is found
    assert out == {"looked_up": 2, "arv_found": 1}
    h = re_hub.hub(owner_db, world.tenant_a)
    ph = next(ld for ld in h["leads"] if "15th" in ld["address"])
    assert ph["arv"] == 240_000 and ph["arv_is"] == "ESTIMATE from 5 public sold comps"
    assert ph["rehab"] == 60_000 and ph["comps"][0]["link"].startswith("https://property")
    york = next(ld for ld in h["leads"] if "PINE" in ld["address"])
    assert york.get("arv") is None and york.get("researched")
    assert "geocoder couldn't place" in york["research_note"]
    assert re_hub.research(owner_db, world.tenant_a, None)["looked_up"] == 0  # once only
    owner_db.rollback()


def test_guides_only_official_pages():
    g = re_guides.guides()
    assert len(g["counties"]) == 17 and "confirm on the page" in g["confirm"]
    for c in g["counties"]:
        assert c["sheriff"]["url"].startswith("https://") and c["sheriff"]["next"]
        for k in ("tax", "wills", "assessment", "recorder", "dockets", "code"):
            if c.get(k):
                assert c[k].startswith("https://"), (c["county"], k)
    philly = g["counties"][0]
    assert "Bid4Assets" in philly["sheriff"]["format"] and "$10,000" in philly["sheriff"]["deposit"]
    assert any("Act 52" in x["what"] for x in g["statewide"])


def test_viewer_reads_but_cannot_import(client, world, make_token):
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/hub"), headers=carol).status_code == 200
    assert client.get(u(world, "/guides"), headers=carol).status_code == 200
    assert client.post(u(world, "/hub/import"), headers=carol,
                       json={"text": MLS, "list_type": "mls"}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_hub_on_home(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-import")
        page.select_option("#rehub192 .re-type", "mls")
        page.fill("#rehub192 .re-text", MLS)
        page.click("#rehub192 .re-import")
        page.wait_for_selector("text=2 new lead(s), 0 merged with leads you had.")
        page.select_option("#rehub192 .re-type", "sheriff")
        page.fill("#rehub192 .re-text", SHERIFF)
        page.click("#rehub192 .re-import")
        page.wait_for_selector("text=1 new lead(s), 1 merged with leads you had.")
        first = page.locator("#rehub192 .re-best .re-lead").first
        first.locator(".re-arv").fill("230000")
        first.locator(".re-rehab").fill("40000")
        first.locator(".re-save").click()
        page.wait_for_selector("#rehub192 .re-an")
        page.click("#rehub192 .re-best .re-lead >> nth=0 >> .re-open")
        assert page.input_value("#flip186 input[name=arv]") == "230000"
        page.wait_for_selector("#rehub192 .re-guides")
        page.locator("#rehub192").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

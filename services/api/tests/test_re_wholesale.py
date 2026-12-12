"""ADR-195: wholesale. Buyers who opted in, matched on their own criteria; the fee math by
the 70% rule with PA defaults; a deal packet that is INTERNAL ONLY until a PA licensee is
recorded (Act 52). Nothing is sent or published."""

from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_console_ui import console

from jackson_api import flip
from jackson_api import re_wholesale as rw
from jackson_api.models import ContentItem

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "195-wholesale"
LIST = ("Address,City,Zip,Price,Sqft,Beds,County\n"
        "45 Pine Road,York,17401,\"$90,000\",1400,3,York\n")


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/re{p}"


def test_fee_math():
    c = rw.calc({"address": "45 Pine Road, York, PA 17401", "county": "York", "arv": 230000,
                 "rehab": 40000, "contract": 90000})
    assert c["buyer_mao_70"] == 121_000 and c["room_under_70"] == 31_000
    assert c["fee"] == 15_500 and c["buyer_price"] == 105_500  # half the room by default
    assert c["double_close"]["you_get"] < c["assignment"]["you_get"]
    assert c["buyer"]["profit"] > 0 and c["flags"] == [] and "ESTIMATE" in c["label"]
    over = rw.calc({"address": "1 A St", "arv": 230000, "rehab": 40000, "contract": 90000,
                    "fee": 40000})
    assert any("over the room" in f for f in over["flags"])
    none = rw.calc({"address": "1 A St", "arv": 150000, "rehab": 40000, "contract": 90000})
    assert none["fee"] == 0 and "No room" in none["flags"][0]
    with pytest.raises(flip.Refused):
        rw.calc({"arv": 1000})


def test_match_by_buyer_criteria():
    deal = {"address": "45 Pine Road, York, PA 17401", "county": "York",
            "buyer_price": 105_500, "rehab": 40_000, "beds": 3}
    bs = [{"id": "a", "name": "Ann", "company": "", "strategy": "flip", "counties": ["York"],
           "zips": [], "max_price": 120000, "max_rehab": 50000, "min_beds": 3},
          {"id": "b", "name": "Bo", "company": "", "strategy": "rental",
           "counties": ["Lancaster"], "zips": [], "max_price": 100000, "max_rehab": None,
           "min_beds": None},
          {"id": "c", "name": "Cy", "company": "", "strategy": "any", "counties": [],
           "zips": ["17401"], "max_price": None, "max_rehab": None, "min_beds": 4}]
    m = rw.match(deal, bs)
    assert [x["name"] for x in m] == ["Ann", "Cy", "Bo"]
    assert m[0]["fits"] and len(m[0]["fit"]) == 4
    assert not m[1]["fits"] and "3 beds under 4" in m[1]["miss"]
    assert "county York not in Lancaster" in m[2]["miss"][0]


def test_buyers_license_gate_and_packet(client, world, make_token, owner_db):
    h = auth(make_token, world.alice)
    lead = client.post(u(world, "/hub/import"), headers=h, json={
        "text": LIST, "list_type": "mls"}).json()["hub"]["leads"][0]
    client.put(u(world, f"/hub/leads/{lead['id']}"), headers=h,
               json={"arv": 230000, "rehab": 40000})
    assert client.post(u(world, "/wholesale/buyers"), headers=h,
                       json={"name": "Ann"}).status_code == 422  # must have opted in
    o = client.post(u(world, "/wholesale/buyers"), headers=h, json={
        "name": "Ann", "counties": "york county", "max_price": "120,000",
        "opted_in": True}).json()
    assert o["buyers"][0]["counties"] == ["York"] and o["buyers"][0]["max_price"] == 120000
    v = client.post(u(world, f"/wholesale/deal/{lead['id']}"), headers=h, json={}).json()
    assert v["calc"]["contract"] == 90000 and v["matches"][0]["fits"]
    assert "INTERNAL ONLY" in v["packet"] and "[ACT 52 BUYER DISCLOSURE" in v["packet"]
    p = client.post(u(world, f"/wholesale/deal/{lead['id']}/packet"), headers=h,
                    json={}).json()
    assert p["added"] and p["internal_only"]
    assert client.put(u(world, "/wholesale/license"), headers=h,
                      json={"licensed": True, "name": "Akeem"}).status_code == 422
    client.put(u(world, "/wholesale/license"), headers=h,
               json={"licensed": True, "name": "Akeem", "license_no": "RS000000",
                     "broker": "[BROKER]"})
    v = client.post(u(world, f"/wholesale/deal/{lead['id']}"), headers=h,
                    json={"fee": 10000}).json()
    assert "Marketed by Akeem, PA license RS000000" in v["packet"]
    assert v["calc"]["buyer_price"] == 100_000
    items = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a, ContentItem.kind == "deal_packet")).all()
    assert len(items) == 1 and items[0].status == "in_review" and items[0].channel == "email"
    bid = o["buyers"][0]["id"]
    assert client.delete(u(world, f"/wholesale/buyers/{bid}"), headers=h).json()["buyers"] == []
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/wholesale"), headers=carol).status_code == 200
    assert client.post(u(world, "/wholesale/buyers"), headers=carol, json={
        "name": "X", "opted_in": True}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_wholesale_on_home(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#rehub192 .re-import")
        page.select_option("#rehub192 .re-type", "mls")
        page.fill("#rehub192 .re-text", LIST)
        page.click("#rehub192 .re-import")
        first = page.locator("#rehub192 .re-best .re-lead").first
        first.locator(".re-arv").fill("230000")
        first.locator(".re-rehab").fill("40000")
        first.locator(".re-save").click()
        page.wait_for_selector("#rehub192 .re-an")
        page.click("#rehub192 .re-bd-add > summary")
        page.fill("#rehub192 .re-b-name", "Ann")
        page.fill("#rehub192 .re-b-counties", "York")
        page.fill("#rehub192 .re-b-max", "120000")
        page.check("#rehub192 .re-b-optin")
        page.click("#rehub192 .re-b-add")
        page.wait_for_selector("#rehub192 .re-buyer >> text=Ann")
        page.click("#rehub192 .re-best .re-lead >> nth=0 >> .re-ws")
        page.wait_for_selector("#rehub192 .re-match.fits >> text=FITS: Ann")
        page.wait_for_selector("#rehub192 .re-packet >> text=INTERNAL ONLY")
        page.click("#rehub192 .re-p-pv")
        page.wait_for_selector("text=INTERNAL ONLY: no licensee yet")
        page.locator("#rehub192 .re-wsale").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

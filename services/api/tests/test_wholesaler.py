"""ADR-211: Jackson is the wholesaler, the investor LLC is buyer #1. Two price views, the
thin-flip flag, the buy box, other buyers, related-party / Act 52 flags, right-to-assign
seller wording and the wholesaler's stages. Fixture numbers only."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import re_mail, re_outreach

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "211-wholesaler"
DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def _deal(client, world, h, **kw):
    r = client.post(u(world, "/deals"), headers=h, json={**DEAL, **kw})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_two_price_views_on_the_fixture(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    w = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()
    ws, by = w["wholesaler"], w["buyer"]
    assert ws["contract_price"] == 100_000 and ws["fee"] == 10_000
    assert ws["spread"] == 100_000 and ws["fee_pct_of_spread"] == 10
    d = client.get(u(world, f"/deals/{did}"), headers=h).json()
    c = d["analysis"]["costs"]
    assert by["all_in"] == 100_000 + 10_000 + 40_000 + c["closing_buy"] + c["holding"] + c[
        "selling"] + c["extra"]
    assert by["profit"] == 240_000 - by["all_in"] - 22_500  # her flat 15% on $150k
    assert by["cash_in"] == 150_000 and by["investor_return_pct"] == 15
    assert not w["thin"]
    # a fee that eats the spread is a thin flip
    big = _deal(client, world, h, wf={"fee": 40_000, "return_pct": 15})
    t = client.get(u(world, f"/deals/{big}/wholesale"), headers=h).json()
    assert t["thin"] and any("40% of the spread" in x for x in t["thin_why"])
    assert client.get(u(world, "/deals/nope/wholesale"), headers=h).status_code == 404


def test_assignment_fee_on_a_non_flat_deal(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h, investor_terms="split", investor_split_pct=50,
                assignment_fee=8_000, wf={})
    w = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()
    assert w["wholesaler"]["fee"] == 8_000
    assert w["wholesaler"]["fee_kind"] == "assignment fee (Akeem wholesales it to another buyer)"
    assert any("goes through Akeem" in x and "Act 52" in x for x in w["flags"])
    assert client.post(u(world, "/deals"), headers=h, json={
        **DEAL, "property_type": "castle"}).status_code == 422


def test_buy_box_and_other_buyers(client, world, make_token):
    h = auth(make_token, world.alice)
    # no county typed and the town isn't in the six-county table: unknown, not a miss
    nc = _deal(client, world, h, address="12 Market St, Somewhere, PA")
    bb0 = {"counties": "York"}
    client.put(u(world, "/buybox"), headers=h, json=bb0)
    w0 = client.get(u(world, f"/deals/{nc}/wholesale"), headers=h).json()["buybox"]
    assert "county not known: type it on the deal" in w0["unknown"] and w0["fits"]
    # ADR-214: a York address gets its county from the town, so it counts as in the box
    yk = _deal(client, world, h)
    w1 = client.get(u(world, f"/deals/{yk}/wholesale"), headers=h).json()["buybox"]
    assert "county York in York" in w1["fit"] and not any("county" in x for x in w1["unknown"])
    client.put(u(world, "/buybox"), headers=h, json={"counties": ""})
    did = _deal(client, world, h, property_type="sfh", county="York County")
    w = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()
    assert w["buybox"]["set_by_steady"]
    assert w["buyer_1"] == "Investor LLC (buyer #1)"
    bb = client.put(u(world, "/buybox"), headers=h, json={
        "counties": "York County, Lancaster", "price_max": "90,000", "min_roi_pct": 5,
        "types": "sfh"}).json()
    assert bb["counties"] == ["York", "Lancaster"] and bb["set_by_steady"]
    w = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()
    assert not w["buybox"]["fits"]
    assert any("contract price $100,000 vs max $90,000" in m for m in w["buybox"]["miss"])
    assert any("county York in" in m for m in w["buybox"]["fit"])
    client.put(u(world, "/buybox"), headers=h, json={"price_max": 120_000})
    assert client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()["buybox"]["fits"]
    assert client.put(u(world, "/buybox"), headers=h,
                      json={"types": "castle"}).status_code == 422
    assert client.put(u(world, "/buybox"), headers=h,
                      json={"arv_min": 300_000, "arv_max": 200_000}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/buybox"), headers=carol, json={}).status_code == 403
    # a deal Steady passes on can go to another cash buyer on the list
    client.post(f"/tenants/{world.tenant_a}/app/re/wholesale/buyers", headers=h, json={
        "name": "Fixture Buyer", "counties": "York", "max_price": 150_000,
        "opted_in": True})
    w = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()
    assert [b["name"] for b in w["other_buyers"] if b["fits"]] == ["Fixture Buyer"]


def test_related_party_and_act52_flags_and_the_split(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    f = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()["flags"]
    assert any(x.startswith("Related party: the buyer is Investor LLC") and "$10,000" in x
               for x in f)
    assert any("RELATED-PARTY DISCLOSURE" in x and "[LAWYER-VERIFY]" in x for x in f)
    assert "Licensing treatment of a per-deal sourcing fee depends on how it is structured; " \
        "confirm with Akeem." in f
    assert not any("Act 52" in x for x in f)  # the assignment note is for other buyers only
    assert "Fee split: NOT AGREED. Only Steady can record it (Money, on the deal)." in f
    client.put(u(world, f"/deals/{did}/money"), headers=h, json={"split_agreed": "yes"})
    f = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()["flags"]
    assert any(x.startswith("Fee split: NOT AGREED") for x in f)  # only a literal yes
    client.put(u(world, f"/deals/{did}/money"), headers=h, json={"split_agreed": True})
    f = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()["flags"]
    assert "Fee split: agreed in writing." in f
    memo = client.get(u(world, f"/deals/{did}/memo.md"), headers=h).text
    assert "## Who receives the fee (related party)" in memo
    assert "RELATED-PARTY DISCLOSURE" in memo and "brokerage" not in memo.lower()
    assert "guarantee her payback" not in memo  # ADR-213: their company pays her payout


def test_seller_wording_says_right_to_assign():
    for kind in ("general", "probate", "tax"):
        letter = re_outreach.letter(kind, "1 Main St, York, PA")
        assert "right to assign" in letter and "own money" not in letter
        assert re_outreach.ASSIGN in letter
        assert "right to assign" in re_outreach.text_msg(kind, "1 Main St")
        call = re_outreach.call_script(kind, "1 Main St")
        assert "right to assign" in call and "own money" not in call
        assert re_outreach.ASSIGN in re_mail.postcard(kind, "1 Main St, York, PA")
    assert re_outreach.ASSIGN in re_outreach.templates()["placeholders"]


def test_wholesaler_stages_lead_to_sold(client, world, make_token):
    h = auth(make_token, world.alice)
    re = f"/tenants/{world.tenant_a}/app/re"
    r = client.post(f"{re}/hub/import", headers=h, json={
        "text": "Address\tPrice\n45 Pine Rd, York, PA 17401\t60000\n", "list_type": "sheriff"})
    assert r.status_code in (200, 201), r.text
    b = client.get(f"{re}/pipeline", headers=h).json()
    keys = [s["key"] for s in b["wholesale_stages"]]
    assert keys == ["lead", "analyzed", "traced", "contacted", "conversation", "offer",
                    "contract", "assigned", "rehab", "sold"]
    assert b["leads"], b
    lead = b["leads"][0]["id"]
    if lead:
        for kind in ("sent", "replied", "contract", "assigned"):
            r = client.post(f"{re}/pipeline/outcome", headers=h,
                            json={"lead_id": lead, "kind": kind, "channel": "mail"})
            assert r.status_code == 201, r.text
        n = {s["key"]: s["n"] for s in client.get(f"{re}/pipeline", headers=h).json()[
            "wholesale_stages"]}
        assert n["contacted"] == n["conversation"] == n["contract"] == n["assigned"] == 1
        assert n["rehab"] == n["sold"] == 0


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_wholesale_panel_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    _deal(client, world, h)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-deal .fl-whs-open")
        page.click("#flip186 .fl-deal .fl-whs-open")
        page.wait_for_selector("#flip186 .fl-whs [data-k=fee]")
        assert page.inner_text("#flip186 .fl-whs [data-k=fee]") == "$10,000"
        assert page.inner_text("#flip186 .fl-whs [data-k=spread]") == "$100,000"
        assert "NOT AGREED" in page.inner_text("#flip186 .fl-whs-flags")
        page.click("#flip186 .fl-buybox summary")
        page.fill("#flip186 .fl-bb-counties", "York")
        page.click("#flip186 .fl-bb-save")
        page.wait_for_selector("text=Buy box saved")
        page.locator("#flip186 .fl-whs").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

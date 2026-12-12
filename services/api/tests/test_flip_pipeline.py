"""ADR-188: the deal pipeline board and the investor fund tracker. Real numbers only: the
fund, her answers, the money committed and the actuals are what Steady entered."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_flip_analyzer import DEAL

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "188-flip-pipeline"


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def test_board_and_fund_from_entries_only(client, world, make_token):
    h = auth(make_token, world.alice)
    b = client.get(u(world, "/board"), headers=h).json()
    assert [c["key"] for c in b["columns"]] == ["found", "analyzing", "offer",
                                                "under_contract", "rehab", "listed", "sold",
                                                "dead"]
    f = b["fund"]
    assert (f["total"], f["committed"], f["deployed"], f["available"], f["returned"]) == (
        0, 0, 0, 0, 0) and f["entered"] is False and "$0 everywhere" in f["line"]
    m = b["marketing"]
    assert (m["budget"], m["spent"], m["remaining"], m["entered"]) == (0, 0, 0, False)
    a = client.post(u(world, "/deals"), headers=h, json=DEAL).json()
    c = client.post(u(world, "/deals"), headers=h,
                    json={**DEAL, "address": "77 Oak Ave, Lancaster, PA"}).json()
    b = client.put(u(world, "/fund"), headers=h, json={"total": "250,000"}).json()
    assert b["fund"]["total"] == 250_000 and b["fund"]["available"] == 250_000
    assert b["counts"]["found"] == 2
    # money can't be committed before her recorded yes
    no = client.put(u(world, f"/deals/{a['id']}/stage"), headers=h,
                    json={"stage": "offer", "committed": 191000})
    assert no.status_code == 422 and "her yes" in no.json()["detail"]["message"]
    b = client.put(u(world, f"/deals/{a['id']}/stage"), headers=h,
                   json={"stage": "offer", "decision": "yes", "committed": 191000}).json()
    assert b["fund"]["committed"] == 191_000 and b["fund"]["available"] == 59_000
    assert b["counts"]["offer"] == 1 and b["counts"]["found"] == 1
    b = client.put(u(world, f"/deals/{c['id']}/stage"), headers=h,
                   json={"stage": "under_contract", "decision": "yes",
                         "committed": 100000}).json()
    assert b["fund"]["over"] is True and "Over-committed" in b["fund"]["line"]
    # deployed and returned also need her yes
    no = client.put(u(world, f"/deals/{c['id']}/stage"), headers=h,
                    json={"decision": "", "committed": "", "deployed": 5000})
    assert no.status_code == 422
    # she said no: nothing is committed
    b = client.put(u(world, f"/deals/{c['id']}/stage"), headers=h,
                   json={"stage": "dead", "decision": "no", "committed": ""}).json()
    assert b["fund"]["committed"] == 191_000 and not b["fund"]["over"]
    b = client.put(u(world, f"/deals/{a['id']}/stage"), headers=h,
                   json={"stage": "rehab", "deployed": 195000}).json()
    f = b["fund"]
    assert f["committed"] == 191_000 and f["deployed"] == 195_000 and f["available"] == 55_000
    assert "$195,000 deployed of $250,000; $55,000 available; $0 returned" in f["line"]
    # sold: her money comes back off the committed total; actuals are shown
    b = client.put(u(world, f"/deals/{a['id']}/stage"), headers=h,
                   json={"stage": "sold", "returned": 214500, "actuals": {"contract_price": 138000,
                                                      "rehab_spent": 45000,
                                                      "sale_price": 245000}}).json()
    sold = b["columns"][6]["deals"][0]
    assert sold["sale_minus_buy_and_rehab"] == 62_000 and sold["decision"] == "yes"
    assert b["fund"]["committed"] == 0 and b["fund"]["available"] == 250_000
    assert b["fund"]["returned"] == 214_500 and sold["returned"] == 214_500
    d = client.get(u(world, f"/deals/{a['id']}"), headers=h).json()
    assert [x["stage"] for x in d["history"]] == ["offer", "rehab", "sold"]
    # editing the numbers keeps the stage and her answer
    d = client.put(u(world, f"/deals/{a['id']}"), headers=h, json=DEAL).json()
    assert d["stage"] == "sold" and d["decision"] == "yes"


def test_marketing_budget_is_a_separate_line(client, world, make_token):
    h = auth(make_token, world.alice)
    b = client.put(u(world, "/marketing"), headers=h, json={"budget": "50,000"}).json()
    assert b["marketing"]["budget"] == 50_000 and b["marketing"]["remaining"] == 50_000
    assert b["fund"]["total"] == 0  # her deal money is untouched
    b = client.post(u(world, "/marketing/spend"), headers=h,
                    json={"amount": "1,500", "what": "Postcards, 19121", "test": "T1"}).json()
    b = client.post(u(world, "/marketing/spend"), headers=h,
                    json={"amount": 500, "what": "Bandit-sign-free door hangers"}).json()
    m = b["marketing"]
    assert m["spent"] == 2_000 and m["remaining"] == 48_000 and len(m["spend"]) == 2
    assert m["spend"][0]["test"] == "T1" and "$2,000 spent of $50,000" in m["line"]
    b = client.delete(u(world, f"/marketing/spend/{m['spend'][1]['id']}"), headers=h).json()
    assert b["marketing"]["spent"] == 1_500
    for bad in ({"amount": "", "what": "x"}, {"amount": 5, "what": ""}, {"amount": "-3"}):
        r = client.post(u(world, "/marketing/spend"), headers=h, json=bad)
        assert r.status_code == 422, bad
    assert client.delete(u(world, "/marketing/spend/nope"), headers=h).status_code == 404
    assert client.put(u(world, "/marketing"), headers=auth(make_token, world.carol),
                      json={"budget": 1}).status_code == 403


def test_bad_moves_and_roles(client, world, make_token):
    h = auth(make_token, world.alice)
    a = client.post(u(world, "/deals"), headers=h, json=DEAL).json()
    for bad in ({"stage": "closed"}, {"decision": "maybe"}, {"actuals": {"sale_price": "x"}}):
        r = client.put(u(world, f"/deals/{a['id']}/stage"), headers=h, json=bad)
        assert r.status_code == 422, bad
    assert client.put(u(world, "/fund"), headers=h, json={"total": ""}).status_code == 422
    assert client.put(u(world, "/deals/nope/stage"), headers=h,
                      json={"stage": "offer"}).status_code == 404
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/board"), headers=carol).status_code == 200
    assert client.put(u(world, "/fund"), headers=carol,
                      json={"total": 1}).status_code == 403
    assert client.put(u(world, f"/deals/{a['id']}/stage"), headers=carol,
                      json={"stage": "offer"}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_board_on_the_card(client, world, make_token, where):
    client.post(u(world, "/deals"), headers=auth(make_token, world.alice), json=DEAL)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-fund-save")
        page.fill("#flip186 .fl-fund-total", "250000")
        page.click("#flip186 .fl-fund-save")
        page.wait_for_selector("text=$0 committed and $0 deployed of $250,000; $250,000 "
                               "available; $0 returned to her.")
        page.select_option("#flip186 .fl-bcard .fl-stage", "offer")
        page.select_option("#flip186 .fl-bcard .fl-decision", "yes")
        page.fill("#flip186 .fl-bcard .fl-committed", "191000")
        page.click("#flip186 .fl-bcard .fl-move")
        page.wait_for_selector("text=$191,000 committed and $0 deployed of $250,000; "
                               "$59,000 available; $0 returned to her.")
        page.fill("#flip186 .fl-mkt-budget", "50000")
        page.click("#flip186 .fl-mkt-save")
        page.wait_for_selector("text=$0 spent of $50,000; $50,000 left.")
        page.fill("#flip186 .fl-spend-amt", "1500")
        page.fill("#flip186 .fl-spend-what", "Postcards to 19121 absentee owners")
        page.click("#flip186 .fl-spend-add")
        page.wait_for_selector("text=$1,500 spent of $50,000; $48,500 left.")
        page.wait_for_selector("#flip186 .fl-col[data-stage=offer] .fl-bcard")
        page.locator("#flip186 .fl-board").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        assert errors == [], errors

"""ADR-212: the fee is the Jackson sourcing service fee, what Steady's service company charges
the investor for using Jackson to find and analyze deals she buys herself. Not a brokerage
commission. Payee, when it is earned and refund-if-no-close are Steady's to enter; the
licensing line is a note, not a gate. Fixture names only: no real investor is hardcoded."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import deal_money, waterfall

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "212-sourcing-fee"
DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}
API = Path(__file__).resolve().parents[1] / "jackson_api"


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def _deal(client, world, h, **kw):
    return client.post(u(world, "/deals"), headers=h, json={**DEAL, **kw}).json()["id"]


def test_defaults_payee_blank_earned_at_purchase_closing(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    m = client.get(u(world, f"/deals/{did}/money"), headers=h).json()
    assert m["settings"]["fee"] == {"payee": "", "earned_when": "purchase_closing",
                                    "refund_policy": "yes", "refund_pct": 100.0,
                                    "no_deal_fee": 0.0}
    assert m["settings"]["investor_entity"] == ""
    s = m["split"]
    assert s["fee_name"] == "Jackson sourcing service fee" and s["payee"] == ""
    assert s["terms"].startswith("Earned and paid at purchase closing (acquisition)")
    assert s["licensing_note"] == waterfall.LICENSING_NOTE
    assert m["draws"][1]["what"].startswith("Jackson sourcing service fee (its own line, at "
                                            "purchase closing")
    assert m["draws"][1]["amount"] == 10_000  # off the top, the same $10k on the fixture


def test_steady_sets_payee_when_earned_and_refund(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    r = client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "fee": {"payee": "  Fixture Services   LLC ", "earned_when": "approval",
                "refund_policy": "yes"},
        "investor_entity": "Fixture Investor LLC"})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["settings"]["fee"]["payee"] == "Fixture Services LLC"
    assert m["split"]["terms"].startswith("Earned when the investor approves the deal and "
                                          "funds escrow; paid from escrow at purchase closing")
    assert "the fee is refunded in full" in m["split"]["terms"]
    md = client.get(u(world, f"/deals/{did}/agreement.md"), headers=h).text
    assert "charged by Fixture Services LLC" in md and "Fixture Investor LLC (\"Investor\")" in md
    assert "**When earned:** when the investor approves the deal" in md
    assert "the fee is refunded in full" in md
    m = client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "fee": {"earned_when": "analysis", "refund_policy": "no"}}).json()
    assert m["settings"]["fee"]["payee"] == "Fixture Services LLC"  # untouched
    assert "the fee is not refunded" in m["split"]["terms"]
    md = client.get(u(world, f"/deals/{did}/agreement.md"), headers=h).text
    assert "when Jackson delivers the deal analysis" in md and "the fee is not refunded" in md
    assert client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "fee": {"earned_when": "someday"}}).status_code == 422
    assert client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "fee": {"refund_policy": "maybe"}}).status_code == 422
    carol = auth(make_token, world.carol)
    assert client.put(u(world, f"/deals/{did}/money"), headers=carol, json={
        "fee": {"payee": "x"}}).status_code == 403


def test_payee_shows_in_flags_and_licensing_is_not_a_gate(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    f = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()["flags"]
    assert any("payee not entered yet" in x for x in f)
    client.put(u(world, f"/deals/{did}/money"), headers=h,
               json={"fee": {"payee": "Fixture Services LLC"}})
    f = client.get(u(world, f"/deals/{did}/wholesale"), headers=h).json()["flags"]
    assert any("is received by Fixture Services LLC" in x for x in f)
    # the note never blocks: the agreement draft and the portal share work without a payee
    other = _deal(client, world, h)
    assert client.get(u(world, f"/deals/{other}/agreement.md"), headers=h).status_code == 200
    r = client.put(u(world, f"/deals/{other}/portal"), headers=h, json={"share": True})
    assert r.status_code == 200, r.text


def test_no_brokerage_and_no_real_investor_in_code():
    for f in ("waterfall.py", "deal_money.py", "portal.py", "wholesaler.py", "flip.py",
              "console/flip.js"):
        t = (API / f).read_text().lower()
        assert "brokerage" not in t, f
        assert "finder fee" not in t, f
        assert "heartline" not in t, f  # Steady enters the real entity himself
    assert deal_money.DEFAULTS["investor_entity"] == ""
    assert deal_money.DEFAULTS["fee"]["payee"] == ""


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_fee_terms_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    _deal(client, world, h)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-deal .fl-money-open")
        page.click("#flip186 .fl-deal .fl-money-open")
        page.wait_for_selector("#flip186 .fl-money .fl-fee-payee")
        assert "confirm with Akeem" in page.inner_text("#flip186 .fl-fee-lic")
        page.fill("#flip186 .fl-fee-payee", "Fixture Services LLC")
        page.select_option("#flip186 .fl-fee-earned", "approval")
        page.click("#flip186 .fl-money-save")
        page.wait_for_selector("#flip186 .fl-money [data-k=llc1] >> text=Fixture Services LLC")
        assert "investor approves" in page.inner_text("#flip186 .fl-fee-terms")
        page.locator("#flip186 .fl-money").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

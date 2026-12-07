"""ADR-208/212: the money on each deal: the Jackson sourcing service fee, three-way split with
editable ownership, the per-deal ledger + CSV, the tax set-aside ESTIMATE, refi-hold and
the investor agreement DRAFT. Fixture numbers only: no real investor data."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "208-deal-money"
DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def _deal(client, world, h, **kw):
    return client.post(u(world, "/deals"), headers=h, json={**DEAL, **kw}).json()["id"]


def test_split_fee_path_and_ownership(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    m = client.get(u(world, f"/deals/{did}/money"), headers=h).json()
    s = m["split"]
    # team after costs 61,600 = 10,000 fee (LLC 1) + 51,600 sale side (LLC 2)
    assert s["investor"] == 172_500 and s["fee"] == 10_000 and "brokerage" not in s
    assert s["llc1"] == 10_000 and s["llc2"] == 51_600
    assert s["people"]["steady"] == {"llc1": 5_000, "llc2": 25_800, "total": 30_800}
    assert s["people"]["akeem"]["total"] == 30_800
    assert not s["agreed"] and s["agreed_words"].startswith("NOT AGREED")
    assert s["path"].startswith("Jackson sourcing service fee:")
    assert "brokerage" not in str(m).lower()
    # Steady edits ownership; splits stay unagreed until he says
    m = client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "ownership": {"llc1": {"steady": 60, "akeem": 40}, "llc2": {"steady": 50,
                                                                    "akeem": 50}}}).json()[
        "split"]
    assert m["llc1"] == 10_000
    assert m["people"]["steady"]["llc1"] == 6_000 and m["people"]["akeem"]["llc1"] == 4_000
    assert not m["agreed"]
    assert client.put(u(world, f"/deals/{did}/money"), headers=h, json={
        "ownership": {"llc1": {"steady": 60, "akeem": 30}}}).status_code == 422
    assert client.put(u(world, f"/deals/{did}/money"), headers=h,
                      json={"split_agreed": "yes"}).json()["split"]["agreed"] is False
    a = client.put(u(world, f"/deals/{did}/money"), headers=h,
                   json={"split_agreed": True}).json()["split"]
    assert a["agreed"] and a["agreed_at"]
    carol = auth(make_token, world.carol)
    assert client.put(u(world, f"/deals/{did}/money"), headers=carol,
                      json={"split_agreed": True}).status_code == 403


def test_memo_names_the_sourcing_fee(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    md = client.get(u(world, f"/deals/{did}/memo.md"), headers=h).text
    assert "| Jackson sourcing service fee | $10,000 |" in md  # its own line
    assert "No contract is assigned or sold to her" in md
    assert "brokerage" not in md.lower() and "finder" not in md.lower()


def test_tax_set_aside_is_an_estimate(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    t = client.get(u(world, f"/deals/{did}/money"), headers=h).json()["tax"]
    assert t["label"] == "ESTIMATE" and "not tax advice" in t["not_advice"]
    assert "we do not withhold" in t["not_advice"]
    rate = 24 + 15.3 * 0.9235 + 3.07 + 1
    assert t["rate_pct"] == round(rate, 2)
    assert t["people"]["steady"]["set_aside"] == round(30_800 * rate / 100)
    assert t["transfer_tax"]["buy_side"] == 1_000 and t["transfer_tax"]["sell_side"] == 2_400
    s = client.put(u(world, f"/deals/{did}/money"), headers=h,
                   json={"tax": {"s_corp": True}}).json()["tax"]
    assert s["people"]["steady"]["parts"]["self_employment"] == 0
    assert "reasonable salary" in s["s_corp_note"]


def test_refi_hold(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    r = client.get(u(world, f"/deals/{did}/money"), headers=h).json()["refi"]
    # 75% of 240k = 180k loan; 3% closing; her 172,500 payoff at 60 days
    assert r["loan"] == 180_000 and r["closing"] == 5_400 and r["payoff"] == 172_500
    assert r["cash_left"] == 2_100 and r["cash_short"] == 0
    assert r["monthly_payment"] is None and "the lender's rate (%)" in r["need"]
    r = client.put(u(world, f"/deals/{did}/money"), headers=h, json={"refi": {
        "days": 90, "rate_pct": 7, "rent_monthly": 1_800, "taxes_ins_monthly": 400,
        "ltv_pct": 70}}).json()["refi"]
    # past 60 days her return is prorated: 22,500 x 90/60
    assert r["payoff"] == 150_000 + 33_750 and "prorated" in r["payoff_why"]
    assert r["loan"] == 168_000 and r["cash_short"] == 183_750 + 5_040 - 168_000
    assert r["monthly_payment"] == 1_118  # 168k, 7%, 30 years
    assert r["cash_flow_monthly"] == 282  # rent 1,800 - 1,117.71 - 400


def test_ledger_running_balance_and_csv(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    today = datetime.now(UTC).date()
    for d, k, a in ((today - timedelta(days=9), "investor_funding", 150_000),
                    (today - timedelta(days=8), "closing", 10_000),
                    (today - timedelta(days=8), "purchase", 100_000),
                    (today - timedelta(days=2), "rehab_draw", 16_000)):
        r = client.post(u(world, f"/deals/{did}/ledger"), headers=h,
                        json={"date": d.isoformat(), "kind": k, "amount": a,
                              "party": "=HYPERLINK(\"x\")" if k == "purchase" else "Bank"})
        assert r.status_code == 201, r.text
    lg = r.json()
    assert [e["balance"] for e in lg["entries"]] == [150_000, 140_000, 40_000, 24_000]
    assert lg["balance"] == 24_000 and lg["in"] == 150_000 and lg["out"] == 126_000
    assert lg["account"].startswith("Deal account: 12 Market St")
    bad = [{"date": (today + timedelta(days=1)).isoformat(), "kind": "purchase", "amount": 1},
           {"date": today.isoformat(), "kind": "lunch", "amount": 1},
           {"date": today.isoformat(), "kind": "purchase", "amount": 0}]
    for b in bad:
        assert client.post(u(world, f"/deals/{did}/ledger"), headers=h,
                           json=b).status_code == 422
    csv = client.get(u(world, f"/deals/{did}/ledger.csv"), headers=h)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    lines = csv.text.strip().splitlines()
    assert lines[0].startswith("account,date,type") and len(lines) == 5
    assert "'=HYPERLINK" in csv.text  # no spreadsheet formulas from typed text
    eid = lg["entries"][-1]["id"]
    assert client.delete(u(world, f"/deals/{did}/ledger/{eid}"),
                         headers=h).json()["balance"] == 40_000
    bob = auth(make_token, world.bob)
    assert client.get(f"/tenants/{world.tenant_b}/app/flip/deals/{did}/ledger.csv",
                      headers=bob).status_code == 404


def test_agreement_draft(client, world, make_token):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    md = client.get(u(world, f"/deals/{did}/agreement.md"), headers=h).text
    for s in ("# DRAFT investor agreement", "not for signature", "$150,000",
              "Rehab draw 1 (40%", "$16,000", "Jackson sourcing service fee.** $10,000",
              "[SERVICE COMPANY: Steady to fill]", "[INVESTOR LLC]",
              "No purchase contract is assigned or sold",
              "**When earned:** at purchase closing (acquisition)", "no fee is taken",
              "$140,000 + $10,000 = $150,000", "x (1 + 15%) = **$172,500**",
              "whatever the sale price", "bears any shortfall", "Target 60 days",
              "Escrow instructions", "a mortgage on the property, recorded in her favor",
              "Additional funds", "prorated", "Related parties", "Akeem", "[LAWYER-VERIFY",
              "NOT AGREED", "confirm with Akeem"):
        assert s in md, s
    assert "brokerage" not in md.lower() and "finder" not in md.lower()
    split = client.post(u(world, "/deals"), headers=h, json={
        **DEAL, "investor_terms": "split", "investor_split_pct": 50}).json()["id"]
    assert client.get(u(world, f"/deals/{split}/agreement.md"),
                      headers=h).status_code == 422
    assert client.put(u(world, f"/deals/{did}/money"), headers=h,
                      json={"draws": [50, 40]}).status_code == 422


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_money_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    did = _deal(client, world, h)
    client.post(u(world, f"/deals/{did}/ledger"), headers=h, json={
        "date": datetime.now(UTC).date().isoformat(), "kind": "investor_funding",
        "amount": 150_000, "party": "Investor LLC"})
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-deal .fl-money-open")
        page.click("#flip186 .fl-deal .fl-money-open")
        page.wait_for_selector("#flip186 .fl-money [data-k=llc2] .v")
        assert page.inner_text("#flip186 .fl-money [data-k=llc2] .v") == "$51,600"
        assert "NOT AGREED" in page.inner_text("#flip186 .fl-money")
        assert page.locator("#flip186 .fl-ledger tr").count() == 2
        page.fill("#flip186 .fl-l-amount", "10000")
        page.select_option("#flip186 .fl-l-kind", "rehab_draw")
        page.click("#flip186 .fl-l-add")
        page.wait_for_selector("#flip186 .fl-ledger tr:nth-child(3)")
        assert "$140,000" in page.inner_text("#flip186 .fl-ledger")
        page.locator("#flip186 .fl-money").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

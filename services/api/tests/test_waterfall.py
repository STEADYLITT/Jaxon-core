"""ADR-207: the investor waterfall (fee + flat return), fee schedule, return tiers and
solver, the 60-day timeline with sensitivity, breakeven and the downside table. The fixture
is Steady's: $100k + $40k rehab + $10k fee = $150k funded; $240k sale; 15% flat return;
she gets $172,500; the team keeps $67,500 + the $10,000 fee = $77,500 before costs."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip, waterfall

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "207-waterfall"
FIX = {"purchase": 100_000, "rehab": 40_000, "fee": 10_000, "sale_price": 240_000,
       "return_pct": 15}


def wf(**kw):
    return waterfall.compute(waterfall.clean({**FIX, **kw}))


def test_steadys_fixture_exactly():
    w = wf()
    assert w["funds_required"] == 150_000
    assert w["fee_off_top"] == 10_000 and w["net_deployed"] == 140_000
    assert w["investor_payout"] == 172_500 and w["return"]["usd"] == 22_500
    assert w["team_gross"] == 77_500  # 240,000 - 172,500 + 10,000, before costs
    # costs come off before the team: 5% agent + 1% transfer tax + $1,500 closing
    assert w["costs"]["selling"] == 15_900 and w["costs"]["holding"] == 0
    assert w["team_profit"] == 77_500 - 15_900
    assert w["return"]["annualized_simple_pct"] == 91.2  # flat 15% over 60 days
    assert w["return"]["very_high"]
    assert any("about 91% a year" in x and "$22,500" in x for x in w["warnings"])
    assert any("Holding costs" in x for x in w["warnings"])  # not entered: says so
    assert w["fee"]["pct_of_funded"] == 6.7 and w["fee"]["pct_of_spread"] == 10.0
    assert w["fee"]["suggested"]["fee"] == 10_000  # 10% of the $100k spread
    assert w["fee"]["name"] == "Jackson sourcing service fee"
    assert "No contract is assigned or sold to her" in w["fee"]["note"]
    assert w["fee"]["licensing_note"].endswith("confirm with Akeem.")
    assert w["breakeven"]["her_payback"] == round((172_500 + 1_500) / 0.94)
    assert w["breakeven"]["team_zero"] == round((162_500 + 1_500) / 0.94)
    assert w["projected"].startswith("Projected")


def test_holding_costs_scale_by_days_and_who_pays():
    w = wf(taxes_annual=3_650, insurance_annual=1_825, utilities_monthly=300)
    assert w["costs"]["holding"] == 900 + 600  # 60 days: 5,475/365*60 + 300*2
    assert w["team_profit"] == 77_500 - 15_900 - 1_500
    by_her = wf(taxes_annual=3_650, insurance_annual=1_825, utilities_monthly=300,
                costs_paid_by="investor")
    assert by_her["funds_required"] == 151_500  # she funds the holding up front...
    assert by_her["investor_payout"] == round(151_500 * 1.15)  # ...and earns on it
    by_team = wf(taxes_annual=3_650, insurance_annual=1_825, utilities_monthly=300,
                 costs_paid_by="team")
    assert by_team["team_profit"] == w["team_profit"]
    with pytest.raises(flip.Refused):
        wf(costs_paid_by="nobody")


def test_downside_table_and_guarantee():
    w = wf(sale_price=180_000)
    d = {x["drop_pct"]: x for x in w["downside"]}
    assert [x["drop_pct"] for x in w["downside"]] == [5, 10, 15]
    assert d[5]["sale_price"] == 171_000
    # 171,000 - 6% - 1,500 = 159,240 to her; she is owed 172,500
    assert d[5]["to_her"] == 159_240 and not d[5]["her_paid_in_full"]
    assert d[5]["team_covers"] == 172_500 - 159_240  # ADR-213: the team bears it
    assert d[5]["team"] == 10_000 - (172_500 - 159_240)
    assert "whatever the sale price" in w["guarantee"] and "bears any shortfall" in \
        w["guarantee"]
    full = {x["drop_pct"]: x for x in wf()["downside"]}
    assert full[15]["her_paid_in_full"] and full[15]["team_covers"] == 0


def test_rehab_overrun_line():
    w = wf()
    assert w["overrun"]["pct"] == 15 and w["overrun"]["extra"] == 6_000
    assert w["overrun"]["team_profit"] == w["team_profit"] - 6_000
    assert w["investor_payout"] == 172_500  # her number does not move


def test_five_thousand_fee_deal():
    w = waterfall.compute(waterfall.clean({"purchase": 150_000, "rehab": 30_000,
                                           "sale_price": 220_000}))
    assert w["fee"]["suggested"]["spread"] == 40_000
    assert w["fee"]["amount"] == 5_000 and w["fee"]["is"] == "suggested"
    assert "floor" in w["fee"]["suggested"]["why"]
    assert w["fee"]["suggested"]["label"] == "Steady to set, estimate"
    assert w["funds_required"] == 185_000
    assert w["thin"]  # $40k spread can't carry a 15% return: flagged
    assert any("under your $20,000 minimum" in x for x in w["warnings"])


def test_twenty_thousand_fee_deal():
    w = waterfall.compute(waterfall.clean({"purchase": 200_000, "rehab": 50_000,
                                           "sale_price": 550_000}))
    assert w["fee"]["suggested"]["spread"] == 300_000
    assert w["fee"]["amount"] == 20_000 and "capped" in w["fee"]["suggested"]["why"]
    assert w["funds_required"] == 270_000
    # a large deal takes a point off the mid-scope tier
    assert w["return"]["pct"] == 14 and w["return"]["is"] == "tier default"
    assert "over $200,000" in w["return"]["tier"]["why"]
    # per-deal override wins
    o = waterfall.compute(waterfall.clean({"purchase": 200_000, "rehab": 50_000,
                                           "sale_price": 550_000, "fee": 12_500}))
    assert o["fee"]["amount"] == 12_500 and o["fee"]["is"] == "your number"


def test_sixty_day_default_and_fit():
    w = waterfall.compute(waterfall.clean({"purchase": 100_000, "rehab": 40_000,
                                           "sale_price": 240_000}))
    assert w["inputs"]["days"] == 60 and w["return"]["pct"] == 15  # mid tier at 60 days
    t = w["timeline"]
    assert [s["days"] for s in t["stages"]] == [[10, 14], [25, 30], [20, 30]]
    assert t["total"] == [55, 74] and t["fits_60"]
    assert "30-45 days" in t["warning"] and "Akeem's comps" in t["warning"]
    cos = wf(scope="cosmetic")["timeline"]
    assert cos["fits_60"] and cos["fit"].startswith("FITS 60 DAYS")
    heavy = wf(scope="heavy")["timeline"]
    assert not heavy["fits_60"] and heavy["fit"].startswith("Unlikely to fit 60 days")
    # the tier adds a point per 30 days past 60
    assert waterfall.compute(waterfall.clean({**FIX, "return_pct": None, "days": 90}))[
        "return"]["pct"] == 16


def test_sensitivity_45_90_120():
    w = wf(taxes_annual=3_650, insurance_annual=0, utilities_monthly=300)
    s = {x["days"]: x for x in w["sensitivity"]}
    assert list(s) == [45, 60, 90, 120]
    assert s[45]["holding"] == 450 + 450 and s[90]["holding"] == 900 + 900
    assert s[120]["holding"] == 1_200 + 1_200
    assert s[45]["annualized_pct"] == 121.7 and s[90]["annualized_pct"] == 60.8
    assert s[120]["annualized_pct"] == 45.6
    assert s[45]["team"] - s[120]["team"] == 2_400 - 900  # only holding moves


def test_solver_grid_max_return_and_best_mix():
    w = wf()
    sv = w["solver"]
    assert sv["min_team_profit"] == 20_000 and sv["returns"][0] == 8
    row = next(r for r in sv["grid"] if r["fee"] == 10_000)
    cell = next(c for c in row["cells"] if c["return_pct"] == 15)
    assert cell["team"] == w["team_profit"]
    # team = 224,100 - 150,000*(1+r) + 10,000 >= 20,000  ->  r <= 42.7%
    assert sv["max_return_pct"] == 42.7
    assert sv["best"]["team"] >= 20_000 and sv["best"]["return_pct"] == 20
    # a bigger fee grows her principal: it costs the team fee x return at the sale
    lo = next(r for r in sv["grid"] if r["fee"] == 5_000)["cells"]
    hi = next(r for r in sv["grid"] if r["fee"] == 20_000)["cells"]
    assert lo[4]["team"] - hi[4]["team"] == round(15_000 * 0.15)


def test_fee_warnings():
    w = wf(fee=20_000, purchase=60_000, rehab=20_000, sale_price=140_000)
    assert any("of her money in" in x for x in w["warnings"])  # 20% of funded
    w = wf(investor_min_return_pct=18)
    assert any("unattractive" in x for x in w["warnings"])


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}


def test_deal_desk_flat_terms_memo_and_fund(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/waterfall"), headers=h, json=FIX)
    assert r.status_code == 200 and r.json()["investor_payout"] == 172_500
    assert client.post(u(world, "/waterfall"), headers=h,
                       json={"purchase": 1}).status_code == 422
    d = client.post(u(world, "/deals"), headers=h, json=DEAL).json()
    a = d["analysis"]
    assert a["waterfall"]["funds_required"] == 150_000
    assert a["investor"]["capital"] == 150_000 and a["investor"]["profit"] == 22_500
    assert a["team_profit"] == a["waterfall"]["team_profit"] == a["profit"]
    md = client.get(u(world, f"/deals/{d['id']}/memo.md"), headers=h).text
    # ADR-213: her memo carries only her numbers, price and fee as two lines
    for s in ("You fund **$150,000**", "| Purchase, rehab and buffer | $140,000 |",
              "| Jackson sourcing service fee | $10,000 |", "$140,000 + $10,000 = $150,000",
              "**Amount returned to you** | **$172,500**", "15% = $22,500",
              "about 60 days after purchase closing", "| Status | Found |",
              "[LAWYER-VERIFY]", "PROJECTED", "agree to the fee above in writing"):
        assert s in md, s
    for s in ("$240,000", "ARV", "comps", "Team", "team profit", "$50,000"):
        assert s not in md, s
    tm = client.get(u(world, f"/deals/{d['id']}/team-memo.md"), headers=h).text
    for s in ("PROTECTED", "ARV (our estimate) | $240,000", "Team margin", "Breakeven sale",
              "| -15% |", "91.2%", "largest fee that still passes", "confirm with Akeem"):
        assert s in tm, s
    # Deal Desk: the card says what she funds, the fee included
    b = client.get(u(world, "/board"), headers=h).json()
    card = next(c for col in b["columns"] for c in col["deals"] if c["id"] == d["id"])
    assert card["funds_required"] == 150_000 and card["fee"] == 10_000
    assert "including the Jackson sourcing service fee" in b["fund"]["rule"]
    client.put(u(world, "/fund"), headers=h, json={"total": 250_000})
    client.put(u(world, f"/deals/{d['id']}/stage"), headers=h,
               json={"decision": "yes", "committed": 150_000})
    f = client.get(u(world, "/board"), headers=h).json()["fund"]
    assert f["committed"] == 150_000 and f["available"] == 100_000


def test_settings_feed_new_deals(client, world, make_token):
    h = auth(make_token, world.alice)
    carol = auth(make_token, world.carol)
    assert client.put(u(world, "/waterfall/settings"), headers=carol,
                      json={"fee_cap": 15_000}).status_code == 403
    assert client.put(u(world, "/waterfall/settings"), headers=h,
                      json={"fee_floor": 30_000, "fee_cap": 10_000}).status_code == 422
    s = client.put(u(world, "/waterfall/settings"), headers=h, json={
        "fee_cap": 8_000, "min_team_profit": 30_000,
        "tiers": {"by_scope": {"mid": 13}}}).json()
    assert s["effective"]["fee_cap"] == 8_000 and s["effective"]["tiers"]["by_scope"]["mid"] == 13
    d = client.post(u(world, "/deals"), headers=h, json={
        **DEAL, "wf": {}}).json()["analysis"]["waterfall"]
    assert d["fee"]["amount"] == 8_000 and d["return"]["pct"] == 13
    assert d["solver"]["min_team_profit"] == 30_000


def test_intake_report_has_the_structure(client, world, make_token):
    h = auth(make_token, world.alice)
    o = client.post(f"/tenants/{world.tenant_a}/app/re/intake/manual", headers=h, json={
        "address": "77 Cherry St, Lancaster, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000}).json()
    assert o["deal"]["inputs"]["investor_terms"] == "flat"
    md = client.get(f"/tenants/{world.tenant_a}/app/re/intake/{o['property']['id']}"
                    "/report.md", headers=h).text
    assert "## Deal structure (PROJECTED" in md and "60-day fit" in md


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_waterfall_on_home(client, world, make_token, where):
    h = auth(make_token, world.alice)
    d = client.post(u(world, "/deals"), headers=h, json=DEAL).json()
    margin = d["analysis"]["waterfall"]["team_margin"]
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-deal .fl-open")
        page.click("#flip186 .fl-deal .fl-open")
        page.wait_for_selector("#flip186 .fl-wf")
        assert page.inner_text("#flip186 .fl-wf [data-k=funds] .v") == "$150,000"
        assert page.inner_text("#flip186 .fl-wf [data-k=payout] .v") == "$172,500"
        assert page.inner_text("#flip186 .fl-wf [data-k=margin] .v") == f"${margin:,.0f}"
        assert page.locator("#flip186 .fl-wf .fl-gate").count() == 1
        assert page.locator("#flip186 .fl-wf-down tr").count() == 4
        assert page.locator("#flip186 .fl-wf-sens tr").count() == 5
        assert "FITS 60 DAYS" in page.inner_text("#flip186 .fl-wf-time")
        assert page.input_value("#flip186 .fl-terms") == "flat"
        page.locator("#flip186 .fl-wf").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

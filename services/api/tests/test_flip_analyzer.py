"""ADR-186: the Flip Deal Desk analyzer. Max offer two ways, costs, profit, ROI and the
investor's return, all from the user's own estimates; thin deals are flagged; nothing is
invented, sent or bought."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "186-flip-analyzer"
DEAL = {"address": "123 Market St, Harrisburg, PA 17101", "asking_price": "150,000",
        "offer_price": 140000, "arv": "$250,000", "rehab": 40000, "closing_buy": 5000,
        "holding_monthly": 1000, "months": 6, "selling_pct": 8, "investor_split_pct": 50,
        "rehab_scope": "Roof, kitchen, two baths"}


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def test_split_numbers():
    a = flip.analyze(flip.clean(DEAL))
    assert a["mao_70"] == 135_000 and a["target_profit"] == 37_500
    assert a["mao_profit_first"] == 141_500 and a["total_cost"] == 211_000
    assert a["profit"] == 39_000 and a["margin_pct"] == 15.6 and a["cash_in"] == 191_000
    assert a["roi_pct"] == 20.4
    assert a["investor"] == {**a["investor"], "capital": 191_000, "profit": 19_500,
                             "return_pct": 10.2, "annualized_pct": 20.4}
    assert a["team_profit"] == 19_500 and a["missing"] == []
    assert any("above the 70% rule max ($135,000)" in f for f in a["flags"])
    assert a["verdict"] == "thin" and a["inputs_are"] == "Your estimate"
    assert "not a promise" in a["not_advice"]


def test_interest_numbers_and_investor_minimum():
    a = flip.analyze(flip.clean({**DEAL, "investor_terms": "interest", "investor_rate_pct": 12,
                                 "investor_points_pct": 2, "investor_min_return_pct": 10}))
    assert a["costs"]["financing"] == 15_280 and a["profit"] == 23_720
    assert a["investor"]["profit"] == 15_280 and a["investor"]["return_pct"] == 8.0
    assert a["investor"]["annualized_pct"] == 16.0
    assert any("under her 10% minimum" in f for f in a["flags"])


def test_loss_blanks_and_heavy_rehab_are_flagged():
    a = flip.analyze(flip.clean({"address": "9 Elm St, Reading, PA", "asking_price": 200000,
                                 "arv": 210000, "rehab": 70000}))
    assert a["verdict"] == "loses money" and a["profit"] < 0
    assert set(a["missing"]) >= {"purchase closing costs", "timeline (months)",
                                 "the investor's profit split %"}
    assert any(f.startswith("Heavy rehab") for f in a["flags"])
    assert any("look better than it is" in f for f in a["flags"])
    ok = flip.analyze(flip.clean({**DEAL, "offer_price": 120000}))
    assert ok["verdict"] == "works on these estimates" and not ok["flags"]


@pytest.mark.parametrize("bad", [{"address": ""}, {"arv": None}, {"rehab": "lots"},
                                 {"selling_pct": 140}, {"asking_price": -5},
                                 {"investor_terms": "equity"}, {"months": 99}])
def test_bad_inputs_refused(client, world, make_token, bad):
    r = client.post(u(world, "/analyze"), headers=auth(make_token, world.alice),
                    json={**DEAL, **bad})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_input"


def test_save_edit_remove_and_roles(client, world, make_token):
    h = auth(make_token, world.alice)
    assert client.get(u(world, "/deals"), headers=h).json()["deals"] == []
    d = client.post(u(world, "/deals"), headers=h, json=DEAL)
    assert d.status_code == 201, d.text
    d = d.json()
    assert d["stage"] == "found" and d["analysis"]["profit"] == 39_000
    e = client.put(u(world, f"/deals/{d['id']}"), headers=h,
                   json={**DEAL, "offer_price": 120000}).json()
    assert e["id"] == d["id"] and e["analysis"]["profit"] == 59_000
    got = client.get(u(world, "/deals"), headers=h).json()
    assert len(got["deals"]) == 1 and "never invents" in got["note"]
    assert [s["key"] for s in got["stages"]][:3] == ["found", "analyzing", "offer"]
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/deals"), headers=carol).status_code == 200
    assert client.post(u(world, "/deals"), headers=carol, json=DEAL).status_code == 403
    assert client.delete(u(world, f"/deals/{d['id']}"), headers=h).status_code == 200
    assert client.get(u(world, f"/deals/{d['id']}"), headers=h).status_code == 404
    assert client.get(u(world, "/deals"), headers=h).json()["deals"] == []
    assert client.get(f"/tenants/{world.tenant_b}/app/flip/deals", headers=h).status_code \
        in (403, 404)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_flip_card_runs_and_saves(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-run")
        assert page.input_value("#flip186 .fl-terms") == "flat"  # ADR-207: our structure
        page.select_option("#flip186 .fl-terms", "split")  # this deal uses a profit split
        for k, v in DEAL.items():
            if k == "rehab_scope":
                page.fill("#flip186 .fl-scope", v)
            else:
                page.fill(f"#flip186 input[name={k}]", str(v))
        page.click("#flip186 .fl-run")
        page.wait_for_selector("#flip186 >> text=On your estimates: THIN")
        page.wait_for_selector("#flip186 .fl-result >> text=$135,000")
        page.click("#flip186 .fl-save")
        page.wait_for_selector("text=Deal saved. Nothing was offered or sent.")
        page.wait_for_selector("#flip186 .fl-deal")
        page.locator("#flip186 .fl-result").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        assert errors == [], errors

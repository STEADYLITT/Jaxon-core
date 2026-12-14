"""ADR-236: the profit guard. Every deal gets GO, CHECK FIRST, NEED NUMBERS or NO-GO from
all its costs, a worst case and the cash left, and the max offer is the highest price that
passes all three. Made-up deals and leads; comps are faked (test_county_comps' York
records): nothing reaches a real site."""

import json
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_county_comps import fake
from test_re_verdict import _york_lead

from jackson_api import flip, re_guard
from jackson_api import flip_research as fr

OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "236-re-pages"
DEAL = {"address": "1 Main St, York, PA 17401", "county": "York", "price": 120_000,
        "arv": 260_000, "rehab": 50_000, "arv_confidence": "high", "arv_source": "comps",
        "rehab_source": "contractor bid", "sheriff": False}


def S(**kw):
    return {**re_guard.DEFAULTS, **kw}


def test_every_cost_is_counted_and_explained():
    g = re_guard.guard(DEAL, S(), None)
    keys = [c["key"] for c in g["costs"]]
    assert keys == ["price", "closing", "rehab", "contingency", "holding", "selling"]
    assert all(c["what"] for c in g["costs"])
    cost = {c["key"]: c["amount"] for c in g["costs"]}
    assert cost["contingency"] == 7_500  # 15% of the rehab
    assert abs(g["total_cost"] - sum(cost.values())) <= 3  # each line rounded
    assert abs(g["profit"] - (260_000 - g["total_cost"])) <= 1
    assert g["not_a_promise"].startswith("No tool can promise a profit")


def test_go_only_when_proven_and_the_cash_fits():
    assert re_guard.guard(DEAL, S(), {"set": True, "available": 300_000})["decision"] == "GO"
    # no capital set: the cash can't be checked
    g = re_guard.guard(DEAL, S(), {"set": False, "available": None})
    assert g["decision"] == "CHECK FIRST" and any("capital" in u for u in g["unproven"])
    # an unconfirmed ARV, an estimated rehab and an unsearched sheriff title
    g = re_guard.guard({**DEAL, "arv_confidence": "medium", "rehab_source": "ESTIMATE",
                        "sheriff": True}, S(), {"set": True, "available": 300_000})
    assert g["decision"] == "CHECK FIRST" and len(g["unproven"]) == 3
    assert any("title search" in m for m in g["must_be_true"])


def test_no_go_says_why():
    cap = {"set": True, "available": 300_000}
    g = re_guard.guard({**DEAL, "price": 200_000}, S(), cap)
    assert g["decision"] == "NO-GO"
    assert any(r.startswith("At this price you lose") for r in g["reasons"])
    assert any("over the" in r and "max offer" in r for r in g["reasons"])
    g = re_guard.guard(DEAL, S(), {"set": True, "available": 100_000})
    assert g["decision"] == "NO-GO" and "only $100,000 is available" in g["reasons"][0]
    g = re_guard.guard({**DEAL, "arv": None}, S(), cap)
    assert g["decision"] == "NEED NUMBERS" and g["max_offer"] is None


def test_the_max_offer_is_the_highest_price_that_passes():
    s, avail = S(), 150_000
    mo = re_guard.max_offer(DEAL, s, avail)
    assert mo % re_guard.STEP == 0
    assert re_guard._passes(DEAL, s, mo, avail)
    assert not re_guard._passes(DEAL, s, mo + re_guard.STEP, avail)
    # at the max offer the worst case still breaks even and the profit clears the minimum
    assert re_guard._worst(DEAL, s, mo)["profit"] >= 0
    assert re_guard._at(DEAL, s, mo, 260_000, 50_000, 6)["profit"] >= s["min_profit"]
    # a stricter minimum lowers it; a deal with no room has none
    assert re_guard.max_offer(DEAL, S(min_profit=60_000), None) < re_guard.max_offer(
        DEAL, s, None)
    assert re_guard.max_offer({**DEAL, "rehab": 250_000}, s, None) is None


def test_an_investors_money_costs_her_return():
    own = re_guard.guard(DEAL, S(), None)
    inv = re_guard.guard(DEAL, S(capital_source="investor"), None)
    money = next(c for c in inv["costs"] if c["key"] == "money")
    assert "10%" in money["what"] and money["amount"] > 0
    assert abs(inv["profit"] - (own["profit"] - money["amount"])) <= 1
    yearly = re_guard.guard(DEAL, S(capital_source="investor",
                                    investor_return_basis="per_year"), None)
    assert next(c for c in yearly["costs"] if c["key"] == "money")["amount"] < money["amount"]


def test_an_auction_with_no_price_gets_a_bid_limit():
    g = re_guard.guard({**DEAL, "price": None}, S(), {"set": True, "available": 300_000})
    assert g["price_is"].startswith("your max bid") and g["price_used"] == g["max_offer"]


def test_settings_refuse_nonsense_and_capital_counts_open_deals(owner_db, world):
    db, t = owner_db, world.tenant_a
    s = re_guard.save_settings(db, t, None, {"capital_total": "$250,000", "min_profit": 30000})
    assert s["capital_total"] == 250_000 and s["min_profit"] == 30_000
    assert sorted(s["set"]) == ["capital_total", "min_profit"]
    for bad in ({"reserve_pct": 90}, {"capital_source": "bank"}, {"months": "soon"}):
        try:
            re_guard.save_settings(db, t, None, bad)
            raise AssertionError(bad)
        except flip.Refused:
            pass
    s = re_guard.save_settings(db, t, None, {"min_profit": None})  # back to the default
    assert s["min_profit"] == re_guard.DEFAULTS["min_profit"] and s["capital_total"] == 250_000
    d = flip.save(db, t, None, {"address": "9 Elm St, York PA", "asking_price": 90000,
                                "arv": 200000, "rehab": 40000})
    rec = flip._rows(db, t, d["id"])[0]
    v = json.loads(rec.content)
    rec.content = json.dumps({**v, "stage": "rehab", "deployed": 110_000})
    db.flush()
    cap = re_guard.capital(db, t)
    assert cap["total"] == 250_000 and cap["reserve"] == 25_000 and cap["in_use"] == 110_000
    assert cap["available"] == 115_000 and not cap["over"]
    assert "$115,000 available" in cap["line"]
    db.rollback()


def test_capital_falls_back_to_the_investor_fund(owner_db, world):
    db, t = owner_db, world.tenant_a
    assert re_guard.capital(db, t)["set"] is False
    flip.set_fund(db, t, None, 250000)
    cap = re_guard.capital(db, t)
    assert cap["set"] and cap["total"] == 250_000 and "investor fund" in cap["total_from"]
    db.rollback()


def test_the_api_lists_deals_and_saves_settings(client, owner_db, world, make_token,
                                               monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    _york_lead(owner_db, world)
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/re"
    g = client.get(u + "/guard", headers=h).json()
    assert len(g["deals"]) == 1 and g["deals"][0]["decision"] in re_guard.DECISIONS
    assert g["capital"]["set"] is False and g["mls"]["mode"] == "off"
    assert g["explain"]["reserve_pct"]
    r = client.put(u + "/guard/settings", headers=h, json={"capital_total": 250000})
    assert r.status_code == 200 and r.json()["capital"]["available"] == 225_000
    assert client.put(u + "/guard/settings", headers=h,
                      json={"reserve_pct": 99}).status_code == 422
    carol = auth(make_token, world.carol)  # a viewer reads, never writes
    assert client.put(u + "/guard/settings", headers=carol,
                      json={"capital_total": 1}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_the_real_estate_pages(client, owner_db, world, make_token, monkeypatch, where):
    """Deals, one deal's profit check and research, Money, Learn: separate pages."""
    monkeypatch.setattr(fr, "_client", lambda: fake())
    _york_lead(owner_db, world)
    sizes = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
    with console(client, world, make_token(world.alice), viewport=sizes[where]) as (page, errors):
        page.evaluate("location.hash = '#re'")
        page.wait_for_selector("#g44-deals .g44-deal")
        assert page.is_visible("#g44-nav") and page.is_visible("#d44-check")
        assert page.is_visible("#d44-best") and not page.is_visible("#d44-team")
        assert "Set your money" in page.text_content("#g44-money")
        assert "45 PINE RD" not in page.text_content("#g44-deals")
        page.click("#g44-deals .g44-deal a")
        page.wait_for_selector("#g44-guard")
        assert page.is_visible("#g44-import") and page.is_visible("#g44-flood")
        assert "No tool can promise a profit" in page.text_content("#g44-guard")
        assert "Public records" in page.inner_text("#tab-re")
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"deal-{where}.png"), full_page=True)
        page.evaluate("location.hash = '#re/money'")
        page.wait_for_selector("#g44-settings")
        page.fill("#g44-capital_total", "250000")
        page.click("#g44-save")
        page.wait_for_selector("#g44-cap")
        assert "$225,000 available" in page.text_content("#g44-money")
        page.screenshot(path=str(OUT / f"money-{where}.png"), full_page=True)
        page.evaluate("location.hash = '#re/learn'")
        page.wait_for_selector("#g44-learn")
        assert "Never use someone else's MLS login" in page.text_content("#g44-mls")
        assert errors == []

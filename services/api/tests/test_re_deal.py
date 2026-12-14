"""ADR-234: the deal agent. Every verdict gets the most to pay by strategy (flip by the 70%
rule, flip at a $20,000 profit, wholesale, rental/BRRRR), a 0-100 deal score, a check of the
comps and next steps; the daily run lists the BUYs that are new. Comps are made up or faked
(test_county_comps' York records): nothing reaches a real site."""

from datetime import date

from test_re_verdict import BASE, COMPS, _york_lead

from jackson_api import flip_research as fr
from jackson_api import re_deal, re_verdict

TODAY = date(2026, 12, 14)


def test_a_buy_gets_every_exit_with_what_it_assumes():
    v = re_verdict.judge({**BASE, "judgment": 61_000})
    assert v["call"] == "BUY" and v["max_offer"] == 77_000  # the call is unchanged
    rows = {r["key"]: r for r in v["offers"]["rows"]}
    assert list(rows) == ["flip_70", "flip_target", "wholesale", "rental"]
    assert rows["flip_70"]["most"] == 77_000
    assert rows["wholesale"]["most"] == 77_000 - re_deal.WHOLESALE_FEE
    assert "Act 52" in rows["wholesale"]["how"]
    # the profit-target price is the highest (to $500) that still clears $20,000
    f = {**BASE, "judgment": 61_000}
    tgt = rows["flip_target"]["most"]
    assert tgt % 500 == 0
    assert re_deal._analysis(f, tgt)["profit"] >= re_deal.MIN_PROFIT
    assert re_deal._analysis(f, tgt + 1000)["profit"] < re_deal.MIN_PROFIT
    # rental: a 75% refinance pays back price + rehab + buying costs
    pct = re_deal._analysis(f, 77_000)["closing_buy_pct"]
    r = rows["rental"]["most"]
    assert 0 < r <= 0.75 * 210_000 - 70_000
    assert r * (1 + pct / 100) + 70_000 <= 0.75 * 210_000 + 1
    assert "not a lender quote" in rows["rental"]["how"]
    assert v["offers"]["best"] in rows and v["offers"]["best_line"].startswith("Best exit: ")


def test_a_flip_pass_can_still_work_another_way():
    v = re_verdict.judge({**BASE, "price": 80_000, "price_src": "the lead list"})
    assert v["call"] == "PASS" and "over the $77,000 max offer" in v["line"]
    assert v["other_exit"].startswith("Works as ") and "up to $" in v["other_exit"]
    rows = {r["key"]: r for r in v["offers"]["rows"]}
    assert rows["flip_70"]["works"] is False and rows["flip_70"]["room"] == -3_000


def test_score_ranks_and_caps():
    buy = re_verdict.judge({**BASE, "judgment": 61_000, "today": TODAY,
                            "sale_date": "2026-12-30"})
    assert 0 < buy["deal_score"] <= 100 and buy["grade"] in "ABCDF"
    assert buy["score_parts"]["confidence"] in (12, 20) and buy["score_parts"]["timing"] == 10
    lost = re_verdict.judge({**BASE, "judgment": 88_000, "today": TODAY,
                             "sale_date": "2026-12-30"})
    assert lost["outbid"] and lost["score_parts"]["likely outbid"] == -15
    assert lost["deal_score"] == max(0, buy["deal_score"] - 15)
    no = re_verdict.judge({**BASE, "price": 150_000})
    assert no["call"] == "PASS" and no["deal_score"] <= 30
    maybe = re_verdict.judge({**BASE, "rehab": None})
    assert maybe["call"] == "MAYBE" and maybe["deal_score"] <= 45 and maybe["offers"] is None
    gone = re_verdict.judge({**BASE, "sale_date": "2026-12-01", "today": TODAY})
    assert gone["sale_passed"] and gone["deal_score"] == 0 and gone["offers"] is None
    order = sorted([lost, buy], key=re_deal.rank_key)
    assert order[0] is buy  # one he can win first


def test_comp_check_flags_spread_and_outliers_without_changing_the_arv():
    comps = COMPS + [{"address": "99 PINE RD", "sale_price": 40_000,
                      "sale_date": "2026-11-12", "sqft": 1400}]
    v = re_verdict.judge({**BASE, "comps": comps})
    assert v["numbers"]["arv"]["value"] == 210_000  # information only
    assert v["comp_check"]["outliers"] == ["99 PINE RD"]
    assert any("look out of line" in r and "99 PINE RD" in r for r in v["risks"])
    card = {c["address"]: c for c in v["card_comps"]}
    assert card["99 PINE RD"]["outlier"] is True and card["10 PINE RD"]["kind"] == "sold"
    assert card["10 PINE RD"]["miles"] == 0.2
    wide = [{"address": f"{n} OAK ST", "per_sqft": p, "sale_date": "2026-10-01"}
            for n, p in ((1, 60), (2, 90), (3, 150), (4, 200))]
    ck = re_deal.comp_check(wide)
    assert ck["spread_pct"] > 40 and re_deal.comp_risks(ck)[0].startswith("Comps spread wide")


def test_next_steps_fit_the_call():
    v = re_verdict.judge({**BASE, "judgment": 61_000})
    assert any("title search" in s for s in v["next_steps"])
    assert v["next_steps"][-1] == "Set your ceiling at $77,000 and don't go past it."
    m = re_verdict.judge({**BASE, "rehab": None})
    assert m["next_steps"][0].startswith("Rehab: needs the living area")


def test_daily_alerts_name_new_buys_once(owner_db, world, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: __import__("test_county_comps").fake())
    _york_lead(owner_db, world)
    first = re_deal.alerts(owner_db, world.tenant_a, None, TODAY)
    assert len(first["buys"]) == 1
    if first["new"]:
        assert first["line"].startswith("1 new BUY deal(s) scored")
        assert first["new"][0]["score"] >= re_deal.ALERT_MIN_SCORE
    nxt = re_deal.alerts(owner_db, world.tenant_a, None, date(2026, 12, 15))
    assert nxt["new"] == [] and nxt["line"].startswith("No new BUY")
    assert re_deal.latest(owner_db, world.tenant_a)["date"] == "2026-12-15"
    owner_db.rollback()

"""ADR-232: at a sheriff sale the lender can bid up to what it's owed. When that judgment is
over Jackson's max offer, the BUY line says Steady will likely be outbid, a risk line says
not to chase it, and Home ranks it below BUYs he can win. No number changes."""

from datetime import date

from test_re_verdict import BASE

from jackson_api import re_verdict, simple


def test_a_judgment_over_the_max_offer_says_likely_outbid():
    v = re_verdict.judge({**BASE, "judgment": 88_000})
    assert v["call"] == "BUY" and v["max_offer"] == 77_000 and v["outbid"] is True
    assert ("if you win it at $77,000 (bid no more); the lender can bid up to its $88,000 "
            "judgment, so you'll likely be outbid") in v["line"]
    assert any(r.startswith("Likely outbid: the lender can bid up to its $88,000 judgment, "
                            "over your $77,000 max") for r in v["risks"])


def test_under_the_max_or_with_a_real_price_it_says_nothing():
    assert "outbid" not in re_verdict.judge({**BASE, "judgment": 61_000})
    v = re_verdict.judge({**BASE, "judgment": 88_000, "price": 45_000,
                          "price_src": "typed by you"})
    assert "outbid" not in v and "outbid" not in v["line"]  # a typed price is the price


def test_home_ranks_a_winnable_buy_above_a_bigger_one_youd_be_outbid_on(monkeypatch):
    big = {"call": "BUY", "profit": 90_000, "outbid": True, "missing": []}
    small = {"call": "BUY", "profit": 30_000, "missing": []}
    monkeypatch.setattr(simple, "_verdicts", lambda *a: [big, small])
    assert simple._deals(None, None, [], date(2026, 12, 12))["deals"] == [small, big]

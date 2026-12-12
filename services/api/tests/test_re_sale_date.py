"""ADR-233: a sheriff-sale lead whose sale date has passed is not a BUY (there is nothing
left to bid on until Steady types a new date), and a BUY says when the sale is."""

from datetime import date

from test_re_verdict import BASE

from jackson_api import re_verdict

TODAY = date(2026, 12, 12)


def test_a_passed_sale_is_a_pass_that_says_how_to_bring_it_back():
    v = re_verdict.judge({**BASE, "judgment": 61_000, "sale_date": "2026-12-01",
                          "today": TODAY})
    assert v["call"] == "PASS" and v["sale_passed"] is True and v["profit"] is None
    assert v["line"] == ("PASS: 45 Pine Rd - its sheriff sale was Dec 1, 2026 and that date "
                         "has passed. If the sale was postponed, update the date and Jackson "
                         "checks it again.")


def test_a_buy_says_when_the_sale_is():
    v = re_verdict.judge({**BASE, "judgment": 61_000, "sale_date": "2026-12-20",
                          "today": TODAY})
    assert v["call"] == "BUY" and v["line"].endswith("Sheriff sale Dec 20, 2026 (in 8 days).")
    one = re_verdict.judge({**BASE, "sale_date": "2026-12-13", "today": TODAY})
    assert one["line"].endswith("(in 1 day).")
    now = re_verdict.judge({**BASE, "sale_date": "2026-12-12", "today": TODAY})
    assert now["call"] == "BUY" and now["line"].endswith("Sheriff sale is today.")


def test_a_typed_price_or_no_date_changes_nothing():
    plain = re_verdict.judge({**BASE, "today": TODAY})
    priced = re_verdict.judge({**BASE, "price": 45_000, "price_src": "typed by you",
                               "sale_date": "2026-12-01", "today": TODAY})
    assert plain["call"] == priced["call"] == "BUY"
    assert "Sheriff sale" not in plain["line"] and "sale_passed" not in priced


def test_for_lead_uses_the_lead_sale_date():
    ld = {"address": "45 PINE RD YORK PA 17401", "county": "York", "sale_date": "2026-11-30",
          "researched": "2026-12-01"}
    v = re_verdict.for_lead(ld, TODAY)
    assert v["call"] == "PASS" and "Nov 30, 2026" in v["line"]

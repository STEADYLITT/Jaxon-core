"""ADR-231: a sheriff lead whose own size isn't in the county record, but whose sold comps
record theirs, is sized like them (their median), and every number says so: the ARV source,
the rehab source, a risk line and low confidence. A sale-price ARV (Adams: no living areas)
is never 'high confidence'. Comps are faked: nothing reaches a real site."""

from datetime import UTC, datetime, timedelta

from test_county_comps import fake, geo

from jackson_api import re_hub, re_verdict


def _ahead(days: int) -> str:
    """A sheriff sale date `days` from today (UTC), so the lead stays an upcoming sale as
    the calendar moves on."""
    return (datetime.now(UTC).date() + timedelta(days=days)).strftime("%m/%d/%Y")


def _lead(owner_db, world, address, county, client):
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       f"sale date,address,judgment\n{_ahead(15)},{address},61000\n",
                       "sheriff", county)
    re_hub.research(owner_db, world.tenant_a, None, client=client)
    owner_db.commit()
    return next(ld for ld in (re_hub._lead(r) for r in re_hub._rows(owner_db, world.tenant_a))
                if ld["address"] == address)


def test_the_median_of_the_comps_that_record_a_size():
    assert re_hub.assumed_sqft([{"sqft": 1400}, {"sqft": 1380}, {"sqft": 6000}]) == 1400
    assert re_hub.assumed_sqft([{"sqft": 1400}, {"sqft": None}, {"sqft": 1500}]) is None
    assert re_hub.assumed_sqft([]) is None


def test_a_york_lead_with_no_size_on_record_gets_a_verdict_that_says_size_assumed(
        owner_db, world):
    ld = _lead(owner_db, world, "47 PINE RD YORK PA 17401", "York", fake())
    assert ld.get("sqft") is None  # its own size is still unknown, never made up
    assert ld["assumed_sqft"] == 1400 and ld["arv"]
    assert "assuming this house is about 1,400 sqft like them" in ld["arv_is"]
    assert ld["rehab_is"].endswith("on an assumed 1,400 sqft")
    v = re_verdict.for_lead(ld)
    assert v["call"] in ("BUY", "PASS") and v["confidence"] == "low"
    assert "size assumed about 1,400 sqft" in v["line"] and "(low confidence)" in v["line"]
    assert any(r.startswith("Size assumed: about 1,400 sqft") for r in v["risks"])
    assert v["max_offer"] == round(0.7 * ld["arv"] - ld["rehab"])


def test_a_lead_with_its_own_size_is_unchanged(owner_db, world):
    ld = _lead(owner_db, world, "45 PINE RD YORK PA 17401", "York", fake())
    assert ld["sqft"] == 1400 and not ld.get("assumed_sqft")
    v = re_verdict.for_lead(ld)
    assert v["confidence"] == "high" and "size assumed" not in v["line"]


def test_a_sale_price_arv_is_never_high_confidence(owner_db, world):
    ld = _lead(owner_db, world, "9 MAIN ST GETTYSBURG PA 17325", "Adams",
               fake(geo_body=geo("Adams")))
    assert ld["arv"] and ld["arv_basis"] == "sale_price"
    assert not ld.get("assumed_sqft")  # Adams records no living areas to size it by
    v = re_verdict.for_lead(ld)
    assert v["confidence"] != "high"

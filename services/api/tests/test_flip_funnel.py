"""ADR-191: the seller-lead funnel as drafts. A landing page with careful Pennsylvania
wording and no false claims, a lead form with unchecked text consent, follow-ups that
wait in Preview and are never sent by Jackson, and a plan (sized to the budget you
enter) of small tests with kill and scale rules from Steady's own numbers.
Nothing is published, sent or spent."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

from jackson_api import flip_funnel as ff
from jackson_api.preview import rules

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "191-flip-funnel"


def u(world, p):
    return f"/tenants/{world.tenant_a}/app/flip{p}"


def test_landing_page_is_a_noindex_draft_with_no_false_claims(client, world, make_token):
    r = client.get(u(world, "/funnel/landing.html"), headers=auth(make_token, world.alice))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.headers["x-robots-tag"] == "noindex, nofollow"
    page = r.text
    for s in ('<meta name="robots" content="noindex, nofollow">', "DRAFT: not published",
              "for our own account", "not your real estate agent",
              "usually below what the same house would sell for",
              "listing may get you more", "Act 52 of 2024", "[LICENSE DISCLOSURE",
              "Equal Housing Opportunity", "[CONFIRM BEFORE PUBLISHING", "[PRIVACY",
              "Draft form: it sends nothing yet", "no obligation"):
        assert s in page, s
    low = ff.page_text().lower()
    assert not [c for c in ff.NO_CLAIMS if c in low]
    assert "action=" not in page  # the form posts nowhere
    # the consent box is separate, unchecked, and not a condition of the offer
    ck = next(f for f in ff.FORM if f["type"] == "checkbox")
    assert ck["checked"] is False and not ck["required"]
    assert "not required to get an offer" in ck["label"] and "STOP" in ck["label"]
    assert 'type="checkbox" name="sms_consent">' in page  # no `checked`


def test_followups_wait_in_preview_and_are_never_sent(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(u(world, "/funnel/followups"), headers=h).json()
    assert r["added"] == 6 and "never sends" in r["note"]
    assert client.post(u(world, "/funnel/followups"), headers=h).json()["added"] == 0
    pv = client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()["items"]
    mine = [i for i in pv if i["title"].startswith("Seller follow-up")]
    assert len(mine) == 6
    for i in mine:
        no = client.post(f"/tenants/{world.tenant_a}/content/{i['id']}/post", headers=h,
                         json={})
        assert no.status_code == 409 and no.json()["detail"]["code"] == "email_is_yours"
    for kind, _, _, body in ff.FOLLOWUPS:
        if kind == "text":
            assert "Reply STOP" in body and len(body) <= 320
        else:
            assert "[Unsubscribe line and your mailing address" in body
        assert all(x["ok"] for x in rules(body, False, "email", [])
                   if x["rule"] != "Real link (not a placeholder)")


def test_plan_splits_50k_into_small_tests_with_rules():
    p = ff.plan(50_000, 30_000)
    assert p["round1"] == 10_000 and p["reserve"] == 40_000
    assert p["max_cost_per_contract"] == 3_000
    assert [t["key"] for t in p["tests"]] == ["mail", "ppc", "social", "d4d", "calls"]
    assert sum(t["budget"] for t in p["tests"]) == 10_000
    assert all("Stop when" in t["kill"] and "double" in t["scale"] for t in p["tests"])
    assert p["profit_is"] == "your estimate"


def test_verdicts_come_from_recorded_spend_and_results(client, world, make_token):
    h = auth(make_token, world.alice)
    f = client.get(u(world, "/funnel"), headers=h).json()
    assert {v["verdict"] for v in f["verdicts"]} == {"not started"}
    assert f["plan"]["budget"] == 0 and f["plan"]["saved"] is False
    client.put(u(world, "/marketing"), headers=h, json={"budget": 50000})
    for amt, test in ((3000, "mail"), (2500, "ppc"), (900, "social"), (1600, "d4d")):
        client.post(u(world, "/marketing/spend"), headers=h,
                    json={"amount": amt, "what": f"{test} round 1", "test": test})
    r = client.put(u(world, "/funnel/plan"), headers=h, json={
        "budget": 50_000, "profit_per_deal": "30,000", "results": {
            "mail": {"leads": 12, "appointments": 4, "contracts": 1},
            "ppc": {"leads": 6, "appointments": 1, "contracts": 0},
            "d4d": {"leads": 3, "appointments": 1, "contracts": 0}}})
    assert r.status_code == 200, r.text
    v = {x["key"]: x for x in r.json()["verdicts"]}
    assert v["mail"]["verdict"] == "scale" and v["mail"]["cost_per_contract"] == 3_000
    assert v["ppc"]["verdict"] == "kill" and "no contract" in v["ppc"]["why"]
    assert v["social"]["verdict"] == "keep testing"
    assert v["d4d"]["verdict"] == "kill"  # $1,600 of $1,500 spent, 1 appointment
    assert v["calls"]["verdict"] == "not started"
    r = client.put(u(world, "/funnel/plan"), headers=h, json={"profit_per_deal": 20000})
    v = {x["key"]: x for x in r.json()["verdicts"]}
    assert v["mail"]["verdict"] == "watch"  # $3,000 > 10% of $20,000
    assert r.json()["plan"]["results"]["mail"]["contracts"] == 1  # results kept


@pytest.mark.parametrize("bad", [{"budget": -5}, {"profit_per_deal": "lots"},
                                 {"results": {"tv": {"leads": 1}}},
                                 {"results": {"mail": {"leads": -1}}}])
def test_bad_plan_input(client, world, make_token, bad):
    r = client.put(u(world, "/funnel/plan"), headers=auth(make_token, world.alice), json=bad)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_input"


def test_viewer_cannot_change_the_funnel(client, world, make_token):
    carol = auth(make_token, world.carol)
    assert client.get(u(world, "/funnel"), headers=carol).status_code == 200
    assert client.post(u(world, "/funnel/followups"), headers=carol).status_code == 403
    assert client.put(u(world, "/funnel/plan"), headers=carol,
                      json={"budget": 50000}).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_funnel_on_the_card(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#flip186 .fl-fn-save")
        page.click("#flip186 .fl-fn-fu")
        page.wait_for_selector("text=6 follow-up draft(s) in Preview. Jackson never sends them.")
        page.fill("#flip186 .fl-fn-profit", "30000")
        page.fill("#flip186 input[aria-label='mail contracts']", "1")
        page.click("#flip186 .fl-fn-save")
        page.wait_for_selector("text=Plan saved. Nothing was spent or launched.")
        page.locator("#flip186 .fl-funnel").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

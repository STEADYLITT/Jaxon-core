"""ADR-228: every deal gets one line: BUY, PASS or MAYBE, with ARV, rehab (an estimate),
max offer, profit, confidence and the comps, every number with its source. Home shows the
top 5 BUYs; Send to investor shows a preview first and sends only on Approve and send.
Comps are faked (test_county_comps' York records): nothing reaches a real site."""

from datetime import UTC, datetime, timedelta

from conftest import auth
from test_county_comps import fake

from jackson_api import flip_research as fr
from jackson_api import re_hub, re_verdict

COMPS = [{"address": f"{n} PINE RD", "sale_price": p, "sale_date": "2026-11-12",
          "sqft": 1400, "distance": 0.2} for n, p in ((10, 210000), (12, 196000),
                                                     (14, 224000), (16, 182000), (18, 238000))]
BASE = {"address": "45 Pine Rd, York, PA 17401", "county": "York", "arv": 210_000,
        "arv_low": 196_000, "arv_high": 224_000, "arv_src": "ESTIMATE from 5 public sold comps",
        "arv_date": "2026-12-12", "comps": COMPS, "rehab": 70_000,
        "rehab_src": "ESTIMATE: mid scope at $50/sqft"}


def _ahead(days: int) -> str:
    """A sheriff sale date `days` from today (UTC), so the lead stays an upcoming sale as
    the calendar moves on."""
    return (datetime.now(UTC).date() + timedelta(days=days)).strftime("%m/%d/%Y")


def test_a_sheriff_lead_with_good_comps_is_a_buy_with_a_max_bid():
    v = re_verdict.judge({**BASE, "judgment": 61_000})
    assert v["call"] == "BUY" and v["max_offer"] == 77_000
    assert v["line"].startswith("BUY: 45 Pine Rd - ARV $210,000, rehab $70,000 (estimate), "
                                "max offer $77,000, profit about $")
    assert "bid no more" in v["line"] and "(high confidence)" in v["line"]
    assert "Comps: 5 sold nearby (county sale records): 10 Pine Rd $210,000 Nov 12, 2026, " \
           "0.2 mi" in v["line"]
    assert v["profit"] >= re_verdict.MIN_PROFIT
    assert "a lien, not a price" in v["risks"][0]  # the judgment is never the price
    assert v["numbers"]["arv"]["source"].startswith("ESTIMATE") and v["numbers"]["arv"]["date"]
    assert v["numbers"]["rehab"]["source"].startswith("ESTIMATE")
    assert "price" not in v["numbers"]


def test_pass_says_why():
    v = re_verdict.judge({**BASE, "price": 150_000, "price_src": "the lead list"})
    assert v["call"] == "PASS" and "asking $150,000 is over the $77,000 max offer" in v["line"]
    v = re_verdict.judge({**BASE, "rehab": 160_000})
    assert v["call"] == "PASS" and "the rehab ($160,000) eats the ARV" in v["line"]
    v = re_verdict.judge({**BASE, "price": 70_000, "arv": 100_000, "rehab": 0})
    assert v["call"] == "PASS" and "is under $20,000" in v["line"]


def test_maybe_says_exactly_what_is_missing_and_never_makes_a_number_up():
    v = re_verdict.judge({**BASE, "arv": None, "comps": [], "why_no_arv": "RentCast refused "
                          "the key (401): RENTCAST_API_KEY in Railway is wrong."})
    assert v["call"] == "MAYBE" and v["max_offer"] is None and v["profit"] is None
    assert "ARV: RentCast refused the key (401)" in v["line"]
    v = re_verdict.judge({**BASE, "rehab": None})
    assert v["call"] == "MAYBE" and "Rehab: needs the living area (sqft)" in v["line"]


def test_rentcast_comps_are_listings_and_cap_the_confidence():
    v = re_verdict.judge({**BASE, "paid": True,
                          "market_value": {"value": 230_000, "source": "RentCast",
                                           "date": "2026-12-12"}})
    assert "nearby listing(s), asking prices (RentCast)" in v["line"]
    assert "sold" not in v["line"].split("Comps:")[1]
    assert v["confidence"] == "low"  # ARV under the as-is value: say so
    assert any("under RentCast's as-is value ($230,000)" in r for r in v["risks"])
    assert v["numbers"]["market_value"]["source"] == "RentCast"


def _york_lead(owner_db, world):
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       f"sale date,address,judgment\n{_ahead(15)},45 PINE RD YORK PA 17401,"
                       "61000\n", "sheriff", "York")
    assert re_hub.research(owner_db, world.tenant_a, None, client=fake())["arv_found"] == 1
    owner_db.commit()


def test_home_shows_the_buys_and_sends_only_after_the_preview(client, owner_db, world,
                                                             make_token, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    _york_lead(owner_db, world)
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/simple"
    b = client.get(u, headers=h).json()
    assert b["verdicts"]["buy"] == 1 and len(b["deals"]) == 1
    d = b["deals"][0]
    assert d["call"] == "BUY" and d["line"].startswith("BUY: 45 Pine Rd - ") and d["profit"] > 0
    assert d["max_offer"] == round(0.7 * 210_000 - 70_000)
    assert b["best"][0]["call"] == "BUY" and b["best"][0]["line"] == d["line"]
    # the preview saves and sends nothing
    p = client.get(f"{u}/deals/{d['key']}/preview", headers=h).json()
    assert p["call"] == "BUY" and p["gate"]["passed"] is False
    assert any(s.startswith("Most to pay: $77,000") for s in p["investor_sees"])
    assert any("ARV: $210,000 (ESTIMATE" in s for s in p["investor_sees"])
    assert "Approve and send" in p["rule"]
    assert client.get(f"/tenants/{world.tenant_a}/app/flip/deals", headers=h).json()[
        "deals"] == []
    # her protected return says no at a $77,000 bid: the preview says so before any tap,
    # and Approve and send creates and sends nothing
    assert p["can_send"] is False and "protected return says no" in p["why_not"]
    r = client.post(f"{u}/deals/{d['key']}/send", headers=h)
    assert r.status_code == 422 and "protected return" in r.text
    assert client.get(f"/tenants/{world.tenant_a}/app/flip/deals", headers=h).json()[
        "deals"] == []


def test_a_typed_address_that_passes_goes_to_her_portal_on_approve(client, world,
                                                                    make_token, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    h = auth(make_token, world.alice)
    t = f"/tenants/{world.tenant_a}"
    r = client.post(f"{t}/app/re/intake", headers=h,
                    json={"address": "45 Pine Road, York, PA 17401", "asking_price": 45000,
                          "sqft": 1400, "scope": "cosmetic"})
    assert r.status_code == 201, r.text
    b = client.get(f"{t}/app/simple", headers=h).json()
    d = next(x for x in b["deals"] if x["kind"] == "property")
    assert d["call"] == "BUY" and "at $45,000" in d["line"]
    p = client.get(f"{t}/app/simple/deals/{d['key']}/preview", headers=h).json()
    assert p["can_send"], p
    assert any(s.startswith("Price: $45,000 (typed by you)") for s in p["investor_sees"])
    r = client.post(f"{t}/app/simple/deals/{d['key']}/send", headers=h)
    assert r.status_code == 200, r.text
    o = r.json()  # Approve says what it did, in order, so the tap never looks like nothing
    assert o["done"][0].startswith("Opened the property record for 45 Pine Road")
    assert o["done"][1] == "Put it on the Deal Desk at $45,000."
    assert "INVESTOR_PORTAL" in o["done"][2] and "Railway" in o["done"][2]  # names only
    assert o["next"] and "nothing is sent" in o["next"][0]
    deals = client.get(f"{t}/app/flip/deals", headers=h).json()["deals"]
    assert len(deals) == 1 and deals[0]["portal_share"] is True
    assert deals[0]["inputs"]["asking_price"] == 45_000
    assert all(x["key"] != d["key"] for x in r.json()["board"]["deals"])  # now a deal


def test_a_maybe_cannot_be_sent(client, owner_db, world, make_token):
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       f"sale date,address,judgment\n{_ahead(15)},1 FRONT ST HARRISBURG PA 17101,"
                       "50000\n", "sheriff", "Dauphin")
    owner_db.commit()
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/simple"
    b = client.get(u, headers=h).json()
    assert b["deals"] == [] and b["verdicts"]["maybe"] == 1
    assert b["verdicts"]["top_missing"][0][0].startswith("ARV:")
    key = f"lead:{b['best'][0]['id']}"
    p = client.get(f"{u}/deals/{key}/preview", headers=h).json()
    assert p["can_send"] is False and "MAYBE" in p["why_not"]
    r = client.post(f"{u}/deals/{key}/send", headers=h)
    assert r.status_code == 422 and "only BUY" in r.text
    assert client.get(f"{u}/deals/lead:nope/preview", headers=h).status_code == 404


def test_the_desk_check_gives_the_one_line(client, world, make_token, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    h = auth(make_token, world.alice)
    d = client.post(f"/tenants/{world.tenant_a}/app/re/desk/check", headers=h,
                    json={"address": "45 Pine Road, York, PA 17401",
                          "asking_price": 70000}).json()
    assert d["call"]["call"] == "BUY" and d["call"]["line"].startswith("BUY: 45 Pine Road")
    assert "at $70,000" in d["call"]["line"]
    assert d["call"]["numbers"]["price"]["source"] == "you typed it"


def test_phone_home_shows_a_buy_card_and_its_preview(client, world, make_token,
                                                     monkeypatch):
    from test_console_ui import console

    monkeypatch.setattr(fr, "_client", lambda: fake())
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/app/re/intake", headers=h,
                json={"address": "45 Pine Road, York, PA 17401", "asking_price": 45000,
                      "sqft": 1400, "scope": "cosmetic"})
    with console(client, world, make_token(world.alice),
                 viewport={"width": 390, "height": 844}) as (page, errors):
        page.evaluate("location.hash = 'start'")
        page.wait_for_selector("#s44-best .s44-buy .s44-verdict.v-buy")
        assert page.locator("#s44-best .s44-buy").first.inner_text().count("BUY: 45 Pine Road")
        assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1
        page.locator("#s44-best .s44-buy button:has-text('Send to investor')").first.click()
        page.wait_for_selector(".s44-preview :text('Preview: what the investor sees')")
        assert page.is_visible(".s44-preview li:has-text('Price: $45,000')")
        page.click(".s44-approve")
        page.wait_for_selector("#toast44:has-text('her portal')")
        page.wait_for_selector("#s44-done li:has-text('Put it on the Deal Desk at $45,000')")
        page.wait_for_selector("#s44-best .s44-buy", state="detached")  # a deal now
        assert errors == [], errors


def test_work_it_up_turns_a_maybe_into_a_call_on_the_spot(client, owner_db, world,
                                                         make_token):
    """Steady, Dec 16: "I hit find a deal ... then I hit approve and then nothing happens."
    A list lead is a MAYBE until it has an ARV and a rehab. Work it up takes the two
    numbers on the Home card: ARV and the size, and the same mid-scope rehab estimate the
    daily run makes gives a BUY or PASS right away."""
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       f"sale date,address,judgment\n{_ahead(15)},45 PINE RD YORK PA 17401,"
                       "61000\n", "sheriff", "York")
    owner_db.commit()
    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app"
    card = client.get(f"{u}/simple", headers=h).json()["best"][0]
    assert card["call"] == "MAYBE" and card["arv"] is None and card["sqft"] is None
    assert any(m.startswith("ARV:") for m in card["missing"])
    assert any(m.startswith("Rehab:") for m in card["missing"])
    r = client.put(f"{u}/re/hub/leads/{card['id']}", headers=h,
                   json={"arv": "210,000", "sqft": "1400"})
    assert r.status_code == 200, r.text
    b = client.get(f"{u}/simple", headers=h).json()
    now = next(x for x in b["best"] if x["id"] == card["id"])
    assert now["call"] == "BUY" and now["max_offer"] == 77_000, now["line"]
    assert now["rehab"] == 70_000 and now["missing"] == []
    d = next(x for x in b["deals"] if x["id"] == card["id"])
    assert d["numbers"]["rehab"]["source"] == ("ESTIMATE: mid scope at $50/sqft on the size "
                                               "you typed")
    # his own rehab number wins over the estimate, and is labelled as his
    client.put(f"{u}/re/hub/leads/{card['id']}", headers=h, json={"rehab": 150_000})
    b = client.get(f"{u}/simple", headers=h).json()
    now = next(x for x in b["best"] if x["id"] == card["id"])
    assert now["call"] == "PASS" and now["rehab"] == 150_000
    lead = next(x for x in re_hub.hub(owner_db, world.tenant_a)["leads"]
                if x["id"] == card["id"])
    assert lead["rehab_is"] == "your number"


def test_home_says_why_no_lead_becomes_a_buy(client, owner_db, world, make_token,
                                            monkeypatch):
    """Dec 16 on the live app: RentCast answered 403 (the key isn't on an active API plan),
    so all 466 leads sat at MAYBE and the Home only listed them. Now the Home says so, with
    the exact fix and the Railway variable names (never a value)."""
    from jackson_api import rentcast_comps

    h = auth(make_token, world.alice)
    u = f"/tenants/{world.tenant_a}/app/simple"
    monkeypatch.delenv("RENTCAST_API_KEY", raising=False)
    k = client.get(u, headers=h).json()["blocker"]
    assert k["key"] == "rentcast_off" and "RENTCAST_API_KEY" in k["vars"]
    monkeypatch.setenv("RENTCAST_API_KEY", "test-key")
    monkeypatch.setenv("RENTCAST_MONTHLY_CALLS", "50")
    assert client.get(u, headers=h).json()["blocker"] is None  # set and no problem seen
    rentcast_comps.note_result(owner_db, world.tenant_a, {
        "code": 403, "kind": "config", "line": "RentCast said no (403: The provided API key "
        "is not associated with an active API subscription.)"})
    owner_db.commit()
    r = client.get(u, headers=h)
    k = r.json()["blocker"]
    assert k["key"] == "rentcast_refused" and k["test"] is True
    assert "active API subscription" in k["line"] and k["since"].startswith("today")
    assert any("app.rentcast.io" in f for f in k["fix"])
    assert any("RENTCAST_MONTHLY_CALLS" in f for f in k["fix"])
    assert "Work it up" in k["meanwhile"]
    assert "test-key" not in r.text  # names only
    rentcast_comps.note_result(owner_db, world.tenant_a, None)  # a good lookup clears it
    owner_db.commit()
    assert client.get(u, headers=h).json()["blocker"] is None


"""ADR-227: Jackson finds the comps by itself, and when RentCast says no, the screen says
exactly why. Any typed address is placed by the Census Bureau's geocoder (town, county,
state, ZIP). A sheriff sale judgment is a lien line, never the price. Every answer here is
faked: tests never reach RentCast or the Census Bureau."""

import json
from datetime import UTC, datetime, timedelta

import httpx
from conftest import auth
from test_county_comps import RENTCAST, fake

from jackson_api import county_comps as cc
from jackson_api import flip_research as fr
from jackson_api import re_hub, rentcast_comps

T = "Public_AR_Current"


def rc(status=200, body=None, seen=None, geo_matches=None):
    """RentCast answering `status` (with `body`), the geocoder answering `geo_matches`."""
    def h(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if seen is not None:
            seen.append(url)
        if "api.rentcast.io" in url:
            if status == "down":
                raise httpx.ConnectError("no route")
            return httpx.Response(status, json=body if body is not None else RENTCAST)
        if "geocoding.geo.census.gov" in url:
            return httpx.Response(200, json={"result": {"addressMatches": geo_matches(req)
                                                        if geo_matches else []}})
        raise AssertionError(f"unexpected call {url}")
    return httpx.Client(transport=httpx.MockTransport(h))


def match(addr, county, state="42", city="CAMP HILL", zip_="17011"):
    return {"matchedAddress": addr, "coordinates": {"x": -76.9, "y": 40.2},
            "addressComponents": {"city": city, "state": "PA" if state == "42" else "OH",
                                  "zip": zip_},
            "geographies": {"Counties": [{"BASENAME": county, "STATE": state}]}}


def on(monkeypatch, calls="10"):
    monkeypatch.setenv("RENTCAST_API_KEY", "test-key")
    monkeypatch.setenv("RENTCAST_MONTHLY_CALLS", calls)


# --- what RentCast's answer means ---

def test_each_rentcast_answer_is_explained_in_plain_words(monkeypatch):
    on(monkeypatch)
    e = rentcast_comps.explain(httpx.Response(401, json={"message": "Invalid key test-key"}))
    assert e["code"] == 401 and e["kind"] == "config" and e["retry"]
    assert "RENTCAST_API_KEY" in e["line"] and "test-key" not in e["line"]  # never the key
    assert "[key]" in e["message"]
    e = rentcast_comps.explain(httpx.Response(429, json={"message": "Monthly limit"}))
    assert e["kind"] == "busy" and "Monthly limit" in e["line"]
    e = rentcast_comps.explain(httpx.Response(404, json={}))
    assert e["kind"] == "address" and not e["retry"] and "no record" in e["line"]
    e = rentcast_comps.explain(httpx.Response(503, text="oops"))
    assert e["kind"] == "server" and e["retry"]
    for code in (402, 403):
        assert rentcast_comps.explain(httpx.Response(code, json={}))["kind"] == "config"


def test_a_key_pasted_with_quotes_or_spaces_still_works(monkeypatch):
    monkeypatch.setenv("RENTCAST_API_KEY", '  "test-key" \n')
    assert rentcast_comps.key() == "test-key"


def test_a_failed_lookup_carries_the_code_not_just_the_exception_name(monkeypatch):
    on(monkeypatch)
    c = rentcast_comps.comps("1 Front St, Harrisburg, PA 17101", None,
                             rc(401, {"message": "Unauthorized"}))
    assert c["error"]["code"] == 401 and "HTTPStatusError" not in c["note"]
    c = rentcast_comps.comps("1 Front St, Harrisburg, PA 17101", None, rc("down"))
    assert c["error"]["kind"] == "busy" and c["error"]["retry"]


# --- the daily research: stop on a settings problem, retry later, never spend the month ---

def _ahead(days: int) -> str:
    """A sale date `days` from today (UTC, as research() orders), so the order test never
    turns into a past-date test as the calendar moves on."""
    return (datetime.now(UTC).date() + timedelta(days=days)).strftime("%m/%d/%Y")


SHERIFF = ("sale date,address,judgment\n"
           f"{_ahead(12)},1 FRONT ST HARRISBURG PA 17101,61000\n"
           f"{_ahead(6)},3 FRONT ST HARRISBURG PA 17101,52000\n")


def test_a_wrong_key_stops_the_run_and_the_leads_wait_for_a_retry(owner_db, world,
                                                                  monkeypatch):
    on(monkeypatch)
    t = world.tenant_a
    re_hub.import_rows(owner_db, t, None, SHERIFF, "sheriff", "Dauphin")
    seen = []
    r = re_hub.research(owner_db, t, None, client=rc(401, {"message": "Unauthorized"},
                                                     seen=seen))
    assert r["looked_up"] == 1 and r["arv_found"] == 0  # one call, then it stopped
    assert "RENTCAST_API_KEY" in r["stopped"]
    assert len([u for u in seen if "rentcast" in u]) == 1
    assert "3+FRONT+ST" in seen[0]  # the soonest sale went first
    err = rentcast_comps.last_error(owner_db, t)
    assert err["code"] == 401 and err["kind"] == "config"
    assert "Last problem" in rentcast_comps.status(owner_db, t)["line"]
    leads = re_hub.hub(owner_db, t)["leads"]
    assert not any(ld.get("researched") for ld in leads)  # nothing marked done

    # Steady fixes the key: the next run fills both and clears the problem
    r = re_hub.research(owner_db, t, None, client=rc(200))
    assert r == {"looked_up": 2, "arv_found": 2}
    assert rentcast_comps.last_error(owner_db, t) is None
    ld = re_hub.hub(owner_db, t)["leads"][0]
    assert ld["arv"] == 210_000 and ld["market_value"]["value"] == 215_000
    assert "RentCast" in ld["market_value"]["source"] and ld["market_value"]["date"]
    assert ld["comps"][0]["distance"] == 0.2 and "RentCast" in ld["comps"][0]["source"]
    assert ld["judgment"] in (61_000, 52_000)  # kept as the lien, not touched
    owner_db.rollback()


def test_leads_that_failed_the_old_way_are_tried_again(owner_db, world, monkeypatch):
    on(monkeypatch)
    t = world.tenant_a
    re_hub.import_rows(owner_db, t, None, SHERIFF, "sheriff", "Dauphin")
    for row in re_hub._rows(owner_db, t):
        body = json.loads(row.content)
        body |= {"researched": "2026-12-10", "research_note": "RentCast didn't answer "
                 "(HTTPStatusError). Type the ARV from Akeem's comps."}
        row.content = json.dumps(body)
    owner_db.flush()
    assert re_hub.research(owner_db, t, None, client=rc(200))["arv_found"] == 2
    owner_db.rollback()


def test_an_address_rentcast_does_not_know_is_skipped_not_retried(owner_db, world,
                                                                  monkeypatch):
    on(monkeypatch)
    t = world.tenant_a
    re_hub.import_rows(owner_db, t, None, SHERIFF, "sheriff", "Dauphin")
    r = re_hub.research(owner_db, t, None, client=rc(404, {}))
    assert r == {"looked_up": 2, "arv_found": 0}  # both tried, no stop
    assert all(ld.get("researched") for ld in re_hub.hub(owner_db, t)["leads"])
    assert rentcast_comps.last_error(owner_db, t) is None  # not a settings problem
    owner_db.rollback()


# --- any address: the geocoder fills in town, county, state and ZIP ---

def two_states(req):
    q = str(req.url)
    if "street=" in q or "PA" in q:
        return [match("4109 GETTYSBURG RD, NEW OXFORD, PA, 17350", "Adams", city="NEW OXFORD",
                      zip_="17350"),
                match("4109 GETTYSBURG RD, CAMP HILL, PA, 17011", "Cumberland")]
    return []


def test_a_bare_street_is_placed_in_steadys_counties():
    seen = []
    loc = fr.place("4109 gettysburg rd", rc(seen=seen, geo_matches=two_states))
    assert loc["county"] == "Cumberland" and loc["state"] == "PA" and loc["zip"] == "17011"
    assert loc["matched"] == "4109 Gettysburg Rd, Camp Hill, PA 17011"
    assert cc.pretty("1 MAIN ST, YORK, PA, 17401") == "1 Main St, York, PA 17401"
    assert fr.place("1 Nowhere Ln", rc()) is None  # can't place it: nothing guessed


def test_typing_just_a_street_adds_the_property(client, world, make_token, monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: rc(geo_matches=two_states))
    h = auth(make_token, world.alice)
    r = client.post(f"/tenants/{world.tenant_a}/app/re/intake/manual", headers=h,
                    json={"address": "4109 gettysburg rd", "deal_source": "manual"})
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["deal"] is None and o["gate"] is None
    assert o["property"]["address"] == "4109 Gettysburg Rd, Camp Hill, PA 17011"
    assert o["property"]["county"] == "Cumberland"
    # the Research box takes the same bare street
    r = client.post(f"/tenants/{world.tenant_a}/app/re/intake", headers=h,
                    json={"address": "4109 gettysburg rd"})
    assert r.status_code == 201 and r.json()["properties"][0]["county"] == "Cumberland"


def test_a_typed_address_gets_rentcast_comps_and_the_market_value(client, world,
                                                                  make_token, monkeypatch):
    on(monkeypatch)
    monkeypatch.setattr(fr, "_client", lambda: rc(geo_matches=two_states))
    h = auth(make_token, world.alice)
    o = client.post(f"/tenants/{world.tenant_a}/app/re/intake", headers=h,
                    json={"address": "4109 gettysburg rd"}).json()["properties"][0]
    assert o["research"]["mode"].startswith("PAID: RentCast")
    assert len(o["research"]["comps"]) == 5
    assert o["research"]["market_value"]["value"] == 215_000


# --- the sheriff judgment is a lien line, never the price ---

def test_the_judgment_is_a_lien_not_the_asking_price(client, owner_db, world, make_token,
                                                     monkeypatch):
    monkeypatch.setattr(fr, "_client", lambda: fake())
    re_hub.import_rows(owner_db, world.tenant_a, None,
                       "sale date,address,judgment\n12/14/2026,45 PINE RD YORK PA 17401,"
                       "60000\n", "sheriff", "York")
    owner_db.commit()
    h = auth(make_token, world.alice)
    d = client.post(f"/tenants/{world.tenant_a}/app/re/desk/check", headers=h,
                    json={"address": "45 Pine Rd, York, PA 17401"}).json()
    assert d["asking"] is None, d
    assert d["lien"]["amount"] == 60_000 and "not a price" in d["lien"]["line"]
    assert d["max_offer"] == round(0.7 * 210_000 - 70_000), d
    assert d["headline"].startswith("Pay no more than")


def test_the_rentcast_test_button_shows_the_code_and_cause(client, world, make_token,
                                                           monkeypatch):
    h = auth(make_token, world.alice)
    url = f"/tenants/{world.tenant_a}/app/re/desk/rentcast-test"
    monkeypatch.delenv("RENTCAST_API_KEY", raising=False)
    o = client.post(url, headers=h, json={}).json()
    assert o["ok"] is False and o["code"] is None  # off: says so, calls nothing
    on(monkeypatch)
    monkeypatch.setattr(rentcast_comps, "_client", lambda: rc(401, {"message": "Unauthorized"}))
    o = client.post(url, headers=h, json={"address": "1 Front St, Harrisburg, PA"}).json()
    assert o["ok"] is False and o["code"] == 401 and "RENTCAST_API_KEY" in o["line"]
    b = client.get(f"/tenants/{world.tenant_a}/app/re/desk", headers=h).json()
    assert "Last problem" in b["comps_source"]["rentcast"]["line"]
    monkeypatch.setattr(rentcast_comps, "_client", lambda: rc(200))
    o = client.post(url, headers=h, json={"address": "1 Front St, Harrisburg, PA"}).json()
    assert o["ok"] and o["comps"] == 5 and "One lookup used" in o["line"]
    b = client.get(f"/tenants/{world.tenant_a}/app/re/desk", headers=h).json()
    assert "Last problem" not in b["comps_source"]["rentcast"]["line"]
    assert b["comps_source"]["rentcast"]["used"] == 2

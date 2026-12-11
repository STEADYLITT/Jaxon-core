"""ADR-210: Real Estate is the default Home, the City is kept behind a switch (nothing
deleted), marketing is $0 until Steady enters a budget, and an optional % of each
Jackson sourcing service fee can fund it. Fixture numbers only."""

from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "210-re-home"
DEAL = {"address": "12 Market St, York, PA", "asking_price": 100_000, "arv": 240_000,
        "rehab": 40_000, "investor_terms": "flat", "wf": {"fee": 10_000, "return_pct": 15}}


def u(world, p, t=None):
    return f"/tenants/{t or world.tenant_a}/app{p}"


def test_city_is_off_by_default_and_the_switch_is_per_tenant(client, world, make_token):
    h = auth(make_token, world.alice)
    assert client.get(u(world, "/home"), headers=h).json()["views"] == {"city": False}
    r = client.put(u(world, "/views"), headers=h, json={"city": True})
    assert r.status_code == 200 and r.json() == {"city": True}
    assert client.get(u(world, "/home"), headers=h).json()["views"]["city"] is True
    bob = auth(make_token, world.bob)
    assert client.get(u(world, "/home", world.tenant_b), headers=bob).json()[
        "views"]["city"] is False
    carol = auth(make_token, world.carol)  # read-only member can't flip it
    assert client.put(u(world, "/views"), headers=carol, json={"city": False}).status_code == 403
    assert client.put(u(world, "/views"), headers=h, json={"city": "yes"}).status_code == 422
    # the City itself is not deleted: the page still serves
    assert client.get("/city").status_code == 200


def test_marketing_is_zero_until_entered_and_fees_can_fund_it(client, world, make_token):
    h = auth(make_token, world.alice)
    m = client.get(u(world, "/flip/board"), headers=h).json()["marketing"]
    assert m["budget"] == 0 and m["from_fees"] == 0 and not m["entered"]
    assert "none is assumed" in m["line"]
    f = client.get(u(world, "/flip/funnel"), headers=h).json()
    assert f["plan"]["budget"] == 0
    assert any("No marketing money is assumed" in x for x in f["plan"]["rules"])
    did = client.post(u(world, "/flip/deals"), headers=h, json=DEAL).json()["id"]
    client.put(u(world, "/flip/marketing"), headers=h, json={"fee_pct": 10})
    m = client.get(u(world, "/flip/board"), headers=h).json()["marketing"]
    assert m["fee_pct"] == 10 and m["from_fees"] == 0  # not under contract yet
    client.put(u(world, f"/flip/deals/{did}/stage"), headers=h, json={"stage": "under_contract"})
    m = client.get(u(world, "/flip/board"), headers=h).json()["marketing"]
    assert m["from_fees"] == 1_000 and m["total"] == 1_000 and m["remaining"] == 1_000
    assert "10% of Jackson sourcing service fees" in m["line"]
    client.put(u(world, "/flip/marketing"), headers=h, json={"budget": 2_000})
    m = client.get(u(world, "/flip/board"), headers=h).json()["marketing"]
    assert m["fee_pct"] == 10 and m["total"] == 3_000
    assert client.put(u(world, "/flip/marketing"), headers=h,
                      json={"fee_pct": 150}).status_code == 422


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_home_leads_with_real_estate_and_hides_the_city(client, world, make_token, where):
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#tab-home #re210")
        page.wait_for_selector("#tab-home #flip186")
        ids = page.evaluate("[...document.querySelectorAll('#tab-home > *')].map(e => e.id)")
        assert ids[0] == "re210"
        assert ids.index("flip186") < ids.index("other210")
        assert page.evaluate("document.body.dataset.city") == "off"
        assert not page.locator("#to-city").is_visible()
        page.locator("#views210").scroll_into_view_if_needed()
        page.click("#views210 .views-city input")
        page.wait_for_selector("body[data-city=on]")
        page.evaluate("window.scrollTo(0, 0)")
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}.png"))
        w = page.evaluate("document.documentElement.scrollWidth")
        assert w <= SIZES[where]["width"], w
        assert errors == [], errors

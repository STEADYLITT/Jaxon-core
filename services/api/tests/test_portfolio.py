"""ADR-177: the portfolio page of four Base44 demos. Steady fills the slots; every card is
labelled DEMO; text that reads as a client or a result is refused; empty slots stay
placeholders; the page is a noindex download."""

from html import escape
from pathlib import Path

import pytest
from conftest import auth
from test_console_ui import console
from test_marketing import sv

from jackson_api.portfolio import DEMO_LINE

SIZES = {"desktop": {"width": 1440, "height": 900}, "phone": {"width": 390, "height": 844}}
OUT = Path(__file__).resolve().parents[3] / "docs" / "console-shots" / "177-portfolio"
DEMO = {"name": "Barbershop booking", "url": "https://barber-demo.base44.app",
        "what": "Customers pick a barber and a time; the shop sees the day's list."}


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/marketing/portfolio{p}"


def test_empty_slots_are_placeholders_never_invented(client, world, make_token):
    h = auth(make_token, world.alice)
    s = client.get(url(world), headers=h).json()["slots"]
    assert [x["slot"] for x in s] == [1, 2, 3, 4] and not any(x["filled"] for x in s)
    page = client.get(url(world, ".html"), headers=h)
    assert page.status_code == 200 and "attachment" in page.headers["content-disposition"]
    assert page.headers["x-robots-tag"] == "noindex" and 'content="noindex,nofollow"' in page.text
    assert page.text.count("<span class=tag>DEMO</span>") == 4
    assert "[DEMO 4: name and link from Steady]" in page.text
    assert page.text.count(escape(DEMO_LINE)) == 4 and "DRAFT preview, not published" in page.text


def test_save_shows_demo_label_and_escapes(client, world, make_token, owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.put(url(world, "/1"), headers=h, json=DEMO)
    assert r.status_code == 200 and r.json()["slots"][0]["filled"]
    r = client.put(url(world, "/2"), headers=h, json={
        "name": "<script>x</script> Quote form", "url": "https://q.base44.app/?a=1&b=2",
        "what": ""})
    assert r.status_code == 200
    page = client.get(url(world, ".html"), headers=h).text
    assert "Barbershop booking" in page and "https://barber-demo.base44.app" in page
    assert "<script>" not in page and "&lt;script&gt;" in page and "a=1&amp;b=2" in page
    assert page.count("<span class=tag>DEMO</span>") == 4 and "[DEMO 3:" in page
    r = client.put(url(world, "/1"), headers=h, json={**DEMO, "name": "Barber v2"})
    s = r.json()["slots"]
    assert s[0]["name"] == "Barber v2" and sum(x["filled"] for x in s) == 2
    s = client.delete(url(world, "/2"), headers=h).json()["slots"]
    assert not s[1]["filled"]


@pytest.mark.parametrize("bad", [
    {"what": "Booked 40% more appointments"}, {"what": "Made $2,000 in a week"},
    {"what": "Our client loved it"}, {"what": "Increased revenue for the shop"},
    {"name": "Testimonial page"}, {"url": "http://x.base44.app"}, {"url": "not a link"},
    {"name": ""}])
def test_claims_and_bad_links_are_refused(client, world, make_token, bad):
    r = client.put(url(world, "/1"), headers=auth(make_token, world.alice),
                   json={**DEMO, **bad})
    assert r.status_code == 422
    assert client.get(url(world), headers=auth(make_token, world.alice)).json()[
        "slots"][0]["filled"] is False


def test_slots_and_roles(client, world, make_token):
    assert client.put(url(world, "/5"), headers=auth(make_token, world.alice),
                      json=DEMO).status_code == 404
    assert client.put(url(world, "/0"), headers=auth(make_token, world.alice),
                      json=DEMO).status_code == 404
    assert client.put(url(world, "/1"), headers=auth(make_token, world.carol),
                      json=DEMO).status_code == 403


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_portfolio_on_the_kit_card(client, world, make_token, owner_db, where):
    sv(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=SIZES[where]) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#kt175 .kt-demos li")
        assert page.locator("#kt175 .kt-demos li").count() == 4
        li = "#kt175 .kt-demos li[data-slot='1']"
        page.fill(f"{li} .kt-demo-name", DEMO["name"])
        page.fill(f"{li} .kt-demo-url", DEMO["url"])
        page.fill(f"{li} .kt-demo-what", "Doubled bookings")
        page.click(f"{li} .kt-demo-save")
        page.wait_for_selector("text=reads as a client or a result")
        page.fill(f"{li} .kt-demo-what", DEMO["what"])
        page.click(f"{li} .kt-demo-save")
        page.wait_for_selector("#kt175 .kt-demo-count:has-text('1 of 4 demos')")
        with page.expect_download() as d:
            page.click("#kt175 .kt-portfolio-dl")
        assert "Barbershop booking" in Path(d.value.path()).read_text()
        page.locator("#kt175 .kt-portfolio").scroll_into_view_if_needed()
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{where}-kit.png"), full_page=False)
        errs = [e for e in errors if "422" not in e]
        assert errs == [], errs


def test_offer_page_lists_filled_demos_labelled_demo(client, world, make_token):
    h = auth(make_token, world.alice)
    site = f"/tenants/{world.tenant_a}/app/marketing/site.html"
    before = client.get(site, headers=h).text
    assert "<h2>Demos</h2>" not in before and "tattoo shop" in before
    client.put(url(world, "/3"), headers=h, json={**DEMO, "what": ""})
    after = client.get(site, headers=h).text
    assert "<h2>Demos</h2>" in after and after.count("<b>DEMO</b>") == 1
    assert "Barbershop booking" in after and escape(DEMO_LINE) in after
    assert "Lana McKenna" in after  # the real-build placeholders stay separate


def test_week_card_asks_for_the_demos_until_all_four_are_in(client, world, make_token):
    h = auth(make_token, world.alice)
    week = client.get(f"/tenants/{world.tenant_a}/app/marketing", headers=h).json()["week"]
    ask = [x for x in week["items"] if "Base44 demos" in x["what"]]
    assert len(ask) == 1 and ask[0]["who"] == "you" and "0 of 4 done" in ask[0]["what"]
    for n in (1, 2, 3, 4):
        client.put(url(world, f"/{n}"), headers=h, json=DEMO)
    week = client.get(f"/tenants/{world.tenant_a}/app/marketing", headers=h).json()["week"]
    assert not any("Base44 demos" in x["what"] for x in week["items"])

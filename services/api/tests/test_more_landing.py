"""ADR-156: More opens on the first-sale page (with one-tap links to the rest of More),
and on a phone the ONE next step leads the other businesses. ADR-210: Real Estate is first
on Home on every screen."""

import os

import pytest
from conftest import auth
from test_console_ui import console
from test_whop import courses_biz

from jackson_api.worker import Worker

PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1440, "height": 900}
SHOTS = os.environ.get("CONSOLE_SHOTS")


@pytest.fixture()
def started(client, world, make_token, owner_db, maker, drain, monkeypatch):
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    courses_biz(owner_db, world, name="Steady Trades University")
    client.post(f"/tenants/{world.tenant_a}/app/reality/start",
                headers=auth(make_token, world.alice))
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()


def test_on_a_phone_the_next_step_is_first_on_home(client, world, make_token, started):
    with console(client, world, make_token(world.alice), viewport=PHONE) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#tab-home #next-top #next44")
        first = page.evaluate("document.querySelector('#tab-home').firstElementChild.id")
        assert first == "re210"  # ADR-210: Real Estate leads Home
        after = page.evaluate("document.querySelector('#other210').nextElementSibling.id")
        assert after == "next-top"  # the ONE next step leads the other businesses
        assert page.locator("#next44").count() == 1  # not shown twice
        assert page.locator("#reality44 #next44").count() == 0
        assert page.locator("#next44 .nx-go a").first.is_visible()
        if SHOTS:
            page.screenshot(path=f"{SHOTS}/phone-home-next-first.png")
        page.click("#next44 .nx-all")  # Every step -> the first-sale page
        page.wait_for_selector("body[data-tab=more]")
        for _ in range(25):  # the page keeps pulling the section up while it loads
            page.wait_for_timeout(200)
            if page.locator("#ready44").bounding_box()["y"] < 300:
                break
        assert page.locator("#ready44").bounding_box()["y"] < 300
        assert errors == [], errors


def test_on_desktop_other_businesses_open_with_overnight(client, world, make_token, started):
    with console(client, world, make_token(world.alice), viewport=DESKTOP) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#reality44 #next44")
        assert page.locator("#next-top").count() == 0
        first = page.evaluate("document.querySelector('#tab-home').firstElementChild.id")
        assert first == "re210"  # ADR-210
        after = page.evaluate("document.querySelector('#other210').nextElementSibling.id")
        assert after == "night49"
        assert errors == [], errors


@pytest.mark.parametrize("vp", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_more_opens_on_the_first_sale_page_with_links_to_the_rest(client, world, make_token,
                                                                 started, vp):
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#tab-home .c44")
        page.mouse.wheel(0, 3000)  # wherever Home was scrolled to...
        page.click("#tabs button[data-tab=more]")  # ...More opens at the top: first sale
        page.wait_for_selector("#fs-steps li")
        page.wait_for_timeout(400)
        assert page.evaluate("window.scrollY") < 5
        top = page.locator("#more223").bounding_box()["y"]
        assert top < 320, top  # ADR-223: the four big "everything else" buttons lead More
        visible = page.evaluate("""[...document.querySelectorAll('#dash > section')]
            .filter(e => e.offsetParent !== null)
            .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
            .slice(0, 2).map(e => e.id)""")
        assert visible == ["more223", "ready44"]  # then the first-sale page
        links = page.eval_on_selector_all("#more-jump a", "els => els.map(e => e.textContent)")
        assert links == ["Preview before posting", "Approvals", "Connections", "Payments",
                         "Whop webhook", "Proposed agents", "Global Stop",
                         "Teach Jackson your history"]
        page.click("#more-jump a:has-text('Connections')")
        page.wait_for_timeout(1300)
        assert abs(page.locator("#cx-h").bounding_box()["y"]) < 200  # scrolled to it
        if SHOTS:
            name = "phone" if vp is PHONE else "desktop"
            page.evaluate("location.hash = 'more'")
            page.wait_for_timeout(1500)
            page.screenshot(path=f"{SHOTS}/{name}-more-landing.png")
        assert errors == [], errors

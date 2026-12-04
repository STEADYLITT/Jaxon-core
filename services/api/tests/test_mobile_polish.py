"""ADR-150: phone polish of the Console and the City, found by a 390px crawl of every tab.
These keep it fixed: nothing past the right edge, empty-state lines read on one line, filter
chips wrap instead of hiding, and in the City list Jarvis is a corner button that never sits
on top of the rows."""

import os
from pathlib import Path

from city_shots import seed
from test_city_ui import city
from test_console_ui import console

SHOTS = os.environ.get("CITY_SHOTS")
PHONE = {"width": 390, "height": 844}
EDGE = """() => { const W = document.documentElement.clientWidth; const bad = [];
  for (const e of document.querySelectorAll('.chip44, .c44, .card44, li.quiet, p.quiet')) {
    const r = e.getBoundingClientRect();
    if (r.width && r.right > W + 1) bad.push(e.className + ':' + Math.round(r.right)); }
  return {sw: document.documentElement.scrollWidth, W, bad}; }"""


def _shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / name), full_page=True)


def test_console_every_tab_fits_a_phone(client, world, make_token, maker, owner_db, drain):
    seed(owner_db, world, maker)
    with console(client, world, make_token(world.alice), viewport=PHONE) as (page, errors):
        for tab in ["home", "ideas", "ops", "spend", "more"]:
            page.evaluate(f"location.hash = '{tab}'")
            if tab != "more":  # More is the classic page, always in the document
                page.wait_for_selector(f"#tab-{tab} > *", state="attached", timeout=15_000)
            page.wait_for_timeout(1200)
            r = page.evaluate(EDGE)
            assert r["sw"] <= r["W"] and not r["bad"], (tab, r)
            _shot(page, f"phone-console-{tab}.png")
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#tab-home .act44")
        page.wait_for_timeout(800)
        quiet = page.locator("#tab-home .act44 li.quiet")
        if quiet.count():  # "No work yet." reads on one line, not one word per line
            box = quiet.first.bounding_box()
            assert box["width"] > 200 and box["height"] < 60, box
        assert not errors, errors


def test_city_list_on_a_phone_keeps_jarvis_out_of_the_way(client, world, make_token, maker,
                                                          owner_db, drain):
    seed(owner_db, world, maker)
    with city(client, world, make_token(world.alice), device="iPhone 15") as (page, problems):
        page.dispatch_event("#list-toggle", "click")  # a DOM click: see the note below
        page.wait_for_selector(".list [data-hood-list]", timeout=60_000)
        page.wait_for_timeout(600)
        w = page.viewport_size["width"]
        core = page.locator("#jarvis-core").bounding_box()
        assert core["width"] < 100 and core["x"] > w / 2, core  # a small corner button
        assert not page.locator("#jarvis-core .jc-states").is_visible()
        assert not page.locator("#live-drawer").is_visible()
        assert not page.locator("footer.ticker").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth") <= w
        _shot(page, "phone-city-list.png")
        # Back to the City: Jarvis is the big orb again. The tap goes in as a DOM click: the
        # test browser draws the 3D city in software (~0.7 s a frame, slower on CI), and a
        # real input tap waits on those frames; that measures the test GPU, not the app.
        page.dispatch_event("#list-toggle", "click")
        page.wait_for_function(
            "() => document.querySelector('#jarvis-core')?.getBoundingClientRect().width > 100",
            timeout=60_000)
        assert page.locator("#jarvis-core .jc-states").is_visible()
        _shot(page, "phone-city.png")
        assert problems == [], problems

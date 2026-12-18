"""ADR-097: the QA crawl. The console and every City panel, desktop and phone, with real
seeded rows: no page errors, no failed API calls, and no sideways scrolling on a phone.
Writes full-page screenshots to QA_SHOTS when set."""

import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from city_shots import seed
from conftest import auth
from test_city_ui import until
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api.worker import Worker

EXE = os.environ.get("BROWSER_EXECUTABLE") or None
SHOTS = os.environ.get("QA_SHOTS")
PANELS = ["jaxon", "ceo", "factory", "board", "readiness", "livedata", "activity", "safety",
          "brain"]
TABS = ["start", "ceo", "galaxy", "home", "ideas", "ops", "spend", "more"]  # ADR-254
NEW_CARDS = {"start": ("#s44-find",), "galaxy": (".gx-tile",),
             "home": ("#night49", "#safe54"), "ideas": ("#review53",),
             "more": ("#rehearse-go", "#connections li[data-connector=social] .su51")}


@contextmanager
def browse(client, where):
    from playwright.sync_api import sync_playwright

    bad = []

    def proxy(route, request):
        path = request.url.split("://", 1)[1].split("/", 1)
        path = "/" + (path[1] if len(path) > 1 else "")
        r = client.request(request.method, path, content=request.post_data_buffer,
                           headers={k: v for k, v in request.headers.items()
                                    if k.lower() in ("authorization", "content-type")})
        if r.status_code >= 400 and "/admin/connectors/" not in path:
            bad.append(f"HTTP {r.status_code} {request.method} {path.split('?')[0]}")
        headers = {"content-type": r.headers.get("content-type", "text/plain")}
        if "content-security-policy" in r.headers:
            headers["content-security-policy"] = r.headers["content-security-policy"]
        route.fulfill(status=r.status_code, body=r.content, headers=headers)

    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox", "--use-gl=swiftshader",
                                                          "--enable-unsafe-swiftshader"])
        opts = dict(pw.devices["iPhone 15"]) if where == "phone" else {
            "viewport": {"width": 1440, "height": 900}}
        opts.pop("default_browser_type", None)
        page = b.new_context(**opts).new_page()
        page.on("pageerror", lambda e: bad.append(f"pageerror: {e}"))
        page.on("console", lambda m: bad.append(f"console: {m.text}")
                if m.type == "error" and "Failed to load resource" not in m.text else None)
        page.route("**/*", proxy)
        try:
            yield page, bad
        finally:
            b.close()


def overflow(page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


@pytest.fixture()
def rich(client, world, make_token, maker, owner_db, drain):
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=h,
                json={"idempotency_key": uuid.uuid4().hex})
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=h,
                json={"codes": ["BLACKFRIDAY"], "ends_at": "2030-01-01T00:00:00Z"})
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(5):
        w.run_once()
    return world


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_console_has_no_errors_or_sideways_scroll(client, rich, make_token, where):
    with browse(client, where) as (page, bad):
        page.goto("http://console.test/console#more")  # ADR-104: classic sections are under More
        page.fill("#token", make_token(rich.alice))
        page.fill("#tenant", str(rich.tenant_a))
        page.click("#go")
        page.wait_for_selector("#dash:not([hidden])")
        page.wait_for_selector("#wk-rows li")
        page.wait_for_selector("#fs-steps li")  # ADR-142: the first-sale check
        page.wait_for_selector("#payments li.pay-co")  # ADR-141: payments
        page.wait_for_timeout(1500)
        shot(page, f"{where}-console")
        assert overflow(page) <= 1, f"console scrolls sideways by {overflow(page)}px"
        for tab in TABS:  # every Jackson tab, with the same real rows
            page.evaluate(f"location.hash = '{tab}'")
            page.wait_for_selector(f"body[data-tab={tab}]")
            for sel in NEW_CARDS.get(tab, ()):  # Dec 5 (ADR-149 to 154): each new card
                page.wait_for_selector(sel, state="attached", timeout=15_000)
            page.wait_for_timeout(1500)
            shot(page, f"{where}-tab-{tab}")
            assert overflow(page) <= 1, f"{tab} scrolls sideways by {overflow(page)}px"
        # ADR-152: the TEST sale runs from the real page and says each step
        page.evaluate("location.hash = 'more'")
        page.wait_for_selector("body[data-tab=more]")
        page.locator("#rehearse-go").scroll_into_view_if_needed()
        page.click("#rehearse-go")
        page.wait_for_selector("#rehearse-steps li[data-step=not_counted]", timeout=15_000)
        assert overflow(page) <= 1, f"after the TEST sale: sideways by {overflow(page)}px"
    assert bad == [], bad


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_every_city_panel_opens_cleanly(client, rich, make_token, where):
    with browse(client, where) as (page, bad):
        page.goto("http://city.test/city")
        page.fill("#token", make_token(rich.alice))
        page.fill("#tenant", str(rich.tenant_a))
        page.click("#go")
        page.wait_for_selector(".hud")
        until(page, "window.__cityFlyTo !== undefined")
        for kind in PANELS:
            page.evaluate(f"window.__cityFlyTo({{kind: '{kind}'}})")
            page.wait_for_selector("[data-panel]", timeout=15_000)
            page.wait_for_timeout(1200)
            shot(page, f"{where}-city-{kind}")
            assert overflow(page) <= 1, f"{kind} scrolls sideways by {overflow(page)}px"
            page.evaluate("window.__cityFlyTo(null)")
            page.wait_for_timeout(300)
    assert bad == [], bad

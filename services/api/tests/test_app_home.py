"""ADR-104: the Jackson app's Home tab: Jackson's top message from real rows, KPI tiles
(real revenue, agents, ideas, waiting on your yes) and recent activity; tabs on phone and
desktop; the classic console stays under More."""

import pytest
from conftest import auth
from test_offer_push import whop_rows
from test_whop import courses_biz


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_home_is_real_rows(client, world, alice, owner_db):
    h = client.get(f"/tenants/{world.tenant_a}/app/home", headers=alice).json()
    k = {x["key"]: x for x in h["kpis"]}
    assert k["revenue"]["value"] is None and "no revenue source" in k["revenue"]["note"]
    assert k["yes"]["value"] == 0 and k["ideas"]["value"] == 0
    assert h["message"]["found"] == "No scan has run yet."
    assert h["message"]["recommend"].startswith("Run a scan")
    assert h["activity"] == []
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    k = {x["key"]: x for x in client.get(f"/tenants/{world.tenant_a}/app/home",
                                         headers=alice).json()["kpis"]}
    assert k["revenue"]["value"] is not None
    assert client.get(f"/tenants/{world.tenant_b}/app/home", headers=alice).status_code in (
        403, 404)


@pytest.mark.parametrize("vp", [{"width": 390, "height": 844}, {"width": 1440, "height": 900}])
def test_tabs_open_home_and_more_shows_the_classic_console(client, world, make_token, vp):
    from playwright.sync_api import sync_playwright
    from test_console_ui import EXE

    def proxy(route, request):
        path = request.url.removeprefix("http://console.test")
        r = client.request(request.method, path, content=request.post_data_buffer,
                           headers={k: v for k, v in request.headers.items()
                                    if k.lower() in ("authorization", "content-type")})
        headers = {"content-type": r.headers.get("content-type", "text/plain")}
        if "content-security-policy" in r.headers:
            headers["content-security-policy"] = r.headers["content-security-policy"]
        route.fulfill(status=r.status_code, body=r.content, headers=headers)

    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=EXE, args=["--no-sandbox"] if EXE else [])
        page = b.new_context(viewport=vp).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", proxy)
        page.goto("http://console.test/console")
        page.fill("#token", make_token(world.alice))
        page.fill("#tenant", str(world.tenant_a))
        page.click("#go")
        page.wait_for_selector("#tab-market .mk-form")  # ADR-258: opens on Marketing
        assert page.is_visible("#tabs button[data-tab=market][aria-current=page]")
        assert page.get_attribute("#tabs button >> nth=0", "data-tab") == "market"
        page.evaluate("location.hash = 'galaxy'")  # the Command board is one tap away
        page.wait_for_selector("#tab-galaxy .gx-tile")
        page.evaluate("location.hash = 'start'")  # the simple Home is one tap away
        page.wait_for_selector("#tab-start #s44-find")
        # Marketing (ADR-258), Home, CEO, Command, Real estate and More
        assert page.locator("#tabs button").count() == 6
        assert not page.is_visible("#jackson")  # the classic console waits under More
        page.evaluate("location.hash = 'home'")  # the old Home still opens, from More
        page.wait_for_selector("#tab-home .msg-rec")
        assert page.is_visible("#tab-home [data-kpi=yes]")
        page.click("#tabs button[data-tab=more]")
        page.wait_for_selector("#jackson", state="visible")
        assert not page.is_visible("#tab-home")
        b.close()
        assert errors == []

"""ADR-223: the simple Home (one screen, three big buttons, no typing) and the autopilot
that runs the daily real-estate work with no button. Fixture county pages only: every name,
address and number here is made up. No real county site is called."""

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from test_re_finder import DEAL, county_site

from jackson_api import re_finder, re_hub, re_pipeline, simple
from jackson_api.models import AuditEvent, Tenant

SHOTS = os.environ.get("SIMPLE_SHOTS")  # CI keeps these phone screenshots as an artifact
PHONE = {"width": 390, "height": 844}


def s(world, p=""):
    return f"/tenants/{world.tenant_a}/app/simple{p}"


@pytest.fixture()
def counties(monkeypatch):
    monkeypatch.setattr(re_finder, "_client", lambda: county_site(down=("cumberland",
                                                                       "franklin")))
    monkeypatch.setattr(re_hub, "research", lambda *a, **k: {"looked_up": 0, "arv_found": 0})


def test_simple_home_reads_real_rows_and_finds_deals(client, world, make_token, counties):
    h = auth(make_token, world.alice)
    b = client.get(s(world), headers=h).json()
    assert b["running"] is True and b["best"] == [] and b["counts"]["leads"] == 0
    assert b["headline"].startswith("No deals yet")
    assert [j["key"] for j in b["jobs"]] == ["find", "score", "portal"]
    find = b["jobs"][0]
    assert find["result"] == "Hasn't run yet" and find["on"] is False  # off outside the image
    assert "Dauphin" in find["what"] and "York" in find["what"]  # ADR-234: York reads now
    assert "York" not in find["paste_only"]  # Adams, the one paste-only county, may not be a target
    assert b["investor"]["connected"] is False and "isn't linked" in b["investor"]["note"]

    r = client.post(s(world, "/find"), headers=h)  # the Find deals button
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["found"]["added"] >= 2
    assert b["found"]["line"].startswith("2 new sheriff-sale lead(s) from Dauphin")
    top = b["best"][0]
    assert top["county"] == "Dauphin" and top["judgment"] and top["why"]
    assert top["handbill"].startswith("https://sheriffportal.dauphinc.org/") \
        and "/Poster/" in top["handbill"]
    assert top["needs_numbers"] is True  # a list lead has no price, ARV or rehab yet
    assert len(b["best"]) <= simple.BEST_N
    assert all("Fixture Rd" not in d["address"] for d in b["best"])  # cancelled sale left out
    jobs = {j["key"]: j for j in b["jobs"]}
    assert jobs["find"]["last"].startswith("today") and jobs["find"]["ok"] is False
    assert jobs["score"]["last"].startswith("today")  # the button scores every lead too
    assert b["headline"].startswith(f"{b['counts']['leads']} lead(s) on the list")


def test_daily_finding_switch_and_global_stop(client, world, make_token, owner_db, counties):
    h = auth(make_token, world.alice)
    b = client.put(s(world, "/auto"), headers=h, json={"on": True}).json()
    assert b["auto_find"] is True and b["jobs"][0]["on"] is True
    assert client.put(s(world, "/auto"), headers=h, json={"on": "yes"}).status_code == 422
    assert client.put(s(world, "/auto"), headers=auth(make_token, world.carol),
                      json={"on": False}).status_code == 403  # a viewer can't change it
    b = client.put(s(world, "/auto"), headers=h, json={"on": False}).json()
    assert b["auto_find"] is False
    owner_db.get(Tenant, world.tenant_a).stopped_at = datetime.now(UTC)
    owner_db.commit()
    b = client.get(s(world), headers=h).json()
    assert b["running"] is False and b["headline"].startswith("Jackson is stopped")
    assert client.post(s(world, "/find"), headers=h).status_code == 409
    owner_db.get(Tenant, world.tenant_a).stopped_at = None
    owner_db.commit()


def test_simple_home_is_per_workspace(client, world, make_token):
    h = auth(make_token, world.alice)
    other = f"/tenants/{world.tenant_b}/app/simple"
    assert client.get(other, headers=h).status_code in (403, 404)
    assert client.post(other + "/find", headers=h).status_code in (403, 404)


def test_send_to_investor_lists_ready_deals(client, world, make_token):
    h = auth(make_token, world.alice)
    f = f"/tenants/{world.tenant_a}/app/flip"
    d = client.post(f + "/deals", headers=h, json=DEAL).json()
    b = client.get(s(world), headers=h).json()
    assert [x["id"] for x in b["investor"]["ready"]] == [d["id"]]
    assert b["counts"]["ready_to_send"] == 1
    r = client.put(f"{f}/deals/{d['id']}/portal", headers=h, json={"share": True})
    assert r.status_code == 200, r.text
    b = client.get(s(world), headers=h).json()
    assert b["investor"]["ready"] == [] and b["counts"]["sent"] == 1


@pytest.fixture()
def app_maker(database):
    eng = create_engine(database["app_url"])
    yield sessionmaker(bind=eng, expire_on_commit=False)
    eng.dispose()


def test_autopilot_runs_once_a_day_after_7am(app_maker, owner_db, world, monkeypatch):
    """The daily run needs no button: after 7 AM New York time, once a day, free steps only."""
    monkeypatch.setattr(re_hub, "research", lambda *a, **k: {"looked_up": 0, "arv_found": 0})
    monkeypatch.setenv("DEAL_FINDER_AUTO", "1")  # as the deployed image sets it
    site = county_site(down=("cumberland", "franklin"))
    only = [world.tenant_a]

    def tick(now):  # the run records carry this clock too, so the test holds on any day
        for m in (re_pipeline, re_finder):
            monkeypatch.setattr(m, "_now", lambda: now)
        return simple.tick(app_maker, now, finder_client=site, only=only)

    early = datetime(2026, 12, 11, 11, 30, tzinfo=UTC)  # 6:30 AM in New York
    assert tick(early)["ran"] == 0
    seven = datetime(2026, 12, 11, 12, 5, tzinfo=UTC)  # 7:05 AM
    out = tick(seven)
    assert out["ran"] == 1
    # Cumberland and Franklin are down; the fixture answers 404 for York, Lancaster and Perry
    assert sorted(out["problems"]) == [f"{c} list not read" for c in (
        "Cumberland", "Franklin", "Lancaster", "Perry", "York")]
    later = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
    assert tick(later)["ran"] == 0  # once a day
    with app_maker() as db:
        from jackson_api.db import bind_tenant

        bind_tenant(db, world.tenant_a)
        runs = re_pipeline.board(db, world.tenant_a)["runs"]
        assert [r["trigger"] for r in runs] == ["schedule"]
        assert re_finder.runs(db, world.tenant_a)[0]["trigger"] == "daily"  # lists first
        assert len(re_hub.hub(db, world.tenant_a, seven.date())["leads"]) >= 2
    assert simple.health()["last_ok"] is False
    assert sorted(simple.health()["problems"]) == sorted(out["problems"])
    assert owner_db.scalar(select(AuditEvent).where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "re.pipeline_run"))
    # Global Stop: nothing runs, next morning included
    owner_db.get(Tenant, world.tenant_a).stopped_at = datetime.now(UTC)
    owner_db.commit()
    tomorrow = datetime(2026, 12, 12, 12, 30, tzinfo=UTC)
    assert tick(tomorrow)["ran"] == 0
    owner_db.get(Tenant, world.tenant_a).stopped_at = None
    owner_db.commit()
    assert tick(tomorrow)["ran"] == 1


def test_health_says_whether_the_autopilot_runs_and_nothing_else(client):
    a = client.get("/health").json()["autopilot"]
    assert set(a) == {"on", "started_at", "last_check", "last_run", "last_ok", "problems"}
    assert a["on"] is False  # off in tests (the deployed image sets AUTOPILOT=1)
    assert simple.enabled() is False


@pytest.mark.parametrize("vp", [PHONE, {"width": 1440, "height": 900}], ids=["phone", "desktop"])
def test_phone_opens_on_the_simple_home(client, world, make_token, counties, vp):
    from test_console_ui import console

    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'ceo'")  # ADR-240: the CEO board, then Home one tap away
        page.wait_for_selector("#tab-ceo .jv-hero .jv-up")  # ADR-255: GO cards lead the board
        page.wait_for_selector("#tab-ceo .jv-score .jv-tile")
        assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1
        if SHOTS:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            tag = "phone" if vp is PHONE else "desktop"
            page.wait_for_timeout(1200)
            page.screenshot(path=f"{SHOTS}/ceo-board-{tag}.png", full_page=False)
            page.screenshot(path=f"{SHOTS}/ceo-board-{tag}-full.png", full_page=True)
            for k in ("lanes", "agents", "brain"):
                page.click(f"#tab-ceo .jv-tabs button[data-panel={k}]")
                on = f"#tab-ceo .jv-tabs button[data-panel={k}][aria-pressed=true]"
                page.wait_for_selector(on)
                page.wait_for_timeout(300)
                page.screenshot(path=f"{SHOTS}/ceo-{k}-{tag}.png", full_page=True)
            page.click("#tab-ceo .jv-tabs button[data-panel=today]")
        page.evaluate("location.hash = 'start'")
        page.wait_for_selector("#tab-start #s44-find")
        assert page.locator("#tabs button").count() == 6  # Marketing, CEO, Command, Home, RE, More
        assert page.is_visible("#tabs button[data-tab=start][aria-current=page]")
        assert not page.is_visible("#jackson") and not page.is_visible("#tab-home")
        assert page.locator("#tab-start input, #tab-start textarea").count() == 0  # no typing
        assert page.is_visible("#s44-status:has-text('Jackson is running')")
        if SHOTS and vp is PHONE:
            Path(SHOTS).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=f"{SHOTS}/simple-home-empty.png", full_page=True)
        page.click("#s44-find")
        page.wait_for_selector("#s44-best .s44-deal")
        page.wait_for_selector("#toast44:has-text('sheriff-sale lead')")
        assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1
        assert page.locator("#s44-best .s44-deal").first.locator(".s44-why").is_visible()
        if SHOTS and vp is PHONE:
            page.wait_for_timeout(300)
            page.screenshot(path=f"{SHOTS}/simple-home.png", full_page=False)
            page.screenshot(path=f"{SHOTS}/simple-home-full.png", full_page=True)
        # Work it up opens the numbers on the card itself and Check it answers on the spot
        page.locator("#s44-best .s44-deal button:has-text('Work it up')").first.click()
        page.wait_for_selector("#s44-best .s44-work li:has-text('ARV')")
        page.fill("#s44-best .s44-work .s44-in-arv", "210,000")
        page.fill("#s44-best .s44-work .s44-in-sqft", "1,400")
        page.click("#s44-best .s44-work .s44-check")
        page.wait_for_selector("#toast44:has-text('BUY'), #toast44:has-text('PASS')")
        assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 1
        page.locator("#s44-best .s44-deal button:has-text('Work it up')").first.click()
        page.click("#s44-best .s44-work button:has-text('full record')")
        page.wait_for_selector("body[data-tab=home]")  # its property record, on the old Home
        page.wait_for_selector("#intake206")
        page.evaluate("location.hash = 'start'")
        page.wait_for_selector("#tab-start #s44-find")
        page.click("#tabs button[data-tab=more]")
        page.wait_for_selector("#more223 a[href='#home']", state="visible")
        if SHOTS and vp is PHONE:
            page.wait_for_timeout(400)
            page.screenshot(path=f"{SHOTS}/simple-more.png", full_page=False)
        page.click("#more223 a[href='#home']")
        page.wait_for_selector("#tab-home .c44")  # every old card still there
        assert errors == [], errors

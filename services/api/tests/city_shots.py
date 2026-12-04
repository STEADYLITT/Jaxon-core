"""Screenshots of the City for PR proof (not collected by default: run it by path).

    CITY_SHOTS=/some/dir pytest tests/city_shots.py

Desktop (1440x900) and iPhone 15, idle and right after a real command. Everything on
screen comes from real rows written by the fixtures and the worker (Rule Zero)."""

import os
import uuid
from pathlib import Path

import pytest
from conftest import auth
from sqlalchemy import select
from test_city_ui import city, until
from test_whop import whop  # noqa: F401

from jackson_api.models import Business
from jackson_api.seed import propose_line_agents
from jackson_api.worker import Worker

OUT = Path(os.environ.get("CITY_SHOTS", "/tmp/city-shots"))


def seed(owner_db, world, maker):
    for name, kind, line in [("AI Wealth Academy", "education", "courses"),
                             ("Steady Growth OS", "agency", "marketing")]:
        owner_db.add(Business(tenant_id=world.tenant_a, name=name, kind=kind, line=line))
    owner_db.flush()
    propose_line_agents(owner_db, world.tenant_a, None)
    owner_db.commit()
    Worker(maker).city_heartbeat()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_shots(client, world, make_token, maker, owner_db, drain, where):
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    # ?fxslow: effects last 8x longer so the slow software renderer can photograph them
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.ceo", state="attached", timeout=30_000)
        page.wait_for_timeout(5000)  # let the intro / camera settle
        page.screenshot(path=str(OUT / f"{where}-idle.png"))
        r = client.post(f"/tenants/{world.tenant_a}/commands",
                        headers=auth(make_token, world.alice),
                        json={"type": "PLAN", "objective": "AI trading course is trending, "
                              "build it", "route": True, "idempotency_key": uuid.uuid4().hex})
        assert r.status_code == 201, r.text
        w = Worker(maker, retry_base_seconds=0)
        w.run_once()  # Jaxon plans and routes (envelopes fly)
        w.run_once()  # the department does the work (a beam rises, a report flies back)
        until(page, "window.__city && window.__city.beams > 0", timeout=30_000)
        for k in range(4):  # a short burst while the effects are in the air
            page.screenshot(path=str(OUT / f"{where}-event{'' if k == 0 else k}.png"))
            page.wait_for_timeout(1500)
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_intro_and_office_shots(client, world, make_token, maker, owner_db, drain, where):
    from test_city_ui import click3d

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    w = Worker(maker, retry_base_seconds=0)
    client.post(f"/tenants/{world.tenant_a}/content/generate",
                headers=auth(make_token, world.alice),
                json={"brief": "grip tips", "channel": "x", "count": 1,
                      "business_id": str(world.biz_a)})
    w.run_once()  # a real Content Writer with a real task log for its monitor
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?intro&fxslow",
              **kw) as (page, problems):
        until(page, "document.documentElement.dataset.cityIntro === 'playing'", 30_000)
        for k in range(3):  # the fly-in from space, frame by frame
            page.wait_for_timeout(3000)
            page.screenshot(path=str(OUT / f"{where}-intro{k}.png"))
        until(page, "document.documentElement.dataset.cityIntro === 'done'", 60_000)
        click3d(page, "building-marketing")
        page.click("[data-panel=building] button.floor:has-text('Content')")
        page.wait_for_selector(".floor-bar:has-text('Content')")
        page.wait_for_selector(".screen:has-text('Content Writer')", state="attached")
        page.wait_for_timeout(15_000)  # the eased fly-to is stretched by ?fxslow
        page.screenshot(path=str(OUT / f"{where}-office.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_walk_shots(client, world, make_token, maker, owner_db, drain, where):
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".label.ceo", state="attached", timeout=30_000)
        page.click("#walk-toggle")
        until(page, "window.__cityWalk && window.__city.walking")
        page.keyboard.down("ArrowUp")
        until(page, "window.__cityWalk().z < 40", 60_000)
        page.keyboard.up("ArrowUp")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-walk.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


def seed_ideas(owner_db, world):
    """Two real-shaped idea rows (as an idea scan saves them) for the board and the home."""
    from jackson_api.models import Opportunity

    for title, line, p, profit, url in [
        ("GTA 6 reaction clip channel", "clips", 0.67, 90.0,
         "https://www.youtube.com/watch?v=gta6clip01"),
        ("Grip-strength course for climbers", "courses", 0.41, None,
         "https://example.org/climbing-grip-search")]:
        owner_db.add(Opportunity(
            tenant_id=world.tenant_a, title=title, category=line, created_by="run",
            dedupe_key=f"idea:{line}:{title.lower().replace(' ', '-')}", signals=[],
            summary="Sourced from the evidence links on the card.", score=p * 100,
            uncertainty=1 - p, sources=[{"url": url, "fact": "cited evidence"}],
            economics={"price_usd": 4, "unit_cost_usd": 1, "units_per_month": 30,
                       "monthly_profit_usd": profit, "assumptions": 1, "inputs": []}
            if profit else {"monthly_profit_usd": None, "inputs": []},
            scores={"probability": p, "reason": "", "next_step": "simulate"}))
    owner_db.commit()


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_ideas_shots(client, world, make_token, maker, owner_db, drain, where):
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    seed_ideas(owner_db, world)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".label.board .row", state="attached", timeout=30_000)
        page.click("#walk-toggle")  # stand on the plaza's avenue, facing the board
        until(page, "window.__cityWalk && window.__city.walking")
        page.keyboard.down("ArrowUp")
        until(page, "window.__cityWalk().z < 26", 60_000)
        page.keyboard.up("ArrowUp")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-board.png"))
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector(".jk-card h4")
        page.screenshot(path=str(OUT / f"{where}-jackson-home.png"), full_page=False)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_factory_shots(client, world, make_token, maker, owner_db, drain, where):
    from test_agents import create, evaluate
    from test_city_ui import click3d

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    alice = auth(make_token, world.alice)
    ready = create(client, world, alice, name="clip-hunter", role="clips: find clippable moments")
    create(client, world, alice, name="deal-scout", role="realestate: comps research")
    create(client, world, alice, name="trend-reader", role="R&D: trend research")
    evaluate(client, world, alice, maker, ready["id"])
    Worker(maker).city_heartbeat()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.factory", state="attached", timeout=30_000)
        click3d(page, "agent-factory")
        page.wait_for_selector("[data-panel=factory] [data-draft=clip-hunter]")
        page.wait_for_timeout(6000)  # the eased fly-to
        page.screenshot(path=str(OUT / f"{where}-factory.png"))
        before = page.evaluate("window.__city.flown")
        page.click("[data-draft=clip-hunter] button:has-text('Approve')")
        until(page, f"window.__city.flown > {before}", 30_000)
        page.click("[data-panel=factory] .close")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-hire.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_venture_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-063: a venture's one approval (steps listed) and Jackson's one ask."""
    from sqlalchemy import update
    from test_console_ui import console

    from jackson_api.models import Opportunity

    OUT.mkdir(parents=True, exist_ok=True)
    owner_db.execute(update(Business).where(Business.id == world.biz_a)
                     .values(line="community", name="Replay Trainer"))
    owner_db.add(Opportunity(
        tenant_id=world.tenant_a, title="Replay Trainer community", category="community",
        dedupe_key=f"idea:community:replay-{uuid.uuid4().hex[:6]}", signals=[],
        created_by="run", summary="A members' community for Replay Trainer users.",
        score=62, uncertainty=0.4, sources=[{"url": "https://a.example/c", "fact": "x"}],
        scores={"probability": 0.6, "kind": "improvement", "business_id": str(world.biz_a),
                "plan": {"budget_usd": 25, "days": 21, "steps": [
                    {"kind": "human", "title": "Create the Discord server",
                     "params": {"ask": "Create a Discord server named 'Replay Traders' and "
                                       "add Jackson's bot"}},
                    {"kind": "research", "title": "Find where replay traders talk",
                     "params": {"terms": ["trading replay practice"]}},
                    {"kind": "announce", "title": "Welcome post",
                     "params": {"platform": "discord", "text": "Welcome!"}}]}}))
    owner_db.commit()
    tok = make_token(world.alice)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, tok, viewport=vp) as (page, errors):
        page.wait_for_selector(".jk-card:has-text('Improvement to your business')")
        page.click(".jk-card button:has-text('Propose Launch')")
        page.wait_for_selector("#launchdlg[open] #lf-steps:not([hidden])")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-venture-approve.png"))
        page.click("#lf-go")
        page.wait_for_selector("#launchdlg", state="hidden")
    Worker(maker, retry_base_seconds=0).run_once()
    with console(client, world, tok, viewport=vp) as (page, errors):
        page.wait_for_selector(".jk-m.jk-ask")
        page.screenshot(path=str(OUT / f"{where}-venture-ask.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_community_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-064: a community venture: setup + a scheduled bot, community admin in scope."""
    from sqlalchemy import update
    from test_console_ui import console

    from jackson_api.models import Opportunity

    OUT.mkdir(parents=True, exist_ok=True)
    owner_db.execute(update(Business).where(Business.id == world.biz_a)
                     .values(line="community", name="Replay Trainer"))
    owner_db.add(Opportunity(
        tenant_id=world.tenant_a, title="Replay Trainer community", category="community",
        dedupe_key=f"idea:community:replay-{uuid.uuid4().hex[:6]}", signals=[],
        created_by="run", summary="A members' community for Replay Trainer users.",
        score=62, uncertainty=0.4, sources=[{"url": "https://a.example/c", "fact": "x"}],
        scores={"probability": 0.6, "kind": "improvement", "business_id": str(world.biz_a),
                "plan": {"budget_usd": 25, "days": 21, "steps": [
                    {"kind": "community_setup", "title": "Build out the server",
                     "params": {"platform": "discord", "channels": ["welcome", "watchlist"],
                                "roles": ["Member"], "welcome": "Welcome in."}},
                    {"kind": "community_bot", "title": "Weekday morning watchlist",
                     "params": {"platform": "discord", "bot": "watchlist",
                                "channel": "watchlist", "symbols": "SPY|QQQ",
                                "hour_utc": "13"}}]}}))
    owner_db.commit()
    tok = make_token(world.alice)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, tok, viewport=vp) as (page, errors):
        page.wait_for_selector(".jk-card:has-text('Improvement to your business')")
        page.click(".jk-card button:has-text('Propose Launch')")
        page.wait_for_selector("#launchdlg[open] #lf-steps:not([hidden])")
        assert page.is_checked("#lf-community")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-community-steps.png"))
        page.locator("#lf-community").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-community-scope.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_growth_shots(client, world, make_token, maker, owner_db, drain, where, monkeypatch):
    """ADR-065: a growth venture's approval (rules-first community posts) and the Reddit
    connection Steady connects once (his own account)."""
    from sqlalchemy import update
    from test_console_ui import console

    from jackson_api.connectors import reddit as R
    from jackson_api.models import Opportunity

    for v in R.VARS:
        monkeypatch.delenv(v, raising=False)
    OUT.mkdir(parents=True, exist_ok=True)
    owner_db.execute(update(Business).where(Business.id == world.biz_a)
                     .values(line="courses", name="Replay Trainer"))
    owner_db.add(Opportunity(
        tenant_id=world.tenant_a, title="Teach replay practice where traders learn",
        category="courses", dedupe_key=f"idea:courses:growth-{uuid.uuid4().hex[:6]}",
        signals=[], created_by="run", score=58, uncertainty=0.4,
        summary="Useful, disclosed posts in communities that allow them.",
        sources=[{"url": "https://a.example/g", "fact": "x"}],
        scores={"probability": 0.55, "kind": "improvement", "business_id": str(world.biz_a),
                "plan": {"budget_usd": 0, "days": 21, "steps": [
                    {"kind": "community_post", "title": "Replay routine in r/learnprogramming",
                     "params": {"platform": "reddit", "community": "learnprogramming",
                                "brief": "A daily replay-practice routine; no links."}},
                    {"kind": "community_post", "title": "Ask r/Daytrading how they practise",
                     "params": {"platform": "reddit", "community": "Daytrading",
                                "brief": "A genuine question about practice routines."}}]}}))
    owner_db.commit()
    tok = make_token(world.alice)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, tok, viewport=vp) as (page, errors):
        page.wait_for_selector(".jk-card:has-text('Improvement to your business')")
        page.click(".jk-card button:has-text('Propose Launch')")
        page.wait_for_selector("#launchdlg[open] #lf-steps:not([hidden])")
        assert page.input_value("#lf-social") == "reddit"
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-growth-approve.png"))
        page.click("#launchdlg button[value=cancel]")
        row = page.wait_for_selector("#connections li[data-connector=reddit]")
        row.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-reddit-connection.png"))
def test_company_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-067: Companies list and one company's org (Brain, 4 chiefs x 12 agents)."""
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    tok = make_token(world.alice)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, tok, viewport=vp) as (page, errors):
        sec = page.wait_for_selector(f".co-card[data-company='{world.biz_a}']")
        page.locator("#companies").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-companies.png"))
        sec.click()
        page.wait_for_selector("#codlg[open] [data-agent=morning_reporter]")
        page.click(".co-chief[data-chief=cmo] [data-agent=video_maker] summary")
        page.locator(".co-chief[data-chief=cmo]").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-company-org.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_signal_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-068: the interrupts list and a company's Signal (tickets, invoices, refunds)."""
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    t = world.tenant_a
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{t}/tickets", headers=h, json={
        "business_id": str(world.biz_a), "channel": "email", "from_address": "sam@x.example",
        "subject": "Access", "body": "I paid and still can't log in. This is a scam!!!"})
    client.post(f"/tenants/{t}/tickets", headers=h, json={
        "business_id": str(world.biz_a), "channel": "sms", "from_address": "+12175550111",
        "body": "Is the replay course still open?"})
    client.post(f"/tenants/{t}/invoices", headers=h, json={
        "business_id": str(world.biz_a), "customer": "Acme", "amount_cents": 120000})
    client.post(f"/tenants/{t}/refunds", headers=h, json={
        "business_id": str(world.biz_a), "customer": "Sam", "amount_cents": 9900,
        "reason": "couldn't log in"})
    client.post(f"/tenants/{t}/signal/scan", headers=h, json={"enabled": True})
    Worker(maker, retry_base_seconds=0).run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector(".sg-int")
        page.locator("#companies").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-interrupts.png"))
        page.click(f".co-card[data-company='{world.biz_a}']")
        page.wait_for_selector("#co-tickets .mood-angry")
        page.locator(".co-sig").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-company-signal.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_rhythm_shots(client, world, make_token, maker, owner_db, drain, where, monkeypatch):
    """ADR-069: the Brain's week for a company and the morning page."""
    import json as _json
    from dataclasses import replace as _replace

    from test_console_ui import console
    from test_rhythm import PLAN

    from jackson_api.models_ai.mock_provider import MockProvider

    real = MockProvider.complete

    def complete(self, req, model):  # the Brain's answer, labelled live in the test only
        r = real(self, req, model)
        if "cmo" in (req.json_schema or {}).get("properties", {}):
            return _replace(r, mode="live", text=_json.dumps(PLAN))
        return r
    monkeypatch.setattr(MockProvider, "complete", complete)
    OUT.mkdir(parents=True, exist_ok=True)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/companies/weekly", headers=h, json={"enabled": True})
    Worker(maker, retry_base_seconds=0).run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#wk-on:checked")
        page.click("#mp-box summary")
        page.wait_for_selector("#mp-text:has-text('YOUR COMPANIES')")
        page.locator("#mp-box").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-morning-page.png"))
        page.click(f".co-card[data-company='{world.biz_a}']")
        page.wait_for_selector("[data-week=cfo]")
        page.locator("#co-week").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-week.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_lane_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-071: Finance's model lanes after one bulk call on the local model."""
    from test_cheap_lane import FakeLocal, _go
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    _go(client, world, auth(make_token, world.alice), maker, FakeLocal())
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#ml-sum:has-text('Saved')")
        page.click("#ml-h ~ details summary")
        page.locator("#ml-h").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-model-lanes.png"))
        row = page.wait_for_selector("#connections li[data-connector=local_model]")
        row.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-local-model-connection.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_venture_site_shots(client, world, make_token, maker, owner_db, drain, where,
                            monkeypatch, live):  # noqa: F811 - the faked Apify
    """ADR-066: a proposed venture (hologram) and an approved one being built, on the board
    and on their lots. Real launches and steps from the fixtures and the worker."""
    from sqlalchemy import update
    from test_ventures import PLAN, idea

    from jackson_api.models import Opportunity

    building = {"budget_usd": 20, "days": 14, "steps": [
        {"kind": "research", "title": "Find where replay traders talk",
         "params": {"terms": ["trading replay practice"]}},
        {"kind": "research", "title": "Find competing communities",
         "params": {"terms": ["trading community discord"]}},
        {"kind": "human", "title": "Create the Discord server",
         "params": {"ask": "Create a Discord server named 'Replay Traders' and add "
                           "Jackson's bot"}}]}

    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    alice = auth(make_token, world.alice)
    first = client.post(f"/tenants/{world.tenant_a}/ideas/"
                        f"{idea(owner_db, world, plan=building)}/propose",
                        headers=alice, json={}).json()
    client.post(f"/tenants/{world.tenant_a}/launches/{first['id']}/approve", headers=alice,
                json=first["suggested_scope"])
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    second = idea(owner_db, world, plan=PLAN)
    owner_db.execute(update(Opportunity).where(Opportunity.id == second)
                     .values(title="Replay Trainer watchlist bot"))
    owner_db.commit()
    client.post(f"/tenants/{world.tenant_a}/ideas/{second}/propose", headers=alice, json={})
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.venture", state="attached", timeout=30_000)
        # the site sits behind the CEO tower from the overview: fly there directly
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'venture', id: '{first['id']}'}})")
        page.wait_for_timeout(5000)  # the eased fly-to
        page.screenshot(path=str(OUT / f"{where}-venture-site.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_overview_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-073: the same City (Steady's companies, a venture, real agents) photographed
    before and after the JARVIS redesign: SHOT_PREFIX=before|after."""
    from test_ventures import idea

    prefix = os.environ.get("SHOT_PREFIX", "after")
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/companies/setup", headers=h, json={"companies": [
        {"name": n} for n in ("Steady Trades University", "Replay Trainer", "CSW Trades")]})
    client.post(f"/tenants/{world.tenant_a}/ideas/{idea(owner_db, world)}/propose",
                headers=h, json={})
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.ceo", state="attached", timeout=30_000)
        page.wait_for_timeout(6000)
        page.screenshot(path=str(OUT / f"{prefix}-{where}-overview.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_jarvis_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-073: Jarvis answers from real rows and the camera flies to what he's about."""
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.ceo", state="attached", timeout=30_000)
        page.wait_for_timeout(3000)
        page.click("#jarvis-core")
        page.fill("#command", "show me marketing")
        page.press("#command", "Enter")
        page.wait_for_selector("[data-jarvis=answer]")
        page.wait_for_timeout(5000)  # the eased fly-to
        page.screenshot(path=str(OUT / f"after-{where}-jarvis-show.png"))
        page.fill("#command", "what is waiting on me?")
        page.press("#command", "Enter")
        page.wait_for_selector("[data-jarvis=answer]:has-text('waiting')")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"after-{where}-jarvis-waiting.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_district_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-070: Steady's companies as districts (CEO + 4 chief towers), Jackson Vale on the
    plaza, the yes counter in the HUD. Real rows only."""
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/companies/setup", headers=h, json={"companies": [
        {"name": n} for n in ("Steady Trades University", "Replay Trainer", "CSW Trades",
                              "Steady Ventures", "Atom Labs", "SHRED 90")]})
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.district", state="attached", timeout=30_000)
        page.wait_for_selector("[data-stat=yes]")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"{where}-districts.png"))
        until(page, "window.__cityFlyTo !== undefined")
        cid = client.get(f"/tenants/{world.tenant_a}/city/state",
                         headers=h).json()["companies"][1]["id"]
        page.evaluate(f"window.__cityFlyTo({{kind: 'company', id: '{cid}'}})")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"{where}-district.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_followers_fix_shots(client, world, make_token, maker, owner_db, drain, where,
                             monkeypatch):
    """Night fix: the Follower analytics Test shows the real account and count (YouTube),
    Instagram not connected with its key names; Replay 24h clear of the phone HUD."""
    import httpx
    from test_console_ui import console
    from test_followers import META, YT_KEY, Platforms

    from jackson_api.connectors import analytics as A

    OUT.mkdir(parents=True, exist_ok=True)
    for k, v in {"PLATFORM_ANALYTICS": "youtube", "YOUTUBE_API_KEY": YT_KEY,
                 "YOUTUBE_CHANNEL_IDS": "UC1", "META_ACCESS_TOKEN": META}.items():
        monkeypatch.setenv(k, v)
    fake = Platforms()
    monkeypatch.setattr(A, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        row = page.wait_for_selector("#connections li[data-connector=analytics]")
        row.scroll_into_view_if_needed()
        row.query_selector("button.cx-test").click()
        page.wait_for_selector("#connections li[data-connector=analytics] "
                               ".cx-info:has-text('last test OK')")
        page.wait_for_timeout(300)
        row.screenshot(path=str(OUT / f"{where}-followers-test.png"))
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".replay-open")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-replay-clear.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_opportunities_v2_shots(client, world, make_token, maker, owner_db, drain, where,
                                monkeypatch):
    """ADR-075: Jackson's home with working quick buttons and the morning email preview; the
    City's Opportunities board panel with Simulate / Plan / Propose Launch."""
    from test_console_ui import console
    from test_ventures import idea

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    idea(owner_db, world)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#jk-q-sim:not([disabled])")
        page.click("#jk-q-brief")
        page.wait_for_selector("#jk-brief:not([hidden])")
        page.locator("#jk-h").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-jackson-home.png"))
        page.locator(".jk-quick").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-quick-and-brief.png"))
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'board'})")
        page.wait_for_selector("[data-panel=board]")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-board-panel.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_factory_hire_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-076: a proposal waits in the Agent Factory; once Steady approves it the agent flies
    to its department tower and takes a floor and desk (shown in the ticker)."""
    from test_agents import create, evaluate

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    alice = auth(make_token, world.alice)
    s = create(client, world, alice, name="clip-hunter", role="clips: find clippable moments")
    evaluate(client, world, alice, maker, s["id"])
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'factory'})")
        page.wait_for_selector("[data-panel=factory] [data-draft=clip-hunter]")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-factory-proposal.png"))
        page.click("[data-draft=clip-hunter] button:has-text('Approve')")
        page.wait_for_selector(".ticker li:has-text('New agent: clip-hunter')", timeout=30_000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{where}-factory-hired.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_live_status_shots(client, world, make_token, maker, owner_db, drain, where,
                           monkeypatch):
    """ADR-077: Shopify (drafts), YouTube and Follower analytics LIVE on Connections, in the
    City HUD and on the morning page."""
    from test_console_ui import console
    from test_live_status import LIVE_ENV

    OUT.mkdir(parents=True, exist_ok=True)
    for k in ("META_ACCESS_TOKEN", "INSTAGRAM_USER_IDS", "TIKTOK_DISPLAY_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    for k, v in LIVE_ENV.items():
        monkeypatch.setenv(k, v)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        row = page.wait_for_selector("#connections li[data-connector=shopify]")
        row.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-connections-live.png"))
        for cid in ("youtube", "analytics"):
            r = page.wait_for_selector(f"#connections li[data-connector={cid}]")
            r.scroll_into_view_if_needed()
            r.screenshot(path=str(OUT / f"{where}-{cid}-live.png"))
        page.click("#mp-box summary")
        page.wait_for_selector("#mp-text:has-text('CONNECTED (LIVE)')")
        page.locator("#mp-box").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-morning-live.png"))
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".jv-live")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-city-live.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_agent_desk_shots(client, world, make_token, maker, owner_db, drain, where,
                          monkeypatch):
    """ADR-078: a company's 48 agents (+ the Brain) and one agent's desk."""
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'company', id: '{world.biz_a}', chief: 'cmo'}})")
        page.wait_for_selector("[data-panel=company] [data-chief=cmo]")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-company-agents.png"))
        page.click("[data-panel=company] [data-agent=trend_researcher]")
        page.wait_for_selector("[data-panel=desk] [data-desk=trend_researcher]")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{where}-agent-desk.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_whop_loop_shots(client, world, make_token, maker, owner_db, drain, where,
                         monkeypatch):
    """ADR-079: a verified Whop sale in the City ticker within seconds, and the CRO's
    thank-you and welcome drafts waiting in Approvals."""
    from test_console_ui import console
    from test_sales_loop import pay_event
    from test_whop import KEY, SECRET, courses_biz, signed

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("WHOP_API_KEY", KEY)
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    seed(owner_db, world, maker)
    biz = courses_biz(owner_db, world, name="Replay Trainer")
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".ticker")
        page.wait_for_timeout(2500)
        raw, h = signed(pay_event(biz))
        assert client.post(f"/webhooks/whop/{world.tenant_a}", content=raw,
                           headers=h).json()["recorded"] == "sale"
        page.wait_for_selector(".ticker li:has-text('Revenue $49.00 (Whop)')", timeout=15_000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{where}-whop-sale-city.png"))
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#approvals li:has-text('thank-you email')")
        page.locator("#ap-h").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-whop-drafts.png"))
        connections = page.wait_for_selector("#connections li[data-connector=whop_loop]")
        connections.scroll_into_view_if_needed()
        connections.screenshot(path=str(OUT / f"{where}-whop-loop-connection.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_offer_push_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-080: the offer push form on Jackson's home, its drafts in Approvals, and the
    City's yes counter / CEO inbox."""
    from test_console_ui import console
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    biz = courses_biz(owner_db, world, name="Replay Trainer")
    whop_rows(owner_db, world, biz)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.locator("#of-form").scroll_into_view_if_needed()
        page.click("#of-form button[type=submit]")
        page.wait_for_selector("#jk-msg:has-text('Offer push started')")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-offer-form.png"))
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#approvals li:has-text('BLACKFRIDAY')")
        page.locator("#ap-h").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-offer-drafts.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_selector("[data-panel] :text('BLACKFRIDAY')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-offer-city-inbox.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_selftest_shots(client, world, make_token, maker, owner_db, drain, where, monkeypatch):
    """ADR-081: the self-test's first break on Jackson's home (Done / Skip) and the venture
    site in the City."""
    from test_console_ui import console
    from test_launch_selftest import KEYS, PLAN
    from test_ventures import idea

    OUT.mkdir(parents=True, exist_ok=True)
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    oid = idea(owner_db, world, plan=PLAN, line="courses")
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=h,
                     json={}).json()
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=h,
                json=la["suggested_scope"])
    Worker(maker, retry_base_seconds=0).run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#jk-feed .jk-skip")
        page.locator("#jk-h").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-selftest-ask.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'venture', id: '{la['id']}'}})")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"{where}-selftest-venture.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_rule_zero_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-082: model estimates labelled as estimates on the City board and Jackson's home."""
    from test_console_ui import console
    from test_ventures import idea

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    idea(owner_db, world)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        card = page.wait_for_selector(".jk-card")
        card.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-estimates-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'board'})")
        page.wait_for_selector("[data-panel=board]")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-estimates-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_launch_builds_shots(client, world, make_token, maker, owner_db, drain, where,
                             monkeypatch):
    """ADR-083: a Launch that reached built + drafted in the sandbox: the venture site in the
    City and the plan's drafts on Jackson's home."""
    from test_launch_selftest import KEYS, PLAN
    from test_ventures import idea

    from jackson_api.models import LaunchStep, Opportunity

    OUT.mkdir(parents=True, exist_ok=True)
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    oid = idea(owner_db, world, plan=PLAN, line="courses")
    owner_db.execute(Opportunity.__table__.update().where(Opportunity.id == oid).values(
        economics={"inputs": {"price": 49.0}, "contribution_margin_pct": 80.0}))
    owner_db.commit()
    client.post(f"/tenants/{world.tenant_a}/tool-grants", headers=h,
                json={"tool_name": "shopify.drafts", "business_id": str(world.biz_a)})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=h,
                     json={}).json()
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=h,
                json=la["suggested_scope"])
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(12):
        for _ in range(10):
            w.run_once()
        owner_db.expire_all()
        b = owner_db.query(LaunchStep).filter(LaunchStep.launch_id == la["id"],
                                              LaunchStep.status == "waiting_human").first()
        if b is None:
            break
        client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/steps/{b.id}/skip",
                    headers=h)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'venture', id: '{la['id']}'}})")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"{where}-launch-built.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_readiness_shots(client, world, make_token, maker, owner_db, drain, where,
                         monkeypatch):
    """ADR-084: Launch readiness in the console and the City."""
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    seed(owner_db, world, maker)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#rd-steps li", state="attached")
        page.evaluate("document.querySelector('#rd-steps').closest('details').open = true")
        page.locator("#rd-h").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-readiness-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.click("#live-drawer > summary")  # ADR-122: the LIVE list is a drawer
        page.click("#readiness-open")
        page.wait_for_selector("[data-panel=readiness] [data-step=research]")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-readiness-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_watchdog_shots(client, world, make_token, maker, owner_db, drain, where,
                        monkeypatch):
    """ADR-085: a LIVE connection fails its check: console alert, morning page, City inbox."""
    from test_console_ui import console

    from jackson_api import connections as C

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    monkeypatch.setattr(C.BY_ID["youtube"], "test", lambda ctx: {"ok": True})
    seed(owner_db, world, maker)
    Worker(maker).watchdog("deploy")

    def broken(ctx):
        raise C.TestFailed("YouTube refused the key (quota or revoked)")
    monkeypatch.setattr(C.BY_ID["youtube"], "test", broken)
    Worker(maker).watchdog("deploy")
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#alerts li:has-text('YOUTUBE_API_KEY')")
        page.locator("#alerts").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-watchdog-alert.png"))
        page.click("#mp-box summary")
        page.wait_for_selector("#mp-text:has-text('CONNECTION ERRORS')")
        page.locator("#mp-box").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-watchdog-morning.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-watchdog-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_system_health_shots(client, world, make_token, maker, owner_db, drain, where,
                             monkeypatch):
    """ADR-086: the System line (deploy, worker, unexpected restart) in the console and City."""
    from test_console_ui import console

    from jackson_api import system_health as H

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "dep-1")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "abc1234def5678")
    seed(owner_db, world, maker)
    with maker() as db:
        H.record_worker(db, "worker.started", "w1")
    with maker() as db:
        H.record_worker(db, "worker.started", "w2")  # no clean stop between: unexpected
    Worker(maker).city_heartbeat()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#sysstatus:has-text('restarted unexpectedly')")
        page.locator("#sysstatus").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-system-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.click("#live-drawer > summary")  # ADR-122: the LIVE list is a drawer
        page.wait_for_selector("[data-sys]")
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-system-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_cost_guard_shots(client, world, make_token, maker, owner_db, drain, where,
                          monkeypatch):
    """ADR-087: AI spend today / month vs the budget; 80% reached: non-essential held."""
    from test_console_ui import console
    from test_cost_guard import usage

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "10")
    seed(owner_db, world, maker)
    usage(client, make_token, owner_db, world, 8.5)
    Worker(maker).cost_guard()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        if where == "phone":
            page.click("#live-drawer > summary")
        page.wait_for_selector("[data-ai]" if where == "phone" else "[data-stat=ai]")
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-cost-city.png"))
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.click("#mp-box summary")
        page.wait_for_selector("#mp-text:has-text('AI SPEND')")
        page.locator("#mp-box").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-cost-morning.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_money_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-088: the Money page on Jackson's home and the 3 dated post drafts."""
    from test_console_ui import console
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#mn-sum:has-text('Steady Trades University')")
        page.click("#mn-posts")
        page.wait_for_selector("#jk-msg:has-text('3 dated post drafts')")
        page.locator("#money").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-money-page.png"))
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_selector("[data-panel] :text('countdown')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-money-posts.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_company_today_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-089: a company's one-screen daily page in the City."""
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'company', id: '{stu}'}})")
        page.wait_for_selector("[data-panel=company] .today")
        page.wait_for_timeout(4000)
        page.screenshot(path=str(OUT / f"{where}-company-today.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_claude_drafts_shots(client, world, make_token, maker, owner_db, drain, where,
                             monkeypatch):
    """ADR-090: Claude writes the drafts when LIVE; the System line proves it."""
    from test_console_ui import console
    from test_drafting import FakeClaude, ends
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    from jackson_api.models_ai.router import ModelRouter

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=auth(make_token, world.alice),
                json={"codes": ["BLACKFRIDAY", "REPLAY1"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": FakeClaude()}))
    for _ in range(4):
        w.run_once()
    w.city_heartbeat()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#sysstatus:has-text('Claude LIVE')")
        page.locator("#sysstatus").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-claude-proof.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_selector("[data-panel] :text('Written by Claude')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-claude-drafts.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_live_scan_shots(client, world, make_token, maker, owner_db, drain, where,
                         monkeypatch):
    """ADR-091: a live scan (YouTube per line + Claude) with its sources and cost, and the
    capped Google search step waiting for Steady's OK, on the console and the City board."""
    import httpx
    from test_console_ui import console
    from test_ideas import REPLY, router, yt

    from jackson_api.connectors import clips

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real-0000")
    monkeypatch.setenv("APIFY_TOKEN", "apify-test")
    monkeypatch.setattr(clips, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(yt)))
    seed(owner_db, world, maker)
    client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=auth(make_token, world.alice),
                json={"idempotency_key": uuid.uuid4().hex})
    w = Worker(maker, router=router(REPLY, {}), retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#jk-scans li:has-text('sources: youtube')")
        page.locator("#jk-scans").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-scan-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'board'})")
        page.wait_for_selector("[data-scans] li:has-text('cost $')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-scan-board.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_live_tiles_shots(client, world, make_token, maker, owner_db, drain, where,
                          monkeypatch):
    """ADR-092: live tiles (YouTube, Shopify, Whop, Resend, Claude, health) with times."""
    import httpx
    from test_console_ui import console
    from test_live_tiles import FakeShop, resend, yt
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    from jackson_api import live_tiles as L
    from jackson_api.connectors import analytics

    OUT.mkdir(parents=True, exist_ok=True)
    L._CACHE.clear()
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-key")
    monkeypatch.setenv("YOUTUBE_CHANNEL_IDS", "UC1")
    monkeypatch.setattr(analytics, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(yt)))
    monkeypatch.setenv("SHOPIFY_STORE_DOMAIN", "steady.myshopify.com")
    monkeypatch.setenv("SHOPIFY_ADMIN_API_TOKEN", "shpat")
    monkeypatch.setattr(L, "_shopify", lambda: FakeShop())
    monkeypatch.setenv("RESEND_API_KEY", "re_key")
    monkeypatch.setattr(L, "_http", lambda: httpx.Client(
        base_url="https://api.resend.com", transport=httpx.MockTransport(resend)))
    monkeypatch.setenv("WHOP_API_KEY", "whop")
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#lt-tiles [data-tile=youtube] dd")
        page.locator("#livedata").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-tiles-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'livedata'})")
        page.wait_for_selector("[data-panel] [data-tile=shopify] dd", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-tiles-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_work_timeline_shots(client, world, make_token, maker, owner_db, drain, where,
                             monkeypatch):
    """ADR-093: the work timeline: agents, tool calls, cost, logs and outcome."""
    import httpx
    from test_console_ui import console
    from test_drafting import FakeClaude, ends
    from test_ideas import REPLY, router, yt
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    from jackson_api.connectors import clips
    from jackson_api.models_ai.router import ModelRouter

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real-0000")
    monkeypatch.setenv("APIFY_TOKEN", "apify-test")
    monkeypatch.setattr(clips, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(yt)))
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=h,
                json={"idempotency_key": uuid.uuid4().hex})
    w = Worker(maker, router=router(REPLY, {}), retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=h,
                json={"codes": ["BLACKFRIDAY", "REPLAY1"], "ends_at": ends()})
    w2 = Worker(maker, retry_base_seconds=0,
                router=ModelRouter(providers={"anthropic": FakeClaude()}))
    for _ in range(4):
        w2.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#wk-rows .wk-tool")
        page.locator("#work").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-work-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'activity'})")
        page.wait_for_selector("[data-panel] .wk-tool", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-work-city.png"))



@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_shop_batch_shots(client, world, make_token, maker, owner_db, drain, where,
                          monkeypatch):
    """ADR-094: real Whop offers staged as Shopify drafts behind one approval."""
    from test_console_ui import console
    from test_shop_batch import PAYMENTS, FakeWhop, Writer
    from test_whop import courses_biz

    from jackson_api.connectors import whop as W
    from jackson_api.models_ai.router import ModelRouter

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("WHOP_API_KEY", "whop-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    monkeypatch.setattr(W, "client", lambda: FakeWhop(PAYMENTS))
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/tool-grants", headers=h,
                json={"tool_name": "shopify.drafts", "business_id": str(stu)})
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#mn-shop")
        page.click("#mn-shop")
        page.wait_for_selector("#jk-msg:has-text('Shopify drafts staged')")
        page.locator("#money").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-shop-console.png"))
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": Writer()}))
    for _ in range(3):
        w.run_once()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_selector("[data-panel] :text('Shopify DRAFT')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-shop-approval.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_safety_shots(client, world, make_token, maker, owner_db, drain, where,
                      monkeypatch):
    """ADR-095: failed work, key ages, backup check and the week (internal only)."""
    from datetime import UTC, datetime, timedelta

    from test_console_ui import console
    from test_safety import failed

    from jackson_api.db import bind_tenant
    from jackson_api.governance import audit
    from jackson_api.models import AuditEvent

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("WHOP_API_KEY", "whop-key")
    seed(owner_db, world, maker)
    failed(owner_db, world, "whop_sync", "Whop isn't connected: set WHOP_API_KEY in Railway", 2)
    failed(owner_db, world, "idea_scan", "ReadTimeout after 30 seconds (attempt 3)")
    bind_tenant(owner_db, world.tenant_a)
    audit(owner_db, world.tenant_a, None, "connector.tested", "Connector", None,
          connector="whop", ok=True)
    owner_db.commit()
    owner_db.execute(AuditEvent.__table__.update().where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "connector.tested")
        .values(created_at=datetime.now(UTC) - timedelta(days=95)))
    owner_db.commit()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#sf-keys li")
        page.locator("#safety").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-safety-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'safety'})")
        page.wait_for_selector("[data-panel] :text('Key ages')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-safety-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_week_plan_shots(client, world, make_token, maker, owner_db, drain, where,
                         monkeypatch):
    """ADR-096: STU's week plan on the Money page and today's drafts in Approvals."""
    from test_console_ui import console
    from test_week_plan import Claude, members
    from test_whop import courses_biz

    from jackson_api.models_ai.router import ModelRouter

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    members(owner_db, world, stu)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#mn-weekplan li", state="attached")
        page.evaluate("document.querySelector('.mn-wp').open = true")
        page.click("#mn-today")
        page.wait_for_selector("#jk-msg:has-text('draft(s) for today')")
        page.locator("#mn-weekplan").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-week-console.png"))
    w = Worker(maker, retry_base_seconds=0, router=ModelRouter(providers={"anthropic": Claude()}))
    for _ in range(3):
        w.run_once()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_selector("[data-panel] :text('checkin')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-week-approvals.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_whop_people_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-098: real Whop names and purchase history in the week plan and the drafts."""
    from test_console_ui import console
    from test_whop import courses_biz
    from test_whop_people import seed as seed_people

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    seed_people(owner_db, world, stu)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector(".mn-person", state="attached")
        page.evaluate("document.querySelector('.mn-wp').open = true")
        page.click("#mn-today")
        page.wait_for_selector("#jk-msg:has-text('draft(s) for today')")
        page.locator("#mn-weekplan").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-names-week.png"))
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'ceo'})")
        page.wait_for_selector("[data-panel] :text('Dana Ruiz')", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-names-approval.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_webhook_log_shots(client, world, make_token, maker, owner_db, drain, where,
                           monkeypatch):
    """ADR-099: the Whop webhook log: a refused call with its reason, a verified sale, and
    the Test event."""
    import httpx
    from test_console_ui import console
    from test_sales_loop import pay_event
    from test_whop import KEY, SECRET, FakeWhop, courses_biz, signed

    from jackson_api.connectors import whop as W

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("WHOP_API_KEY", KEY)
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    fake = FakeWhop()
    monkeypatch.setattr(W, "_new_client", lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    seed(owner_db, world, maker)
    biz = courses_biz(owner_db, world)
    url = f"/webhooks/whop/{world.tenant_a}"
    raw, h = signed(pay_event(biz, pid="pay_shot"))
    client.post(url, content=raw, headers={**h, "webhook-signature": "v1,AAAA"})
    client.post(url, content=raw, headers=h)
    client.post(f"/tenants/{world.tenant_a}/webhooks/whop/test",
                headers=auth(make_token, world.alice))
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#wh-log li")
        page.locator("#wh").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-webhook-console.png"))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate("window.__cityFlyTo({kind: 'livedata'})")
        page.wait_for_selector("[data-panel] [data-webhook] li", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-webhook-city.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_tile_warnings_shots(client, world, make_token, maker, owner_db, drain, where,
                             monkeypatch):
    """ADR-100: tile warnings name only what is missing (YouTube key set, ids not)."""
    from test_console_ui import console

    from jackson_api import live_tiles as L

    OUT.mkdir(parents=True, exist_ok=True)
    L._CACHE.clear()
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-key")
    monkeypatch.delenv("YOUTUBE_CHANNEL_IDS", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    seed(owner_db, world, maker)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#lt-tiles [data-tile=youtube]")
        page.locator("#livedata").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-tile-warnings.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_customers_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-102: top, recent and lapsed-valuable customers from real Whop history."""
    from test_console_ui import console
    from test_whop import courses_biz
    from test_whop_people import seed as seed_people

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    seed_people(owner_db, world, stu)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.wait_for_selector("#mn-cu-top li:has-text('Dana Ruiz')", state="attached")
        page.evaluate("document.querySelector('#mn-cu').open = true")
        page.locator("#mn-cu").scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-customers.png"))


def app_tab(page, tab):
    """ADR-104: switch the console to one of the Jackson app tabs."""
    page.evaluate(f"location.hash = '{tab}'")
    page.wait_for_selector(f"#tab-{tab} .c44, #tab-{tab} .kpi44", timeout=15_000)
    page.wait_for_timeout(400)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_app_home_shots(client, world, make_token, maker, owner_db, drain, where,
                        monkeypatch):
    """ADR-104: the Jackson app's Home: message, KPI tiles, activity."""
    from test_console_ui import console
    from test_drafting import FakeClaude, ends
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    from jackson_api.models_ai.router import ModelRouter

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=auth(make_token, world.alice),
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0,
               router=ModelRouter(providers={"anthropic": FakeClaude()}))
    for _ in range(4):
        w.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        app_tab(page, "home")
        page.screenshot(path=str(OUT / f"{where}-home.png"))


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_app_ideas_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-105: the Ideas tab and an idea's detail with ESTIMATE range, cost, risks."""
    from test_app_ideas import idea
    from test_console_ui import console
    from test_whop import courses_biz

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    idea(owner_db, world, "Weekend clip channel for job-site fails")
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        app_tab(page, "ideas")
        page.screenshot(path=str(OUT / f"{where}-ideas.png"))
        page.evaluate(f"location.hash = 'ideas/{oid}'")
        page.wait_for_selector("#idea-execute")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-idea-detail.png"), full_page=True)


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_app_pipeline_shots(client, world, make_token, maker, owner_db, drain, where,
                            monkeypatch):
    """ADR-106: the pipeline after EXECUTE: departments, progress, waiting on you, Retry."""
    from datetime import UTC, datetime

    from sqlalchemy import select
    from test_app_ideas import idea
    from test_console_ui import console
    from test_whop import courses_biz

    from jackson_api.db import bind_tenant
    from jackson_api.models import LaunchStep

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    seed(owner_db, world, maker)
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    h = auth(make_token, world.alice)
    lid = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute", headers=h,
                      json={}).json()["id"]
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    bind_tenant(owner_db, world.tenant_a)
    steps = {x.kind: x for x in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.tenant_id == world.tenant_a))}
    steps["course_build"].status, steps["course_build"].done_at = "done", datetime.now(UTC)
    steps["research"].status = "failed"
    steps["research"].result = {"error": "web search needs APIFY_TOKEN (not set)"}
    steps["human"].status = "waiting_human"
    steps["human"].ask = "Record a 2 minute intro video and upload it to the course"
    owner_db.commit()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate(f"location.hash = 'ops/launch/{lid}'")
        page.wait_for_selector("#tab-ops .dept44")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / f"{where}-pipeline.png"), full_page=where == "phone")


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_app_ops_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-107: Ops: every command, its state, tasks, agents, builds and times, filterable."""
    from test_console_ui import console
    from test_drafting import ends
    from test_offer_push import whop_rows
    from test_whop import courses_biz

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=h,
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(6):
        w.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'ops'")
        page.wait_for_selector("#tab-ops .op44")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / f"{where}-ops.png"), full_page=where == "phone")
        page.click("#tab-ops .chip44[data-filter='waiting']")
        page.wait_for_selector("#tab-ops .chip44.on[data-filter='waiting']")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-ops-waiting.png"), full_page=where == "phone")
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_app_spend_shots(client, world, make_token, maker, owner_db, drain, where,
                         monkeypatch):
    """ADR-108: Spend: line items by task/agent/department/model/tool, each clickable to
    its run, cap left, projected month (ESTIMATE); the City's AI cost links here."""
    import uuid as _uuid

    from conftest import new_run
    from test_console_ui import console

    from jackson_api.db import bind_tenant
    from jackson_api.models import LedgerEntry, ModelUsage

    OUT.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "20")
    seed(owner_db, world, maker)
    rid = _uuid.UUID(new_run(client, world, make_token, objective="Find a trades course niche"))
    Worker(maker, retry_base_seconds=0).run_once()
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add_all([
        ModelUsage(tenant_id=world.tenant_a, run_id=rid, provider="anthropic", model="big",
                   mode="live", profile="standard", input_tokens=1, output_tokens=1,
                   cost_usd_micros=1_520_000),
        LedgerEntry(tenant_id=world.tenant_a, run_id=rid, kind="commit", amount_cents=300,
                    description="fal.ai: image", idempotency_key=f"x-{_uuid.uuid4()}")])
    owner_db.commit()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        sel = "#ai-spend-link" if where == "phone" else "#hud-spend-link"
        if where == "phone":
            page.click("#live-drawer > summary")
        page.wait_for_selector(sel)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-city-link.png"))
        assert page.get_attribute(sel, "href") == "/console#spend"
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'spend'")
        page.wait_for_selector("#tab-spend .sline")
        page.click("#tab-spend .sline summary")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-spend.png"), full_page=where == "phone")
        page.click("#tab-spend .srun")
        page.wait_for_selector(f"#tab-ops .op44[data-run='{rid}']")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-spend-run.png"))
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_replay_day_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-109: replay any day from the event log: day picker, play/pause, 1x/4x/16x/60x,
    scrub bar, and the agents at their desks with what they really did."""
    from datetime import timedelta

    from conftest import new_run
    from sqlalchemy import update

    from jackson_api.db import bind_tenant
    from jackson_api.models import Event

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    for obj in ("Find a trades course niche", "Draft the weekend post"):
        new_run(client, world, make_token, objective=obj)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    bind_tenant(owner_db, world.tenant_a)
    owner_db.execute(update(Event).where(Event.tenant_id == world.tenant_a)
                     .values(ts=Event.ts - timedelta(days=1)))
    owner_db.commit()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.click("#replay")
        page.wait_for_selector(".replay-bar")
        day = page.evaluate("(() => { const d = new Date(Date.now() - 864e5); "
                            "const p = (n) => String(n).padStart(2, '0'); "
                            "return `${d.getFullYear()}-${p(d.getMonth()+1)}-`"
                            " + p(d.getDate()); })()")
        page.fill("#replay-day", day)
        page.wait_for_selector(".replay-banner:has-text('from the event log')")
        page.click(".replay-bar [data-speed='60']")
        page.wait_for_selector(".replay-desks .desk", timeout=20_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-replay-day.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_jarvis_core_brain_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-103/110/111: the Jarvis orb (closed and open), the Second Brain graph with real
    memories (customer names owner only) and the HUD edge telemetry."""
    from test_brain import remember
    from test_whop import courses_biz

    from jackson_api.db import bind_tenant
    from jackson_api.models import WhopMember

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    biz = str(courses_biz(owner_db, world, name="Steady Trades University"))
    for text, key in (("STU course price is $49", "stu.price"),
                      ("Buyers ask for a refund window", "stu.refunds"),
                      ("Weekend posts go out Fri-Sun", "stu.posts")):
        remember(client, world, h, text, key=key, biz=biz)
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add(WhopMember(tenant_id=world.tenant_a, membership_id="m-shot", business_id=biz,
                            status="active", name="Dana Real", purchases=[{"amount": "49.00"}]))
    owner_db.commit()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("#jarvis-core")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-orb.png"))
        page.click("#jarvis-core")
        page.wait_for_selector("#jarvis-console")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{where}-orb-open.png"))
        page.click("#brain-open")
        page.wait_for_selector("[data-panel=brain] .brain-stage")
        page.click("[data-panel=brain] .bn:has-text('stu.price')")
        page.wait_for_selector("[data-panel=brain] .brain-pick")
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{where}-second-brain.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_hud_style_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-111: HUD fonts, clipped corners and edge telemetry from real snapshot numbers
    (red only when something failed today)."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    new_run(client, world, make_token, objective="Find a trades course niche")
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("[data-gauge=online]", state="attached")
        page.wait_for_selector("[data-gauge=success]", state="attached")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-hud.png"))
        assert page.locator(".eg.tone-red").count() == 0  # nothing failed today
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_neighborhoods_nav_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-112: neighborhoods with FOR LEASE lots; "take me to marketing" flies there with a
    breadcrumb (City › its quarter › Marketing); Back goes up to the neighborhood."""
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("[data-hood=front]", state="attached", timeout=30_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-neighborhoods.png"))
        page.click("#jarvis-core")
        page.fill("#command", "take me to marketing")
        page.press("#command", "Enter")
        page.wait_for_selector("#crumbs [aria-current]:has-text('Marketing')")
        assert page.locator("#crumbs li").count() == 3
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-goto-marketing.png"))
        page.click("#crumb-back")
        page.wait_for_selector("#crumbs li:nth-child(3)", state="detached")
        assert page.locator("#crumbs li").count() == 2
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-hood-media.png"))
        page.click("#crumb-back")
        page.wait_for_selector("#crumbs", state="detached")
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_cutaway_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-113: zooming to a building opens its cutaway: a slab per floor, a desk per real
    agent in its real status colour, a lit figure where an agent is working, and a tag per
    floor; clicking a floor goes inside."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    new_run(client, world, make_token, objective="Write an Instagram post about the grip")
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("#jarvis-core")
        page.click("#jarvis-core")
        page.fill("#command", "take me to marketing")
        page.press("#command", "Enter")
        page.wait_for_selector(".floor-tag", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-cutaway.png"))
        assert page.locator(".floor-tag").count() >= 2
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_agent_farm_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-114: the Agent Farm: one pod per real agent in its real status colour, grouped by
    department; "take me to the farm" flies there."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    new_run(client, world, make_token, objective="Write an Instagram post about the grip")
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("#jarvis-core")
        page.click("#jarvis-core")
        page.fill("#command", "take me to the farm")
        page.press("#command", "Enter")
        page.wait_for_selector("#crumbs:has-text('Agent Farm')")
        page.click("#jarvis-core")
        page.wait_for_selector("[data-farm]", state="attached")
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-farm.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_mail_letter_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-115: an envelope (or a ticker line's ✉) opens the real event as a letter: from,
    to, when, subject and its fields, with links to the run and the inbox."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    new_run(client, world, make_token, objective="Write an Instagram post about the grip")
    Worker(maker, retry_base_seconds=0).run_once()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".ticker [data-letter-open]")
        page.locator(".ticker li[data-event='command.issued'] [data-letter-open]").first.click()
        page.wait_for_selector("[data-panel=letter] [data-letter]")
        assert "Steady" in page.text_content("[data-panel=letter] .letter-head")
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / f"{where}-letter.png"))
        page.click("[data-panel=letter] .letter-actions button:has-text('Open the run')")
        page.wait_for_selector("[data-panel=trace]")
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_follow_cam_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-116: "follow Jaxon Planner" keeps the camera with that agent; it moves only when
    the agent has a real event, and the bar shows its real status and last action."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("#jarvis-core")
        page.click("#jarvis-core")
        page.fill("#command", "follow jaxon planner")
        page.press("#command", "Enter")
        page.wait_for_selector("#follow-bar:has-text('Jaxon Planner')")
        page.click("#jarvis-core")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-follow.png"))
        new_run(client, world, make_token, objective="Write an Instagram post about the grip")
        w = Worker(maker, retry_base_seconds=0)
        for _ in range(3):
            w.run_once()
        page.wait_for_selector("#follow-bar .what[data-last]", timeout=20_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-follow-moved.png"))
        page.click("#follow-stop")
        page.wait_for_selector("#follow-bar", state="detached")
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_monitor_cancel_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-117: an agent's monitor, big; "Cancel this task" files an approval and stops
    nothing until Steady says yes in the inbox."""
    from test_monitor_cancel import busy_agent

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    a = busy_agent(client, world, h, maker, owner_db)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.on("dialog", lambda d: d.dismiss())  # ADR-124: native dialogs are never used
        page.wait_for_selector("#jarvis-core")
        page.click("#jarvis-core")
        page.fill("#command", f"take me to {a.name}")
        page.press("#command", "Enter")
        page.wait_for_selector("#open-monitor")
        page.click("#open-monitor")
        page.wait_for_selector("[data-panel=monitor] [data-monitor]")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{where}-monitor.png"))
        page.click("#monitor-cancel")
        page.click("#ask44[open] button.ok")
        page.wait_for_selector("#monitor-msg:has-text('waiting for your yes')")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{where}-monitor-cancel-asked.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_meetings_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-118: two department agents working the same run in the last 15 minutes meet at a
    table on the plaza, with the run's topic and lines from their floors."""
    import uuid as _uuid

    from conftest import new_run
    from sqlalchemy import select

    from jackson_api import city as C
    from jackson_api.db import bind_tenant
    from jackson_api.models import Agent

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    rid = _uuid.UUID(new_run(client, world, make_token, objective="Plan the weekend launch"))
    bind_tenant(owner_db, world.tenant_a)
    names = ("Content Writer", "Ad Builder", "Outreach Writer")
    for ag in owner_db.scalars(select(Agent).where(Agent.tenant_id == world.tenant_a,
                                                   Agent.name.in_(names))):
        C.emit(owner_db, world.tenant_a, "agent.log", run_id=rid, agent_id=ag.id,
               payload={"line": "on the weekend launch plan"})
    owner_db.commit()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("[data-meeting]", state="attached", timeout=20_000)
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-meeting.png"))
        assert problems == [], problems


def test_phone_list_shots(client, world, make_token, maker, owner_db, drain):
    """ADR-119: the phone list: neighborhoods, folded departments with real counts, filters,
    search, meetings, and "Show in City"."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    new_run(client, world, make_token, objective="Write an Instagram post about the grip")
    Worker(maker, retry_base_seconds=0).run_once()
    with city(client, world, make_token(world.alice), device="iPhone 15") as (page, problems):
        page.click("#list-toggle")
        page.wait_for_selector(".list [data-hood-list]")
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT / "phone-list.png"))
        page.fill(".list-tools input", "writer")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / "phone-list-search.png"))
        page.fill(".list-tools input", "")
        page.click(".list .dept-row[data-dept=marketing] summary")
        page.click(".list .dept-row[data-dept=marketing] .show-in")
        page.wait_for_selector("#crumbs:has-text('Marketing')")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / "phone-list-show-in-city.png"))
        width = page.evaluate("document.documentElement.scrollWidth")
        assert width <= page.viewport_size["width"]
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_idle_costs_nothing_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-120: with no events, no input and nothing flying, the City stops drawing frames
    (and says so); the next real event wakes it at once."""
    from conftest import new_run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("html[data-city-idle='0']", state="attached")
        page.wait_for_selector("html[data-city-idle='1']", state="attached", timeout=40_000)
        page.screenshot(path=str(OUT / f"{where}-idle.png"))
        new_run(client, world, make_token, objective="Wake the City with real work")
        page.wait_for_selector("html[data-city-idle='0']", state="attached", timeout=20_000)
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_effects_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-121: approving a real approval sends a green ring across the plaza (and the
    decision letter); performance mode keeps only the essentials."""
    import time

    from sqlalchemy import select
    from test_monitor_cancel import busy_agent

    from jackson_api.db import bind_tenant
    from jackson_api.models import Approval

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    h = auth(make_token, world.alice)
    busy_agent(client, world, h, maker, owner_db)
    bind_tenant(owner_db, world.tenant_a)
    ap = owner_db.scalar(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                Approval.status == "pending").limit(1))
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow&nointro", **kw) as (
            page, problems):
        page.wait_for_selector("#jarvis-core")
        if where == "phone":  # phones default to performance mode: turn it off for the shot
            page.click("#jarvis-core")
            page.click(".jv-perf")
            page.click("#jarvis-core")
        page.wait_for_timeout(1500)
        r = client.post(f"/tenants/{world.tenant_a}/approvals/{ap.id}/decision", headers=h,
                        json={"decision": "approve"})
        assert r.status_code == 200, r.text
        deadline = time.time() + 20
        while time.time() < deadline and not page.evaluate("window.__city && window.__city.rings"):
            page.wait_for_timeout(200)
        assert page.evaluate("window.__city.rings") >= 1
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-ring.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_declutter_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-122: the world view is calm: the LIVE list is a small drawer, edge gauges are bars,
    no FOR LEASE signs until you enter a neighborhood, one glowing name per district. Nothing
    on the left overlaps (drawer, gauges, clock), even with the drawer open."""
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("[data-hood=front]", state="attached", timeout=30_000)
        page.wait_for_timeout(2500)
        assert page.locator("[data-lease]").count() == 0  # world view: no lease signs
        page.screenshot(path=str(OUT / f"{where}-world.png"))
        boxes = page.evaluate("""() => [...document.querySelectorAll(
            '#live-drawer > summary, .eg, .br-read, .hud .stat, .jv-yes, .toggle, .walk-toggle')]
            .map(e => { const r = e.getBoundingClientRect();
                        return [e.className || e.tagName, r.left, r.top, r.right, r.bottom]; })
            .filter(b => b[3] > b[1] && b[4] > b[2])""")
        hits = [(a[0], b[0]) for i, a in enumerate(boxes) for b in boxes[i + 1:]
                if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]]
        assert hits == [], hits
        page.click("#live-drawer > summary")
        page.wait_for_selector("#live-drawer .ld-links")
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT / f"{where}-live-drawer.png"))
        page.click("#live-drawer > summary")
        page.click("#jarvis-core")
        page.fill("#command", "take me to west side")
        page.press("#command", "Enter")
        page.wait_for_selector("#crumbs:has-text('West Side')")
        page.click("#jarvis-core")
        page.wait_for_selector("[data-lease]", state="attached", timeout=15_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-hood-lease.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_orb_hero_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-123: the Jarvis orb is the hero: bigger, clear of the ticker, one colour and a lit
    legend chip per state. (The states are set directly for these shots; in use they come
    from the mic, a request in flight and a spoken reply.)"""
    from test_city_ui import until

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("#jarvis-core")
        until(page, "window.__cityJarvisState !== undefined")
        orb = page.query_selector("#jarvis-core").bounding_box()
        tick = page.query_selector(".ticker").bounding_box()
        assert orb["y"] + orb["height"] <= tick["y"] + 4, (orb, tick)  # not clipped
        assert orb["width"] >= (160 if where == "phone" else 220)
        for st in ("idle", "listening", "thinking", "speaking"):
            page.evaluate(f"window.__cityJarvisState('{st}')")
            page.wait_for_selector(f"#jarvis-core[data-state={st}] .jc-states .on.s-{st}")
            page.wait_for_timeout(1200)
            page.screenshot(path=str(OUT / f"{where}-orb-{st}.png"))
        assert problems == [], problems



@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_city_motion_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-130: a real hire walks. Steady approves a Factory proposal; the new agent walks the
    streets from the Factory to its building's door, and the follow cam rides along with it.
    Nothing walks without the real agent.hired event."""
    from test_agents import create, evaluate

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    alice = auth(make_token, world.alice)
    s = create(client, world, alice, name="clip-hunter", role="clips: find clippable moments")
    evaluate(client, world, alice, maker, s["id"])
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        assert page.evaluate("window.__city.walkers") == 0  # no event, nobody walks
        page.evaluate("window.__cityFlyTo({kind: 'factory'})")
        page.wait_for_selector("[data-panel=factory] [data-draft=clip-hunter]")
        page.click("[data-draft=clip-hunter] button:has-text('Approve')")
        until(page, "window.__city.walkers > 0", timeout=30_000)
        aid = page.evaluate("window.__city.walkerIds[0]")
        page.evaluate(f"window.__cityFlyTo({{kind: 'follow', id: '{aid}'}})")
        page.wait_for_selector("#follow-bar[data-following]")
        a = page.evaluate(f"window.__cityScreenOf('walker-{aid}')")
        page.wait_for_timeout(5000)
        page.screenshot(path=str(OUT / f"{where}-walk-follow.png"))
        b = page.evaluate(f"window.__cityScreenOf('walker-{aid}')")
        assert a and b  # the walker stays on screen: the camera rides along
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_buildings_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-131: believable buildings: steel-and-glass facades with window rows, an entrance
    with door, awning and plaque, rooftop plant, a sign on every building (readable up close,
    hidden at world view), trees and parked cars. Lit windows are still only real agents."""
    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.wait_for_timeout(3000)
        page.screenshot(path=str(OUT / f"{where}-world.png"))
        page.click("#jarvis-core")
        page.fill("#command", "take me to front street")
        page.press("#command", "Enter")
        page.wait_for_selector("#crumbs:has-text('Front')", timeout=15_000)
        page.click("#jarvis-core")
        page.wait_for_timeout(3500)
        page.screenshot(path=str(OUT / f"{where}-street.png"))
        page.click("#walk-toggle")  # street level: signs, doors and awnings read up close
        page.wait_for_timeout(1500)
        page.keyboard.down("ArrowUp")
        page.wait_for_timeout(1800)
        page.keyboard.up("ArrowUp")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(OUT / f"{where}-street-level.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_operating_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-136: an Ops card shows why the run exists (mission > parent > run) and that the
    approved run that worked was saved as a playbook."""
    import uuid as _uuid

    from test_console_ui import console
    from test_operating import _approve

    from jackson_api.models import Business

    out = OUT
    out.mkdir(parents=True, exist_ok=True)
    biz = owner_db.get(Business, world.biz_a)
    biz.name, biz.description = "Gadget Store", "Sells useful home gadgets online."
    owner_db.commit()
    h = auth(make_token, world.alice)
    parent = client.post(f"/tenants/{world.tenant_a}/commands", headers=h, json={
        "type": "PLAN", "objective": "Grow the store to 100 orders a month",
        "business_id": str(world.biz_a), "idempotency_key": f"k-{_uuid.uuid4().hex}"}).json()
    child = client.post(f"/tenants/{world.tenant_a}/commands", headers=h, json={
        "type": "PLAN", "objective": "Write 3 product pages for the best sellers",
        "parent_run_id": parent["id"], "idempotency_key": f"k-{_uuid.uuid4().hex}"}).json()
    _approve(owner_db, child["id"])
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'ops'")
        page.wait_for_selector(f"#tab-ops .op44[data-run='{child['id']}'] .op-why")
        page.wait_for_selector(f"#tab-ops .op44[data-run='{child['id']}'] .op-playbook")
        why = page.inner_text(f"#tab-ops .op44[data-run='{child['id']}'] .op-why")
        assert why.startswith("Why: Gadget Store: Sells useful home gadgets online.")
        page.wait_for_timeout(300)
        page.screenshot(path=str(out / f"{where}-ops-why-playbook.png"),
                        full_page=where == "phone")
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_agency_proposals_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-137: the agency-agents proposals wait at the Agent Factory (drafts only)."""
    from test_city_ui import click3d

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    alice = auth(make_token, world.alice)
    added = client.post(f"/tenants/{world.tenant_a}/agents/import-agency",
                        headers=alice).json()["added"]
    assert len(added) == 15
    Worker(maker).city_heartbeat()
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        page.wait_for_selector(".label.factory", state="attached", timeout=30_000)
        click3d(page, "agent-factory")
        page.wait_for_selector("[data-panel=factory] [data-draft=growth-hacker]")
        page.wait_for_timeout(6000)
        page.screenshot(path=str(OUT / f"{where}-agency-proposals.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_gateway_shots(client, world, make_token, maker, owner_db, drain, where,
                       monkeypatch):
    """ADR-138: the two chat-gateway rows on Connections (Telegram set, Discord missing)."""
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    for k, v in {"TELEGRAM_BOT_TOKEN": "123:abc", "TELEGRAM_WEBHOOK_SECRET": "x" * 20,
                 "OWNER_TELEGRAM_ID": "777"}.items():
        monkeypatch.setenv(k, v)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        row = page.wait_for_selector("#connections li[data-connector=gateway_telegram]")
        assert row.query_selector("button.cx-connect") is not None
        row.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{where}-chat-gateway.png"))
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_next_action_shots(client, world, make_token, maker, owner_db, drain, where,
                           monkeypatch):
    """ADR-140: ONE next action for Steady on the Reality Test card (Home) and in the City.
    STU is started, the Whop webhook secret isn't set yet: that's the next thing to do."""
    from test_console_ui import console
    from test_whop import courses_biz

    out = OUT
    out.mkdir(parents=True, exist_ok=True)
    for v in ("WHOP_WEBHOOK_SECRET", "UPLOADPOST_API_KEY", "NETLIFY_AUTH_TOKEN",
              "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    seed(owner_db, world, maker)
    courses_biz(owner_db, world, name="Steady Trades University")
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    w.city_heartbeat()
    from jackson_api import reality as R
    real = R._live  # Claude counts as connected here: the webhook secret is next (ADR-142)
    monkeypatch.setattr(R, "_live", lambda cids: {**real(cids), "models": True})
    vp = {"width": 390, "height": 844} if where == "phone" else {"width": 1440, "height": 900}
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#next44[data-key=webhook_secret]")  # top of Home on a phone
        assert "WHOP_WEBHOOK_SECRET" in page.inner_text("#next44")
        page.wait_for_selector("#reality44 [data-track=a]")
        page.wait_for_timeout(300)
        page.screenshot(path=str(out / f"{where}-home-next-action.png"))
        page.click("#next44 .nx-go a")  # Go: Connections (More), scrolled to it
        page.wait_for_selector("body[data-tab=more]")
        page.wait_for_timeout(1500)
        assert page.evaluate(
            "Math.abs(document.getElementById('cx-h').getBoundingClientRect().top) < 200")
        assert not errors, errors
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), query="?fxslow", **kw) as (page, problems):
        nx = page.wait_for_selector(".jv-next[data-next=webhook_secret]", timeout=30_000)
        assert "WHOP_WEBHOOK_SECRET" in nx.inner_text()
        assert nx.get_attribute("href") == "/console#more/cx-h"
        page.wait_for_timeout(5000)
        page.screenshot(path=str(out / f"{where}-city-next-action.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_payments_shots(client, world, make_token, maker, owner_db, drain, where, whop,  # noqa: F811
                        monkeypatch):
    """ADR-141: Payments on Connections: Whop LIVE, Shopify draft-only, Stripe not built,
    and each company's "where it sells" setting. Steady picks Whop for STU: the drafts get
    Whop's real plan link."""
    from test_console_ui import console
    from test_reality import track_b_with_product
    from test_whop import courses_biz

    out = OUT
    out.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SHOPIFY_STORE_DOMAIN", "s.myshopify.com")
    monkeypatch.setenv("SHOPIFY_ADMIN_API_TOKEN", "t")
    seed(owner_db, world, maker)
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    b = track_b_with_product(owner_db, world)
    from jackson_api.models import ShopProduct
    p = owner_db.scalar(select(ShopProduct).where(ShopProduct.business_id == b.id))
    p.status = "DRAFT"
    owner_db.commit()
    vp = {"width": 390, "height": 844} if where == "phone" else {"width": 1440, "height": 900}
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'more/pay-h'")
        page.wait_for_selector("#payments li[data-provider=stripe]")
        page.wait_for_selector(f"#payments li[data-company='{stu}']")
        assert "NOT BUILT" in page.inner_text("#payments li[data-provider=stripe]")
        assert "DRAFT ONLY" in page.inner_text("#payments li[data-provider=shopify]")
        assert "LIVE" in page.inner_text("#payments li[data-provider=whop]")
        page.wait_for_timeout(1500)
        page.locator("#pay-h").scroll_into_view_if_needed()
        page.screenshot(path=str(out / f"{where}-payments.png"))
        page.select_option(f"#payments li[data-company='{stu}'] select", "whop")
        page.wait_for_selector(f"#payments li[data-company='{stu}'] .pay-link a")
        assert "whop.com/checkout/plan_49" in page.inner_text(
            f"#payments li[data-company='{stu}']")
        page.locator(f"#payments li[data-company='{stu}']").scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        page.screenshot(path=str(out / f"{where}-payments-set.png"))
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_first_sale_check_shots(client, world, make_token, maker, owner_db, drain, where,
                                monkeypatch):
    """ADR-142: one screen with every blocker to the first real sale, in order, each done
    or not from real data. Reached from "Every step" on Home's next-action box."""
    from test_console_ui import console
    from test_whop import courses_biz

    out = OUT
    out.mkdir(parents=True, exist_ok=True)
    for v in ("WHOP_WEBHOOK_SECRET", "UPLOADPOST_API_KEY", "NETLIFY_AUTH_TOKEN",
              "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    seed(owner_db, world, maker)
    courses_biz(owner_db, world, name="Steady Trades University")
    h = auth(make_token, world.alice)
    client.post(f"/tenants/{world.tenant_a}/app/reality/start", headers=h)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(2):
        w.run_once()
    vp = {"width": 390, "height": 844} if where == "phone" else {"width": 1440, "height": 900}
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#next44 .nx-all")
        page.click("#next44 .nx-all")
        page.wait_for_selector("body[data-tab=more]")
        page.wait_for_selector("#fs-steps li[data-step=webhook_secret].open")
        page.wait_for_selector("#fs-steps li[data-step=drafts].done")
        assert page.locator("#fs-steps li[data-step=claude].is-next").count() == 1
        assert "left" in page.inner_text("#fs-sum")
        page.wait_for_timeout(1200)
        assert page.evaluate(
            "Math.abs(document.getElementById('ready44').getBoundingClientRect().top) < 200")
        page.screenshot(path=str(out / f"{where}-first-sale-check.png"))
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_run_history_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-143: the Second Brain has a searchable run history; each run has a summary from
    its real rows. Searching "netlify" finds the run whose deploy step failed."""
    from test_history import run

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    run(owner_db, world, "Draft a week of Steady Trades University posts", "succeeded",
        [("Draft posts", "succeeded", {"summary": "7 STU post drafts for the week"}, None)])
    run(owner_db, world, "Publish the landing page preview", "failed",
        [("Build the page", "succeeded", {"summary": "page built"}, None),
         ("Deploy to Netlify", "failed", None, "Netlify refused: NETLIFY_AUTH_TOKEN not set")])
    run(owner_db, world, "Buy 2 grip samples", "waiting_approval",
        [("Buy samples", "waiting_approval", None, None)])
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector("#jarvis-core")
        page.click("#jarvis-core")
        page.wait_for_selector("#jarvis-console")
        page.click("#brain-open")
        page.wait_for_selector("[data-panel=brain] .rh-run")
        assert page.locator("[data-panel=brain] .rh-run").count() >= 3
        page.fill("[data-panel=brain] .rh-q", "netlify")
        page.wait_for_selector("[data-panel=brain] .rh-count:has-text('1 run(s)')")
        item = page.locator("[data-panel=brain] .rh-run")
        assert "Problem: Netlify refused" in item.inner_text()
        item.locator(".rh-head").click()
        page.wait_for_selector("[data-panel=brain] .rh-steps")
        page.locator("[data-panel=brain] .run-history").scroll_into_view_if_needed()
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / f"{where}-run-history.png"))
        assert problems == [], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_desk_walk_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-144: walk in a door, up to a desk; the prompt names the real agent."""
    import math

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".label.ceo", state="attached", timeout=30_000)
        page.click("#walk-toggle")
        until(page, "window.__cityWalk && window.__city.walking")
        door = page.evaluate("window.__cityDoors().find((d) => d.floorId)")
        ix, iz = door["inward"]
        page.evaluate(f"window.__cityRoamTo({door['at'][0] - ix * 3}, {door['at'][2] - iz * 3}, "
                      f"{math.atan2(-ix, -iz)})")
        page.keyboard.down("w")
        until(page, "window.__city.focus === 'floor'", 45_000)
        page.keyboard.up("w")
        until(page, "window.__cityRoom() && window.__cityRoom().desks.length > 0")
        desk = page.evaluate("window.__cityRoom().desks[0]")
        page.evaluate(f"window.__cityRoamTo({desk['x']}, 5, 0)")
        page.keyboard.down("w")
        page.wait_for_selector("#desk-prompt", timeout=30_000)
        page.keyboard.up("w")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-desk-walk.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_proposal_cards_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-145: every proposed agent as a what / cost / risk card; one tap approves."""
    from test_city_ui import click3d
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    alice = auth(make_token, world.alice)
    assert len(client.post(f"/tenants/{world.tenant_a}/agents/import-agency",
                           headers=alice).json()["added"]) == 15
    Worker(maker).city_heartbeat()
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        page.evaluate("location.hash = 'more/agents45'")
        page.wait_for_selector("#pa-list .pa-card[data-agent=growth-hacker]", timeout=15_000)
        first = page.locator("#pa-list .pa-card.state-untested").first
        first.locator(".pa-approve").click()
        first.locator(".pa-state:has-text('Testing')").wait_for()
        page.locator("#agents45").scroll_into_view_if_needed()
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / f"{where}-console-proposals.png"))
        assert not errors, errors
    kw = {"device": "iPhone 15"} if where == "phone" else {"viewport": {"width": 1440,
                                                                         "height": 900}}
    with city(client, world, make_token(world.alice), **kw) as (page, problems):
        page.wait_for_selector(".label.factory", state="attached", timeout=30_000)
        click3d(page, "agent-factory")
        page.wait_for_selector("[data-panel=factory] [data-draft=growth-hacker]")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(OUT / f"{where}-city-proposals.png"))
        assert not [p for p in problems if "WebGL" not in p], problems


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_top_pick_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-146: Home shows Jackson's top pick today, Track B style, with every line."""
    from test_console_ui import console
    from test_picks import REPLY, VID

    from jackson_api import ideas as I
    from jackson_api.db import bind_tenant

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    bind_tenant(owner_db, world.tenant_a)
    I.save(owner_db, world.tenant_a, I.validate(
        REPLY["ideas"], {VID}, {"clips", "courses", "realestate"})[0], "shots")
    owner_db.commit()
    h = client.get(f"/tenants/{world.tenant_a}/app/home",
                   headers=auth(make_token, world.alice)).json()
    assert h["pick"]["pick"], h["pick"]
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        app_tab(page, "home")
        page.wait_for_selector("#pick46 .pk-t")
        page.click("#pick46 .pk-lines summary")
        page.locator("#pick46").scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT / f"{where}-top-pick.png"), full_page=where == "phone")
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_ab_posts_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-147: a post draft with its A/B variant, quality checks and the Use B button."""
    from test_ab import ab_post
    from test_console_ui import console

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    cid = ab_post(owner_db, world, 1)
    ab_post(owner_db, world, 2)
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        app_tab(page, "home")
        box = page.locator(f"[data-post='{cid}'] .ab47")
        box.wait_for(timeout=15_000)
        box.locator(".ab-other summary").click()
        page.locator(f"[data-post='{cid}']").scroll_into_view_if_needed()
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT / f"{where}-ab-post.png"))
        assert not errors, errors


@pytest.mark.parametrize("where", ["desktop", "phone"])
def test_overnight_shots(client, world, make_token, maker, owner_db, drain, where):
    """ADR-149: Home opens with the overnight self-report (real counts, spend, one thing)."""
    import uuid as _uuid

    from test_console_ui import console
    from test_overnight import _run

    from jackson_api.db import bind_tenant
    from jackson_api.models import ModelUsage
    from jackson_api.worker import TaskResult
    from jackson_api.worker_errors import NonRetryableError

    OUT.mkdir(parents=True, exist_ok=True)
    seed(owner_db, world, maker)
    hh = auth(make_token, world.alice)
    runs = [_run(client, world, hh, maker, lambda ctx: TaskResult({})) for _ in range(3)]

    def refused(ctx):
        raise NonRetryableError("Shopify refused SHOPIFY_ACCESS_TOKEN (HTTP 401)")

    _run(client, world, hh, maker, refused)
    bind_tenant(owner_db, world.tenant_a)
    for cost in (41_000, 38_000, 52_000):
        owner_db.add(ModelUsage(tenant_id=world.tenant_a, run_id=_uuid.UUID(runs[0]),
                                provider="anthropic", model="m", mode="live",
                                profile="default", input_tokens=1, output_tokens=1,
                                cost_usd_micros=cost))
    owner_db.commit()
    h = client.get(f"/tenants/{world.tenant_a}/app/home?tz=America/Chicago",
                   headers=auth(make_token, world.alice)).json()
    assert not h["overnight"]["quiet"], h["overnight"]
    vp = {"width": 390, "height": 844} if where == "phone" else None
    with console(client, world, make_token(world.alice), viewport=vp) as (page, errors):
        app_tab(page, "home")
        page.wait_for_selector("#night49 .ng-head")
        page.wait_for_timeout(500)
        page.locator("#night49").screenshot(path=str(OUT / f"{where}-overnight.png"))
        assert not errors, errors

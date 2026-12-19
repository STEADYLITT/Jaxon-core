"""ADR-254: the Command board. Jackson at the core, seven legs, each a Lead and three
sub-legs, every real agent with its real switch; beams only for drafts and reports agents
really wrote; keys as names only; Jackson answers questions about legs, agents and keys;
the hologram talks back. Screenshots go to GALAXY_SHOTS when set (CI keeps them)."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from conftest import auth
from test_console_ui import console

from jackson_api import galaxy as G
from jackson_api.models import ContentItem

SHOTS = os.environ.get("GALAXY_SHOTS")
PHONE = {"width": 390, "height": 844}


def url(world):
    return f"/tenants/{world.tenant_a}/app/galaxy"


def test_every_agent_of_every_leg_sits_in_exactly_one_place():
    assert [leg["key"] for leg in G.LEGS] == ["research", "offers", "marketing", "sales",
                                               "delivery", "retention", "data"]
    for leg in G.LEGS:
        mod = G._module(leg["module"])
        real = [a["key"] for a in mod.AGENTS]
        placed = [leg["lead"]] + [k for s in leg["subs"] for k in s["agents"]]
        assert sorted(placed) == sorted(real), leg["key"]  # nobody missing, nobody twice
        assert len(leg["subs"]) == (4 if leg["key"] == "marketing" else 3), leg["key"]
        assert all(s["agents"] for s in leg["subs"]), leg["key"]


def test_the_board_reads_real_agents_all_off_and_keys_as_names_only(client, world,
                                                                     make_token, monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "secret-whop-value")
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    t = d["totals"]
    assert (t["legs"], t["subs"], t["on"], t["fires_week"]) == (7, 22, 0, 0)
    assert t["agents"] == sum(len(G._module(leg["module"]).AGENTS) for leg in G.LEGS)
    assert all(leg["error"] is None for leg in d["legs"])
    assert d["fires"] == [] and d["week_at"] == []
    every = [a for leg in d["legs"] for a in [leg["lead"]] + [x for s in leg["subs"]
                                                               for x in s["agents"]]]
    assert all(isinstance(k, str) for a in every for k in a["keys"] + a["keys_missing"])
    assert any("WHOP_API_KEY" in a["keys"] for a in every)
    assert not any("WHOP_API_KEY" in a["keys_missing"] for a in every)
    assert "secret-whop-value" not in str(d)


def test_strangers_see_nothing(client, world, make_token):
    assert client.get(url(world)).status_code == 401
    r = client.get(url(world), headers=auth(make_token, world.bob))
    assert r.status_code in (403, 404)


def test_a_switch_shows_on_the_board(client, world, make_token):
    h = auth(make_token, world.alice)
    r = client.post(f"/tenants/{world.tenant_a}/app/marketing/leg/switch/lead", headers=h,
                    json={"on": True})
    assert r.status_code == 200, r.text
    d = client.get(url(world), headers=h).json()
    mk = next(leg for leg in d["legs"] if leg["key"] == "marketing")
    assert mk["lead"]["on"] is True and mk["totals"]["on"] == 1
    assert d["totals"]["on"] == 1


def seed_drafts(owner_db, world):
    """Two TEST drafts in Preview, tagged the way the legs tag theirs."""
    now = datetime.now(UTC)
    owner_db.add_all([
        ContentItem(tenant_id=world.tenant_a, channel="facebook", kind="post",
                    title="Marketing team 2026-12-18 · test post", body="test", hashtags=[],
                    assets=[], status="in_review", created_at=now - timedelta(hours=2),
                    review={"team": "marketing", "agent": "facebook post"}),
        ContentItem(tenant_id=world.tenant_a, channel="email", kind="email",
                    title="Retention team 2026-12-18 · test day 3 check-in", body="test",
                    hashtags=[], assets=[], status="in_review",
                    created_at=now - timedelta(days=1),
                    review={"team": "retention", "agent": "followup"}),
        ContentItem(tenant_id=world.tenant_a, channel="email", kind="email",
                    title="Retention team old · test", body="test", hashtags=[], assets=[],
                    status="in_review", created_at=now - timedelta(days=9),
                    review={"team": "retention", "agent": "followup"}),
    ])
    owner_db.commit()


def test_beams_come_only_from_drafts_agents_really_wrote_this_week(client, world,
                                                                    make_token, owner_db):
    seed_drafts(owner_db, world)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [(f["leg"], f["agent"]) for f in d["fires"]] == [("marketing", "copywriter"),
                                                           ("retention", "followup")]
    assert d["fires"][0]["title"] == "2026-12-18 · test post"
    assert d["totals"]["fires_week"] == 2 and len(d["week_at"]) == 2  # the 9-day-old one: no
    mk = next(leg for leg in d["legs"] if leg["key"] == "marketing")
    cw = next(a for s in mk["subs"] for a in s["agents"] if a["key"] == "copywriter")
    assert cw["last_fired"] == d["fires"][0]["at"]


def ask(client, world, make_token, text):
    r = client.post(f"/tenants/{world.tenant_a}/jarvis/ask",
                    headers=auth(make_token, world.alice), json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def test_jackson_answers_about_legs_agents_and_keys(client, world, make_token, monkeypatch):
    monkeypatch.delenv("INSTANTLY_API_KEY", raising=False)
    a = ask(client, world, make_token, "which agents are on?")
    assert a["answer"].startswith("7 legs,") and "0 switched on" in a["answer"]
    assert a["focus"] == {"kind": "web"} and len(a["items"]) == 7
    a = ask(client, world, make_token, "what is marketing doing?")
    assert a["answer"].startswith("Marketing: 0 of") and "Sub-legs:" in a["answer"]
    assert a["focus"] == {"kind": "leg", "key": "marketing"}
    a = ask(client, world, make_token, "what keys is sales missing?")
    assert "INSTANTLY_API_KEY" in a["items"]
    assert a["focus"] == {"kind": "leg", "key": "sales"}
    assert a["read_only"] is True
    # the older questions still go where they went
    assert ask(client, world, make_token, "how is revenue")["focus"]["key"] == "finance"


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=f"{SHOTS}/{name}.png")


def overflow(page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - window.innerWidth")


def test_the_command_board_draws_switches_views_and_talks(client, world, make_token,
                                                          owner_db):
    seed_drafts(owner_db, world)
    with console(client, world, make_token(world.alice),
                 viewport={"width": 1600, "height": 1000}) as (page, errors):
        assert page.is_visible("#tabs button[data-tab=galaxy]")
        page.evaluate("location.hash = 'galaxy'")
        page.wait_for_selector("#tab-galaxy .gx-tile")
        page.wait_for_function("() => window.__gx && window.__gx.frames > 20")
        page.wait_for_selector("#gx-live.on")
        assert page.locator(".gx-tile").count() == 7
        assert page.text_content("#gx-kpis div:nth-child(6) b") == "2"  # runs this week
        assert page.locator("#gx-tasks .gx-task").count() == 2
        page.wait_for_timeout(2500)  # the replay of this week's two real runs
        shot(page, "command-desktop")
        assert overflow(page) <= 1
        # open a leg from its tile
        page.click(".gx-tile:has-text('Marketing')")
        page.wait_for_selector("#gx-leg .gx-subblk")
        assert page.locator("#gx-leg .gx-subblk").count() == 4
        shot(page, "command-desktop-marketing")
        # the Tiers view
        page.click("#gx-mode-tiers")
        page.wait_for_function("() => window.__gx.mode === 'tiers'")
        page.click("#gx-leg .gx-x")
        page.wait_for_timeout(1200)
        shot(page, "command-desktop-tiers")
        page.click("#gx-mode-web")
        # ask from the command box: the hologram opens and answers
        page.fill("#gx-q", "what is marketing doing?")
        page.click("#gx-ask")
        page.wait_for_selector(".gx-holo:not([hidden]) .gx-ha:has-text('Marketing: 0 of')")
        assert page.evaluate("window.__gxHolo.open") is True
        page.wait_for_timeout(900)
        shot(page, "command-desktop-hologram")
        page.keyboard.press("Escape")
        page.wait_for_selector(".gx-holo", state="hidden")
        assert errors == []


def test_the_command_board_fits_a_phone(client, world, make_token, owner_db):
    seed_drafts(owner_db, world)
    with console(client, world, make_token(world.alice), viewport=PHONE) as (page, errors):
        page.evaluate("location.hash = 'galaxy'")
        page.wait_for_selector("#tab-galaxy .gx-tile")
        page.wait_for_function("() => window.__gx && window.__gx.frames > 10")
        page.wait_for_timeout(1500)
        assert overflow(page) <= 1
        shot(page, "command-phone")
        page.click("#gx-holo-open")
        page.wait_for_selector(".gx-holo:not([hidden])")
        page.fill("#gx-holo-q", "which keys are missing?")
        page.click("#gx-holo-send")
        page.wait_for_selector(".gx-ha:has-text('missing')")
        page.wait_for_timeout(700)
        shot(page, "command-phone-hologram")
        assert overflow(page) <= 1
        assert errors == []


def test_reduced_motion_still_draws_the_board(client, world, make_token):
    with console(client, world, make_token(world.alice),
                 reduced_motion="reduce") as (page, errors):
        page.evaluate("location.hash = 'galaxy'")
        page.wait_for_selector("#tab-galaxy .gx-tile")
        page.wait_for_function("() => window.__gx && window.__gx.frames > 0")
        assert errors == []

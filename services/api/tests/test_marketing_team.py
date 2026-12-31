"""ADR-247: the Marketing team (the Marketing leg). Every switch starts off; the weekly
n8n run drafts nothing until the Marketing Lead is on; the button drafts a week of drafts
for the three offers into Preview, once; held drafts can't be approved as posts; the
Ad Optimizer reads only reported numbers; keys are shown as set or missing, never read
out."""

import pytest
from conftest import auth
from sqlalchemy import select
from test_marketing import sv
from test_n8n import KEY, post

from jackson_api import marketing_team as MT
from jackson_api import n8n_bridge as B
from jackson_api.house_rules import DISCLAIMER
from jackson_api.models import AdCampaign, Business, ContentItem


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/marketing/leg{p}"


def mine(owner_db, world):
    return owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a,
        ContentItem.title.like(f"{MT.PREFIX} %"))).all()


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           owner_db, monkeypatch):
    monkeypatch.setenv("FAL_KEY", "secret-fal-value")
    monkeypatch.delenv("META_ACCESS_TOKEN", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in MT.AGENTS]
    assert len(d["agents"]) == 13
    assert not any(a["on"] for a in d["agents"])
    assert d["totals"]["on"] == 0
    vm = next(a for a in d["agents"] if a["key"] == "video_maker")
    assert {"name": "FAL_KEY", "set": True} in vm["keys"]
    ad = next(a for a in d["agents"] if a["key"] == "ad_launcher")
    assert "META_ACCESS_TOKEN" in ad["keys_missing"]
    assert "secret-fal-value" not in str(d)
    poster = next(a for a in d["agents"] if a["key"] == "social_poster")
    assert poster["state"] == "manual" and poster["can_switch"] is False


def test_only_the_owner_switches_and_manual_agents_cant_be_switched_on(
        client, world, make_token, owner_db):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(url(world, "/switch/social_poster"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    r = client.post(url(world, "/switch/nobody"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["on"] is True
    assert next(a for a in r.json()["board"]["agents"] if a["key"] == "lead")["on"]
    r = client.post(url(world, "/switch/lead"), json={"on": False},
                    headers=auth(make_token, world.alice))
    assert r.json()["on"] is False
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["on"] == 0


def test_the_button_drafts_a_week_once_and_nothing_goes_out(client, world, make_token,
                                                            owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.post(url(world, "/draft-week"), headers=h).json()
    # per offer: 2 posts, video brief, DM script, ad idea; plus one SU newsletter
    assert r["drafted"] == 3 * 5 + 1, r
    assert r["missing_businesses"] == []
    again = client.post(url(world, "/draft-week"), headers=h).json()
    assert again["drafted"] == 0
    items = mine(owner_db, world)
    assert len(items) == 16
    assert all(c.status == "in_review" for c in items)
    assert not any(c.external_post_id for c in items)
    for c in items:
        if c.kind in ("video_brief", "dm", "ad_idea"):
            assert (c.review or {}).get("held"), c.title
        stu = "Steady Trades University" in c.title or "Replay Trainer" in c.title
        if stu:
            assert DISCLAIMER in c.body, c.title
        for bad in ("guarantee", "get rich", "$", "win rate", "base44"):
            assert bad not in c.body.lower(), (c.title, bad)  # no prices, no hype
    xs = [c for c in items if c.channel == "x"]
    assert xs and all(len(c.body) <= 280 for c in xs)
    posts = [c for c in items if c.kind == "post"]
    assert len(posts) == 6 and all((c.ab or {}).get("b") for c in posts)
    assert all(DISCLAIMER in c.ab["b"]["body"] for c in posts
               if "Make It" not in c.title)
    letter = next(c for c in items if c.channel == "email")
    assert "Reply STOP" in letter.body and "{postal_address}" in letter.body
    links = " ".join(c.body for c in items)
    assert "https://www.makeitcommand.com" in links
    assert "https://steadytradesuniversity.com/apply?offer=one_on_one" in links
    d = client.get(url(world), headers=h).json()
    assert d["totals"]["waiting"] == 16 and d["totals"]["posted"] == 0


def test_held_drafts_cant_be_approved(client, world, make_token, owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    client.post(url(world, "/draft-week"), headers=h)
    held = next(c for c in mine(owner_db, world) if c.kind == "ad_idea")
    from jackson_api.preview import sha

    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{held.id}/approve",
                    json={"hash": sha(held.body)}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "held"


def test_weekly_n8n_run_drafts_nothing_until_the_lead_is_on(client, world, make_token,
                                                            owner_db, keyed):
    sv(owner_db, world)
    ev = {"type": "marketing.week", "source": "n8n:marketing-weekly",
          "event_id": "mkt-1", "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert mine(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "mkt-2"})
    assert mine(owner_db, world) == []  # the Lead is on, but no agent is
    client.post(url(world, "/switch/copywriter"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "mkt-3"})
    items = mine(owner_db, world)
    assert len(items) == 6 and {c.kind for c in items} == {"post"}


def test_optimizer_reads_only_reported_numbers(client, world, make_token, owner_db):
    sv(owner_db, world)
    h = auth(make_token, world.alice)
    d = client.get(url(world), headers=h).json()
    assert d["optimizer"] == []  # off
    client.post(url(world, "/switch/ad_optimizer"), json={"on": True}, headers=h)
    assert client.get(url(world), headers=h).json()["optimizer"] == []  # no ads yet
    stu = owner_db.scalar(select(Business.id).where(
        Business.tenant_id == world.tenant_a, Business.name == "Steady Trades University"))
    for spend, res in ((2500, 0), (1000, 4), (1000, 2), (500, None)):
        owner_db.add(AdCampaign(tenant_id=world.tenant_a, business_id=stu, platform="meta",
                                name="t", objective="traffic", daily_budget_cents=1000,
                                status="paused", external_campaign_id=f"c{spend}{res}",
                                spend_cents_reported=spend, results=res))
    owner_db.commit()
    got = client.get(url(world), headers=h).json()["optimizer"]
    says = sorted(g["say"] for g in got)
    assert says == ["cut", "keep", "keep", "wait"]
    best = [g for g in got if "Cheapest" in g["line"]]
    assert len(best) == 1 and "$2.50 each" in best[0]["line"]


def test_console_shows_the_marketing_team_card(client):
    page = client.get("/console").text
    assert "/console/mteam.js" in page
    js = client.get("/console/mteam.js")
    assert js.status_code == 200
    for needed in ("/app/marketing/leg", "/app/marketing/leg/switch/", "/leg/draft-week"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "marketingTeamCard" in client.get("/console/jackson.js").text

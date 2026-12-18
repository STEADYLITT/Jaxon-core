"""ADR-249: the Research team (the Research leg). Every switch starts off; the weekly n8n
run does nothing until the Research Lead is on; the button scores the open ideas and saves
a read-only top-three report from what's already saved (it never scrapes, launches, posts
or sends); the weekly trend pull has its own switch and only files a capped request that
waits for Steady's OK; keys are shown as set or missing, never read out."""

from datetime import UTC, datetime

import pytest
from conftest import auth
from sqlalchemy import func, select, update
from test_n8n import KEY, post

from jackson_api import n8n_bridge as B
from jackson_api import research_team as RT
from jackson_api.models import (
    ContentItem,
    MemoryRecord,
    Opportunity,
    OutreachMessage,
    Task,
    Ticket,
    WorkflowRun,
)


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv(B.KEY_VAR, KEY)


def url(world, p=""):
    return f"/tenants/{world.tenant_a}/app/research/leg{p}"


def reports(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == world.tenant_a,
        MemoryRecord.key.like(f"{RT.REPORT}%"), MemoryRecord.status == "active")).all()


def runs(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(WorkflowRun).where(
        WorkflowRun.tenant_id == world.tenant_a)).all()


def seed(owner_db, world):
    """Three open ideas, one rejected idea and one unhappy customer message."""
    now = datetime.now(UTC).isoformat()
    t = world.tenant_a
    rows = [
        Opportunity(tenant_id=t, title="Trading chart class for beginners",
                    dedupe_key="idea:courses:rt-a", category="courses", status="new",
                    created_by="run", summary="People ask how to read entries and exits.",
                    signals=[], sources=[{"url": "https://a.example/1", "fact": "x"},
                                         {"url": "https://b.example/2", "fact": "y"}],
                    economics={"monthly_profit_usd": 500.0},
                    scores={"probability": 0.5, "test": {"offer": "a starter class"}},
                    score=50.0, uncertainty=0.5),
        Opportunity(tenant_id=t, title="Phone stand", dedupe_key="phone-stand",
                    category="ecommerce", status="new", created_by="run",
                    signals=[{"type": "search_interest", "value": 80.0,
                              "source_url": "https://trends.example/stand",
                              "observed_at": now, "note": ""},
                             {"type": "avg_price", "value": 19.99,
                              "source_url": "https://shop.example/stand",
                              "observed_at": now, "note": ""}],
                    sources=["https://trends.example/stand", "https://shop.example/stand"],
                    scores={"components": {"demand": 0.8, "margin": 0.6}},
                    score=60.0, uncertainty=0.4),
        Opportunity(tenant_id=t, title="Duplex wholesale in Harrisburg",
                    dedupe_key="idea:realestate:rt-b", category="realestate",
                    status="researching", created_by="run", signals=[],
                    sources=[{"url": "https://c.example/3", "fact": "z"}],
                    scores={"probability": 0.3}, score=30.0, uncertainty=0.7),
        Opportunity(tenant_id=t, title="Rejected thing", dedupe_key="rt-rejected",
                    category="courses", status="rejected", created_by="run", signals=[],
                    sources=[], scores={}, score=99.0, uncertainty=0.1),
        Ticket(tenant_id=t, channel="email", from_address="someone@example.com",
               subject="Help", body="This is not working, I want a refund", mood="upset",
               mood_reasons=["not working", "refund"]),
    ]
    owner_db.add_all(rows)
    owner_db.commit()
    return {o.title: o.id for o in rows if isinstance(o, Opportunity)}


def test_every_switch_starts_off_and_keys_are_never_shown(client, world, make_token,
                                                           monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "secret-apify-value")
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert [a["key"] for a in d["agents"]] == [a["key"] for a in RT.AGENTS]
    assert len(d["agents"]) == 5
    assert not any(a["on"] for a in d["agents"])
    assert not any(p["on"] for p in d["pulls"])
    assert d["totals"]["on"] == 0 and d["totals"]["pulls_on"] == 0
    scout = next(a for a in d["agents"] if a["key"] == "trend_scout")
    assert {"name": "APIFY_TOKEN", "set": True} in scout["keys"]
    assert "YOUTUBE_API_KEY" in scout["keys_missing"]
    assert "secret-apify-value" not in str(d)
    assert d["report"] is None
    assert "base44" not in str(d).lower()


def test_only_the_owner_switches_and_unknown_agents_are_refused(client, world, make_token):
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.carol))
    assert r.status_code == 403
    r = client.post(url(world, "/switch/nobody"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 422
    r = client.post(url(world, "/switch/lead"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["on"] is True
    assert next(a for a in r.json()["board"]["agents"] if a["key"] == "lead")["on"]
    r = client.post(url(world, "/switch/trend_pull"), json={"on": True},
                    headers=auth(make_token, world.alice))
    assert r.status_code == 200 and r.json()["board"]["pulls"][0]["on"] is True
    for k in ("lead", "trend_pull"):
        r = client.post(url(world, f"/switch/{k}"), json={"on": False},
                        headers=auth(make_token, world.alice))
        assert r.json()["on"] is False
    d = client.get(url(world), headers=auth(make_token, world.alice)).json()
    assert d["totals"]["on"] == 0 and d["totals"]["pulls_on"] == 0


def test_the_button_ranks_saved_ideas_and_nothing_is_launched_or_scraped(
        client, world, make_token, owner_db, monkeypatch):
    monkeypatch.setenv("APIFY_TOKEN", "secret-apify-value")  # even with Apify connected
    ids = seed(owner_db, world)
    h = auth(make_token, world.alice)
    r = client.post(url(world, "/run"), headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ideas"] == 3  # the rejected idea is left out
    assert [t["title"] for t in out["top"]] == [
        "Trading chart class for beginners", "Phone stand", "Duplex wholesale in Harrisburg"]
    first = out["top"][0]
    assert first["score"] == 70.0 and first["missing"] == []
    assert "Steady Trades University" in first["fits"]
    assert "profit" in out["top"][2]["missing"]  # never guessed
    text = out["report"]
    assert "Read-only" in text and "secret-apify-value" not in text
    assert "https://trends.example/stand" in text  # the Trend Scout, cited
    assert "$19.99" in text  # the Competitor Watcher, cited
    assert "'refund' in 1 message" in text  # the Pain-Point Miner, by the words used
    assert "someone@example.com" not in text  # no addresses in the report
    # saved where the ideas live, statuses untouched
    owner_db.expire_all()
    a = owner_db.get(Opportunity, ids["Trading chart class for beginners"])
    assert a.scores["research_team"]["score"] == 70.0 and a.status == "new"
    assert a.scores["probability"] == 0.5  # the idea's own numbers are kept
    assert owner_db.get(Opportunity, ids["Rejected thing"]).status == "rejected"
    # nothing launched, scraped, drafted or sent
    assert runs(owner_db, world) == []
    assert owner_db.scalar(select(func.count()).select_from(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a)) == 0
    assert owner_db.scalar(select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == world.tenant_a)) == 0
    # one report per week: running it again replaces it
    client.post(url(world, "/run"), headers=h)
    reps = reports(owner_db, world)
    assert len(reps) == 1 and reps[0].key == f"{RT.REPORT}{RT.week_label()}"
    d = client.get(url(world), headers=h).json()
    assert d["report"]["week"] == RT.week_label() and len(d["report"]["top"]) == 3
    assert d["totals"]["top"] == 3


def test_weekly_n8n_run_does_nothing_until_the_lead_is_on(client, world, make_token,
                                                          owner_db, keyed, monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    seed(owner_db, world)
    ev = {"type": "research.run", "source": "n8n:research-run", "event_id": "rs-1",
          "data": {}}
    r = post(client, world, ev)
    assert r.status_code == 200, r.text
    assert "switched off" in r.json()["recorded"]
    assert reports(owner_db, world) == []
    h = auth(make_token, world.alice)
    client.post(url(world, "/switch/lead"), json={"on": True}, headers=h)
    post(client, world, {**ev, "event_id": "rs-2"})
    assert reports(owner_db, world) == []  # the Lead is on, but no agent is
    client.post(url(world, "/switch/idea_scorer"), json={"on": True}, headers=h)
    r = post(client, world, {**ev, "event_id": "rs-3"})
    assert "report saved" in r.json()["recorded"], r.text
    reps = reports(owner_db, world)
    assert len(reps) == 1 and reps[0].source_detail["pieces"] == ["scores"]
    assert "Trend Scout" not in reps[0].content  # its agent is off
    assert runs(owner_db, world) == []


def test_the_trend_pull_only_files_a_request_that_waits_for_ok(client, world, make_token,
                                                               owner_db, keyed,
                                                               monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    h = auth(make_token, world.alice)
    for k in ("lead", "trend_scout", "trend_pull"):
        client.post(url(world, f"/switch/{k}"), json={"on": True}, headers=h)
    ev = {"type": "research.run", "source": "n8n:research-run", "event_id": "rp-1",
          "data": {}}
    r = post(client, world, ev)
    assert "Apify isn't connected" in r.json()["recorded"], r.text
    assert runs(owner_db, world) == []
    monkeypatch.setenv("APIFY_TOKEN", "secret-apify-value")
    r = post(client, world, {**ev, "event_id": "rp-2"})
    assert "waiting for your OK" in r.json()["recorded"], r.text
    got = runs(owner_db, world)
    assert len(got) == 1 and got[0].idempotency_key == f"research-pull-{RT.week_label()}"
    task = owner_db.scalar(select(Task).where(Task.run_id == got[0].id))
    assert task.kind == "web_research" and task.input["kind"] == "trends"
    assert task.status != "succeeded"  # nothing ran: the worker asks first, then Apify
    r = post(client, world, {**ev, "event_id": "rp-3"})
    assert "already filed" in r.json()["recorded"]
    assert len(runs(owner_db, world)) == 1
    owner_db.execute(update(WorkflowRun).where(WorkflowRun.id == got[0].id)
                     .values(paused=True))  # leave nothing queued for other tests
    owner_db.commit()


def test_console_shows_the_research_team_card(client):
    page = client.get("/console").text
    assert "/console/researchteam.js" in page
    js = client.get("/console/researchteam.js")
    assert js.status_code == 200
    for needed in ("/app/research/leg", "/app/research/leg/switch/", "/leg/run"):
        assert needed in js.text
    assert "innerHTML" not in js.text  # text only
    assert "researchTeamCard" in client.get("/console/jackson.js").text

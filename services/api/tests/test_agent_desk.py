"""ADR-078: every agent's desk is fully filled in. Click any of a company's 48 agents (or the
Brain) in the City: role, playbook, hands with LIVE / MOCK, triggers, KPIs from real rows
only (no data -> null with the reason), its escalation rule and its autonomy level."""

import pytest
from conftest import auth

from jackson_api import company as CO


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_every_agent_in_the_catalog_is_filled_in():
    roles = (CO.BRAIN, *CO.AGENTS)
    assert len(CO.AGENTS) == 48
    for a in roles:
        for f in ("role", "playbook", "hands", "triggers", "kpis", "escalation"):
            assert getattr(a, f), (a.key, f)
        assert a.autonomy in CO.AUTONOMY


def test_each_desk_is_complete_and_honest(client, world, alice, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    bid = world.biz_a
    for a in (CO.BRAIN, *CO.AGENTS):
        r = client.get(f"/tenants/{world.tenant_a}/companies/{bid}/agents/{a.key}", headers=alice)
        assert r.status_code == 200, (a.key, r.text)
        d = r.json()
        for f in ("role", "playbook", "hands", "triggers", "kpis", "escalation", "autonomy_label"):
            assert d[f], (a.key, f)
        for h in d["hands"]:
            assert h["mode"] in ("LIVE", "MOCK", "ERROR", "INTERNAL"), (a.key, h)
            assert h["mode"] != "MOCK" or h["missing"] or h["id"] == "reddit", (a.key, h)
        for k in d["kpis"]:  # a number from a source, or nothing with the reason
            assert (k["value"] is not None and k["source"]) or (k["value"] is None and k["note"]), \
                (a.key, k)
    tr = client.get(f"/tenants/{world.tenant_a}/companies/{bid}/agents/trend_researcher",
                    headers=alice).json()
    modes = {h["id"]: h["mode"] for h in tr["hands"]}
    assert modes["youtube"] == "LIVE"
    assert "yt-kkk" not in str(tr)  # names only, never values
    assert client.get(f"/tenants/{world.tenant_a}/companies/{bid}/agents/nobody",
                      headers=alice).status_code == 404


def test_click_an_agent_in_the_city_opens_its_desk(client, world, make_token, maker, owner_db,
                                                   drain):
    from test_city_ui import city, until

    from jackson_api.worker import Worker

    Worker(maker).city_heartbeat()
    with city(client, world, make_token(world.alice)) as (page, problems):
        until(page, "window.__cityFlyTo !== undefined")
        page.evaluate(f"window.__cityFlyTo({{kind: 'company', id: '{world.biz_a}', chief: 'cfo'}})")
        panel = page.wait_for_selector("[data-panel=company] [data-chief=cfo]")
        assert len(page.query_selector_all("[data-panel=company] .agent-row")) == 49
        panel.query_selector("[data-agent=refund_desk]").click()
        page.wait_for_selector("[data-panel=desk] [data-desk=refund_desk]")
        txt = page.text_content("[data-panel=desk]")
        for f in ("Role", "Playbook", "Hands", "Triggers", "KPIs", "Escalation", "Autonomy"):
            assert f in txt
        assert "Steady approves" in txt and "Level 1: drafts only" in txt
        assert page.query_selector("[data-panel=desk] .badge")  # LIVE / MOCK on each hand
        page.click("[data-panel=desk] .back")
        page.wait_for_selector("[data-panel=company]")
        assert problems == [], problems

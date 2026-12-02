"""ADR-084: Launch readiness. For every Launch step and connection: LIVE or MOCK, exactly
which variable unblocks it, and three plain steps. Names only, never values."""

import pytest
from conftest import auth

from jackson_api import ventures as V

KEY = "yt-" + "k" * 30


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_every_step_and_connection_says_what_unblocks_it(client, world, alice, monkeypatch):
    for k in ("APIFY_TOKEN", "UPLOADPOST_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("YOUTUBE_API_KEY", KEY)
    r = client.get(f"/tenants/{world.tenant_a}/readiness", headers=alice).json()
    steps = {s["kind"]: s for s in r["steps"]}
    assert set(steps) == set(V.STEPS)
    rs = steps["research"]
    assert rs["state"] == "BLOCKED" and rs["missing"] == ["APIFY_TOKEN"]
    assert rs["fix"][0]["variables"] == ["APIFY_TOKEN"] and len(rs["fix"][0]["instructions"]) == 3
    ins = rs["fix"][0]["instructions"]
    assert "Railway" in ins[1] and "Test" in ins[2]
    assert steps["social_post"]["state"] == "DRAFTS ONLY"
    assert steps["human"]["state"] == "YOU"
    assert steps["store_build"]["state"] == "BLOCKED"  # no shopify.drafts grant yet
    conns = {c["id"]: c for c in r["connectors"]}
    assert conns["youtube"]["mode"] == "LIVE" and conns["youtube"]["instructions"] == []
    assert conns["research"]["mode"] == "MOCK" and len(conns["research"]["instructions"]) == 3
    assert KEY not in str(r)  # names only
    assert r["summary"]["live"] >= 1 and r["summary"]["steps_blocked"] >= 1


def test_granting_shopify_drafts_readies_the_store_build(client, world, alice):
    client.post(f"/tenants/{world.tenant_a}/tool-grants", headers=alice,
                json={"tool_name": "shopify.drafts", "business_id": str(world.biz_a)})
    r = client.get(f"/tenants/{world.tenant_a}/readiness", headers=alice).json()
    assert {s["kind"]: s for s in r["steps"]}["store_build"]["state"] == "READY"


def test_readiness_in_the_console_and_the_city(client, world, make_token, maker, owner_db,
                                              drain, monkeypatch):
    from test_city_ui import city
    from test_console_ui import console

    from jackson_api.worker import Worker

    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.wait_for_selector("#rd-steps li[data-state=BLOCKED]:has-text('research')",
                               state="attached")  # folded under "Every Launch step"
        assert "APIFY_TOKEN" in page.text_content("#rd-steps")
        assert errors == []
    Worker(maker).city_heartbeat()
    with city(client, world, make_token(world.alice)) as (page, problems):
        page.click("#live-drawer > summary")  # ADR-122: the LIVE list is a drawer
        page.click("#readiness-open")
        page.wait_for_selector("[data-panel=readiness] [data-step=research]")
        assert "APIFY_TOKEN" in page.text_content("[data-panel=readiness] [data-step=research]")
        assert problems == [], problems

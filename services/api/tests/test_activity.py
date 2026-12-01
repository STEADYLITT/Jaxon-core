"""ADR-093: the work timeline shows what each agent actually did, from real rows: the
agent, the task, each tool call (Claude with model and LIVE/MOCK), the cost, the last log
lines and the outcome. Work that waits or runs is listed first."""

import uuid

import pytest
from conftest import auth
from test_ideas import REPLY, router, sources  # noqa: F401 - fixture

from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_timeline_shows_tools_cost_logs_and_outcome(client, world, alice, maker, drain,
                                                    sources, monkeypatch):  # noqa: F811
    monkeypatch.setenv("APIFY_TOKEN", "apify-test")
    client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                json={"idempotency_key": uuid.uuid4().hex})
    w = Worker(maker, router=router(REPLY, {}), retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    r = client.get(f"/tenants/{world.tenant_a}/activity", headers=alice).json()
    assert r["waiting"] == 1 and r["running"] == 0
    first, scan = r["rows"][0], r["rows"][1]
    assert first["status"] == "waiting_approval" and first["outcome"] == "waiting for your yes"
    assert scan["status"] == "succeeded" and scan["kind"] == "idea_scan"
    assert scan["tools"][0]["tool"] == "Claude"
    assert scan["tools"][0]["detail"].startswith("claude-opus-5-5 · LIVE · standard")
    assert scan["cost_usd"] > 0 and r["cost_usd"] >= scan["cost_usd"]
    assert any(line.startswith("evidence: 1 real sources (youtube 1)") for line in scan["logs"])
    assert scan["outcome"].startswith("1 sourced ideas from 1 pieces of evidence")
    assert scan["agent"] and scan["started_at"] and scan["seconds"] is not None
    other = client.get(f"/tenants/{world.tenant_b}/activity", headers=alice)
    assert other.status_code in (403, 404)


def test_empty_timeline(client, world, alice):
    r = client.get(f"/tenants/{world.tenant_a}/activity", headers=alice).json()
    assert r == {"rows": [], "running": 0, "waiting": 0, "cost_usd": 0}

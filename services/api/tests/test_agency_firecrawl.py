"""ADR-137: agency-agents proposals in the Agent Factory; Firecrawl research (capped,
read-only, MOCK with no content until FIRECRAWL_API_KEY is set)."""

import json
import uuid

import httpx
import pytest
from conftest import auth, fast_worker, new_run, run_state
from sqlalchemy import select

from jackson_api import connections as C
from jackson_api.agency_agents import AGENCY_AGENTS, RULES
from jackson_api.agents import validate_spec
from jackson_api.connectors import firecrawl as F
from jackson_api.models import AgentSpec, ToolCall, ToolGrant, User
from jackson_api.worker import TaskResult
from jackson_api.worker_errors import NonRetryableError


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    for v in ("FIRECRAWL_API_KEY", "FIRECRAWL_DAILY_CALLS", "FIRECRAWL_CENTS_PER_CALL"):
        monkeypatch.delenv(v, raising=False)
    F._day.update(date=None, calls=0)


# --- agency-agents proposals -----------------------------------------------------------------

def test_agency_proposals_are_drafts_once_with_their_source(client, world, make_token,
                                                            owner_db):
    h = auth(make_token, world.alice)
    url = f"/tenants/{world.tenant_a}/agents/import-agency"
    added = client.post(url, headers=h).json()["added"]
    assert 10 <= len(added) <= 15 and len(added) == len(AGENCY_AGENTS)
    assert client.post(url, headers=h).json()["added"] == []  # idempotent
    specs = owner_db.scalars(select(AgentSpec).where(
        AgentSpec.tenant_id == world.tenant_a, AgentSpec.created_by == "import")).all()
    assert {s.name for s in specs} == set(added)
    for s in specs:
        assert s.status == "draft" and s.version == 1
        assert s.source_ref.startswith("https://github.com/msitarzewski/agency-agents/")
        assert RULES in s.instructions
        assert validate_spec(s)["ok"], (s.name, validate_spec(s))
    # they wait at the Agent Factory as proposals
    f = client.get(f"/tenants/{world.tenant_a}/city/state", headers=h).json()["factory"]
    shown = {d["name"] for d in f["drafts"]}
    assert set(added) <= shown
    # only the owner imports
    r = client.post(url, headers=auth(make_token, world.carol))
    assert r.status_code == 403


def test_agency_seed_never_touches_an_agent_steady_already_has(client, world, make_token,
                                                               owner_db):
    h = auth(make_token, world.alice)
    r = client.post(f"/tenants/{world.tenant_a}/agents", headers=h, json={
        "name": "growth-hacker", "role": "Mine", "objective": "my own", "instructions": "x",
        "allowed_tools": [], "success_tests": [], "escalation": "ask"})
    assert r.status_code == 201, r.text
    added = client.post(f"/tenants/{world.tenant_a}/agents/import-agency",
                        headers=h).json()["added"]
    assert "growth-hacker" not in added
    mine = owner_db.scalars(select(AgentSpec).where(AgentSpec.tenant_id == world.tenant_a,
                                                    AgentSpec.name == "growth-hacker")).all()
    assert [m.role for m in mine] == ["Mine"]


# --- Firecrawl --------------------------------------------------------------------------------

class FakeFirecrawl:
    def __init__(self, status=200):
        self.status, self.calls = status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path,
                           json.loads(request.content or b"{}")))
        assert request.headers["authorization"] == "Bearer fc-test"
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "nope"})
        if request.url.path == "/v1/scrape":
            return httpx.Response(200, json={"success": True, "data": {
                "markdown": "# Gadgets\nReal page text", "metadata": {
                    "title": "Gadgets", "sourceURL": "https://example.com/g",
                    "statusCode": 200}}})
        if request.url.path == "/v1/search":
            return httpx.Response(200, json={"success": True, "data": [
                {"url": f"https://example.com/{i}", "title": f"R{i}", "markdown": f"text {i}"}
                for i in range(8)]})
        if request.url.path == "/v1/team/credit-usage":
            return httpx.Response(200, json={"success": True,
                                             "data": {"remaining_credits": 2875}})
        return httpx.Response(404)


def test_firecrawl_without_a_key_is_mock_with_no_content():
    out = F.run("https://example.com", None)
    assert out["mode"] == "mock" and out["results"] == []
    assert "FIRECRAWL_API_KEY" in out["note"] and "No content is made up" in out["note"]


def test_firecrawl_reads_a_page_and_searches_top_5(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-test")
    fake = FakeFirecrawl()
    client = httpx.Client(transport=httpx.MockTransport(fake))
    page = F.run("https://example.com/g", None, client=client)
    assert page["mode"] == "live" and page["results"][0]["title"] == "Gadgets"
    assert page["results"][0]["url"] == "https://example.com/g"
    found = F.run(None, "best home gadgets 2026", client=client)
    assert len(found["results"]) == 5 and found["results"][0]["url"] == "https://example.com/0"
    assert fake.calls[1][2]["limit"] == 5


def test_firecrawl_daily_cap_and_plain_words(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setenv("FIRECRAWL_DAILY_CALLS", "2")
    client = httpx.Client(transport=httpx.MockTransport(FakeFirecrawl()))
    F.run("https://example.com/a", None, client=client)
    F.run("https://example.com/b", None, client=client)
    with pytest.raises(NonRetryableError, match="daily cap"):
        F.run("https://example.com/c", None, client=client)
    F._day.update(date=None, calls=0)
    bad = httpx.Client(transport=httpx.MockTransport(FakeFirecrawl(401)))
    with pytest.raises(NonRetryableError, match="refused FIRECRAWL_API_KEY"):
        F.run("https://example.com/a", None, client=bad)
    broke = httpx.Client(transport=httpx.MockTransport(FakeFirecrawl(402)))
    with pytest.raises(NonRetryableError, match="out of credits"):
        F.run("https://example.com/a", None, client=broke)


def test_firecrawl_tool_goes_through_the_gateway_and_is_mock_labelled(
        client, world, make_token, maker, owner_db, drain):
    run_id = new_run(client, world, make_token, objective="Research gadget demand")
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    owner_db.add(ToolGrant(tenant_id=world.tenant_a, tool_name="web.firecrawl",
                           status="active", config={}, granted_by=uid))
    owner_db.commit()
    seen = {}

    def handler(ctx):
        seen["out"] = ctx.use_tool("web.firecrawl", {"query": "home gadgets demand"})
        return TaskResult({"ok": True})

    fast_worker(maker, {"plan": handler}).run_once()
    run, _ = run_state(owner_db, run_id)
    assert run.status == "succeeded"
    assert seen["out"]["output"]["mode"] == "mock"
    call = owner_db.scalar(select(ToolCall).where(ToolCall.run_id == uuid.UUID(run_id)))
    assert call.tool_name == "web.firecrawl" and call.status == "succeeded"


def test_firecrawl_tool_needs_a_grant(client, world, make_token, maker, owner_db, drain):
    run_id = new_run(client, world, make_token, objective="Research without permission")

    def handler(ctx):
        ctx.use_tool("web.firecrawl", {"query": "anything at all"})
        return TaskResult({})

    fast_worker(maker, {"plan": handler}).run_once()
    run, tasks = run_state(owner_db, run_id)
    assert tasks[0].status in ("failed", "queued") and "not granted" in (tasks[0].error or "")


def test_firecrawl_on_connections_with_a_working_test(client, world, make_token, monkeypatch):
    h = auth(make_token, world.alice)
    rows = {c["id"]: c for c in client.get(f"/tenants/{world.tenant_a}/admin/connectors",
                                           headers=h).json()}
    fc = rows["firecrawl"]
    assert fc["mode"] == "MOCK" and "FIRECRAWL_API_KEY" in json.dumps(fc)
    assert "Firecrawl" in fc["without"] and fc["testable"]
    monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-test")
    monkeypatch.setattr(C, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(FakeFirecrawl())))
    r = client.post(f"/tenants/{world.tenant_a}/admin/connectors/firecrawl/test", headers=h)
    assert r.status_code == 200, r.text
    assert "2875" in r.text

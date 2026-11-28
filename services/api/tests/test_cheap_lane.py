"""ADR-071: the cheap model lane. Low-stakes bulk work runs on an open-source model when it's
reachable; otherwise Claude, automatically, and it's logged. Finance shows which model ran
and the (estimated) saving. Claude stays the brain."""

import httpx
import pytest
from conftest import auth
from sqlalchemy import select

from jackson_api import connections as C
from jackson_api.models import ModelUsage, RunEvent
from jackson_api.models_ai.base import ModelRequest, ModelResponse
from jackson_api.models_ai.mock_provider import MockProvider
from jackson_api.models_ai.router import ModelRouter
from jackson_api.worker import TaskResult, Worker


class FakeLocal:
    name = "local"
    default_model = "hermes3"

    def __init__(self, up=True):
        self.up, self.calls = up, 0

    def available(self):
        return True

    def complete(self, req, model):
        self.calls += 1
        if not self.up:
            raise httpx.ConnectError("connection refused")
        return ModelResponse(text='{"agent": "daily_report"}', provider="local", model=model,
                             mode="live", input_tokens=1000, output_tokens=200)


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_bulk_uses_claude_when_no_local_model(monkeypatch):
    monkeypatch.delenv("LOCAL_MODEL_BASE_URL", raising=False)
    r = ModelRouter().select("bulk")
    assert "no local model" in r.reason and r.fallback is None
    local = ModelRouter(providers={"local": FakeLocal(), "anthropic": MockProvider()})
    r = local.select("bulk")
    assert r.provider.name == "local" and r.model == "hermes3" and r.fallback is not None
    # the brain never uses the cheap lane
    for prof in ("planning", "standard", "fast"):
        assert local.select(prof).provider.name != "local"


def _bulk(ctx):
    r = ctx.call_model("bulk", ModelRequest(system="route", user="x", max_tokens=50))
    return TaskResult({"ran_on": f"{r.provider}/{r.model}", "notes": r.notes})


def _go(client, world, alice, maker, local):
    w = Worker(maker, handlers={"plan": _bulk}, retry_base_seconds=0,
               router=ModelRouter(providers={"local": local}))
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=alice, json={
        "type": "PLAN", "objective": "tag leads", "idempotency_key": f"k-{id(local)}"})
    assert r.status_code == 201, r.text
    w.run_once()
    return r.json()["id"]


def test_local_runs_bulk_and_finance_shows_the_saving(client, world, alice, maker, owner_db,
                                                      drain):
    local = FakeLocal()
    _go(client, world, alice, maker, local)
    u = owner_db.scalar(select(ModelUsage).where(ModelUsage.tenant_id == world.tenant_a))
    assert u.provider == "local" and u.model == "hermes3" and u.cost_usd_micros == 0
    f = client.get(f"/tenants/{world.tenant_a}/finance/model-lanes", headers=alice).json()
    lane = next(x for x in f["lanes"] if x["provider"] == "local")
    # 1000 in + 200 out at Claude's list price (4 / 20 USD per Mtok) = $0.008
    assert lane["saved_vs_claude_usd"] == pytest.approx(0.008)
    assert f["month_saved_estimate_usd"] == pytest.approx(0.008)
    assert f["recent"][0]["ran_on"] == "local/hermes3"


def test_unreachable_local_falls_back_to_claude_and_logs_it(client, world, alice, maker,
                                                           owner_db, drain):
    down = FakeLocal(up=False)
    _go(client, world, alice, maker, down)
    assert down.calls == 1
    u = owner_db.scalar(select(ModelUsage).where(ModelUsage.tenant_id == world.tenant_a))
    assert u.provider != "local"  # Claude's route served it (MOCK in tests: no key)
    ev = owner_db.scalar(select(RunEvent).where(RunEvent.tenant_id == world.tenant_a,
                                                RunEvent.type == "model.fallback"))
    assert "fell back to Claude" in ev.data["reason"] and ev.data["from"] == "local/hermes3"
    f = client.get(f"/tenants/{world.tenant_a}/finance/model-lanes", headers=alice).json()
    assert f["fallbacks_this_month"] == 1


def test_connections_test_button(client, world, alice, monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL_BASE_URL", "https://ollama.example.com/v1")
    monkeypatch.setenv("LOCAL_MODEL_NAME", "hermes3")
    monkeypatch.setenv("LOCAL_MODEL_API_KEY", "lk-" + "x" * 30)
    seen = []

    def handler(req):
        seen.append(req.headers.get("authorization"))
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "hermes3"}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})
    monkeypatch.setattr(C, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    t = client.post(f"/tenants/{world.tenant_a}/admin/connectors/local_model/test",
                    headers=alice).json()
    assert t["ok"], t
    assert t["result"]["model"] == "hermes3" and "lk-" not in str(t)
    assert seen[0] == "Bearer lk-" + "x" * 30
    monkeypatch.setenv("LOCAL_MODEL_NAME", "llama-nope")
    t = client.post(f"/tenants/{world.tenant_a}/admin/connectors/local_model/test",
                    headers=alice).json()
    assert not t["ok"] and "isn't on this endpoint" in str(t)


def test_console_model_lanes_panel(client, world, alice, make_token, maker, owner_db, drain):
    from test_console_ui import console

    _go(client, world, alice, maker, FakeLocal())
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.wait_for_selector("#ml-sum:has-text('Saved by the cheap lane')")
        assert "local/hermes3" in page.text_content("#ml-lanes")
        assert errors == []

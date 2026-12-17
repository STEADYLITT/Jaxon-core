"""ADR-243: one routing table by job, through one gateway (OpenRouter), off by default."""

import base64
import json

import httpx
import openai
import pytest

from jackson_api.models_ai import jobs
from jackson_api.models_ai.base import ModelRequest, ModelRequestInvalid, ModelResponse
from jackson_api.models_ai.mock_provider import MockProvider
from jackson_api.models_ai.openrouter_provider import OpenRouterProvider
from jackson_api.models_ai.router import JobLane, ModelRouter


class FakeClaude:
    name = "anthropic"
    default_model = None

    def available(self):
        return True

    def complete(self, req, model):
        return ModelResponse(text="ok", provider="anthropic", model=model, mode="live")


class FakeOR:
    name = "openrouter"
    default_model = None

    def __init__(self, up=True):
        self.up, self.calls = up, []

    def available(self):
        return self.up

    def complete(self, req, model, fallbacks=None):
        self.calls.append((model, list(fallbacks or [])))
        return ModelResponse(text="ok", provider="openrouter", model=model, mode="live")


@pytest.fixture()
def router_on(monkeypatch):
    monkeypatch.setenv("JACKSON_MODEL_ROUTER", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-not-a-key")
    monkeypatch.delenv("JACKSON_MODEL_PROVIDER", raising=False)
    for j in jobs.JOBS:
        monkeypatch.delenv(f"JACKSON_ROUTE_{j.upper()}", raising=False)


def _router(orp):
    return ModelRouter(providers={"anthropic": FakeClaude(), "openrouter": orp,
                                  "mock": MockProvider()})


def test_flag_off_changes_nothing(monkeypatch):
    monkeypatch.delenv("JACKSON_MODEL_ROUTER", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-not-a-key")
    monkeypatch.delenv("JACKSON_MODEL_PROVIDER", raising=False)
    r = _router(FakeOR())
    for prof in ("planning", "standard", "fast"):
        assert r.select(prof).provider.name == "anthropic"
    # a key alone is not enough; the flag alone is not enough either
    monkeypatch.setenv("JACKSON_MODEL_ROUTER", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert not jobs.enabled()


def test_flag_on_maps_each_profile_to_its_job(router_on):
    orp = FakeOR()
    r = _router(orp)
    want = {"planning": "anthropic/claude-opus-5-5", "standard": "anthropic/claude-sonnet-5-5",
            "fast": "anthropic/claude-haiku-5-5", "bulk": "google/gemini-2.5-flash-lite"}
    for prof, model in want.items():
        route = r.select(prof)
        assert isinstance(route.provider, JobLane) and route.model == model, prof
        assert "openrouter" in route.reason
    assert r.select("planning").effort == "high"
    # the lane hands OpenRouter the job's next models
    r.select("planning").provider.complete(ModelRequest(system="s", user="u"),
                                           "anthropic/claude-opus-5-5")
    assert orp.calls[-1] == ("anthropic/claude-opus-5-5",
                             ["anthropic/claude-sonnet-5-5", "google/gemini-2.5-flash"])


def test_claude_direct_backs_up_text_jobs_but_not_search_or_images(router_on):
    r = _router(FakeOR())
    fb = r.select("planning").fallback
    assert fb is not None and fb.provider.name == "anthropic"
    assert r.select("search").fallback is None
    assert r.select("search").model == "perplexity/sonar"
    assert r.select("image").fallback is None


def test_router_falls_back_to_today_when_openrouter_is_missing_or_forced(router_on,
                                                                         monkeypatch):
    assert _router(FakeOR(up=False)).select("planning").provider.name == "anthropic"
    monkeypatch.setenv("JACKSON_MODEL_PROVIDER", "anthropic")
    assert _router(FakeOR()).select("planning").provider.name == "anthropic"


def test_route_override_from_env(router_on, monkeypatch):
    monkeypatch.setenv("JACKSON_ROUTE_BULK", "google/gemini-2.5-flash, anthropic/claude-haiku-5-5")
    route = _router(FakeOR()).select("bulk")
    assert route.model == "google/gemini-2.5-flash"
    assert route.provider.fallbacks == ["anthropic/claude-haiku-5-5"]


def test_table_lists_every_job_with_its_price():
    t = {row["job"]: row for row in jobs.table()}
    assert {"reasoning", "coding", "writing", "fast", "bulk", "search", "image", "voice",
            "video"} <= set(t)
    assert t["image"]["usd_per_image"] == 0.039
    assert t["search"]["if_openrouter_down"] == "stops"
    assert jobs.price_for("anthropic/claude-sonnet-5-5-20261101") == (2.00, 10.00)
    assert jobs.price_for("someone/unknown") is None


# --- the provider, against a fake OpenRouter on the wire --------------------------------

def _client(handler):
    return openai.OpenAI(base_url="https://openrouter.test/api/v1", api_key="x",
                         max_retries=0, http_client=httpx.Client(
                             transport=httpx.MockTransport(handler)))


def _ok(model, usage):
    return httpx.Response(200, json={
        "id": "gen-1", "object": "chat.completion", "created": 1, "model": model,
        "choices": [{"index": 0, "finish_reason": "stop",
                     "message": {"role": "assistant", "content": "done"}}],
        "usage": usage})


def test_provider_sends_fallbacks_and_uses_openrouters_own_cost():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return _ok("anthropic/claude-sonnet-5-5",
                   {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100,
                    "cost": 0.0123})

    p = OpenRouterProvider(client=_client(handler))
    r = p.complete(ModelRequest(system="s", user="u", effort="high"),
                   "anthropic/claude-opus-5-5", fallbacks=["anthropic/claude-sonnet-5-5"])
    assert seen["models"] == ["anthropic/claude-opus-5-5", "anthropic/claude-sonnet-5-5"]
    assert seen["usage"] == {"include": True} and seen["reasoning"] == {"effort": "high"}
    assert r.cost_usd_micros == 12_300 and r.model == "anthropic/claude-sonnet-5-5"
    assert any("reported by OpenRouter" in n for n in r.notes)
    assert any("failed; OpenRouter answered with" in n for n in r.notes)


def test_provider_prices_from_the_table_when_no_cost_is_sent():
    p = OpenRouterProvider(client=_client(lambda req: _ok(
        "google/gemini-2.5-flash-lite",
        {"prompt_tokens": 1_000_000, "completion_tokens": 1_000_000, "total_tokens": 2})))
    r = p.complete(ModelRequest(system="s", user="u"), "google/gemini-2.5-flash-lite")
    assert r.cost_usd_micros == 500_000  # $0.10 + $0.40
    assert any("list prices" in n for n in r.notes)


def test_out_of_credits_reaches_the_worker_so_it_can_fall_back():
    p = OpenRouterProvider(client=_client(lambda req: httpx.Response(
        402, json={"error": {"message": "Insufficient credits", "code": 402}})))
    with pytest.raises(openai.APIStatusError):
        p.complete(ModelRequest(system="s", user="u"), "anthropic/claude-opus-5-5")
    bad = OpenRouterProvider(client=_client(lambda req: httpx.Response(
        400, json={"error": {"message": "bad model", "code": 400}})))
    with pytest.raises(ModelRequestInvalid):
        bad.complete(ModelRequest(system="s", user="u"), "nope")


def test_image_comes_back_with_its_cost():
    png = b"\x89PNG fake"

    def handler(request):
        assert request.url.path.endswith("/images")
        assert json.loads(request.content)["model"] == "google/gemini-2.5-flash-image"
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png).decode(),
                                                   "media_type": "image/png"}]})

    p = OpenRouterProvider(http=httpx.Client(transport=httpx.MockTransport(handler)))
    img = p.image("a neon city", "google/gemini-2.5-flash-image")
    assert img.data == png and img.cost_usd_micros == 39_000

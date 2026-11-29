"""ADR-061: Jackson's daily ideas. Every idea cites real evidence or it is dropped; unit
economics are computed from stated inputs; the morning brief and the Opportunities home
show only real rows, and say MOCK with the key name where a source is missing."""

import json
import uuid
from datetime import UTC, datetime

import anthropic
import httpx
import httpx2
import pytest
from conftest import auth, run_state
from sqlalchemy import select

from jackson_api import ideas as I
from jackson_api.connectors import clips
from jackson_api.models import Opportunity, Task
from jackson_api.models_ai import ModelRouter
from jackson_api.models_ai.anthropic_provider import AnthropicProvider
from jackson_api.worker import Worker

VID = "https://www.youtube.com/watch?v=gta6clip01"


def yt(req: httpx.Request) -> httpx.Response:
    if req.url.path.endswith("/search"):
        return httpx.Response(200, json={"items": [{"id": {"videoId": "gta6clip01"}}]})
    return httpx.Response(200, json={"items": [{
        "id": "gta6clip01", "snippet": {"title": "GTA 6 trailer reaction", "channelTitle":
                                        "Big Streamer", "publishedAt": "2026-11-27T10:00:00Z"},
        "statistics": {"viewCount": "2400000", "likeCount": "1", "commentCount": "1"},
        "contentDetails": {"duration": "PT9M"}, "status": {"license": "youtube"}}]})


def router(reply: dict, seen: dict):
    def handler(request):
        seen["prompt"] = json.loads(request.content)["messages"][0]["content"]
        return httpx2.Response(200, json={
            "id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": json.dumps(reply)}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 100}})
    c = anthropic.Anthropic(api_key="test-key-not-real-0000", max_retries=0,
                            http_client=anthropic.DefaultHttpxClient(
                                transport=httpx2.MockTransport(handler)))
    return ModelRouter(providers={"anthropic": AnthropicProvider(c)})


REPLY = {"ideas": [
    {"line": "clips", "title": "GTA 6 reaction clip channel", "thesis": "Trailer reactions are "
     "pulling millions of views in two days.", "evidence": [
        {"url": VID, "fact": "2.4M views in a day"}],
     "economics": {"price_usd": 4, "unit_cost_usd": 1, "units_per_month": 30, "inputs": [
         {"name": "payout per 1k views", "value": 4, "source": "assumption"},
         {"name": "views per clip", "value": 1000, "source": VID}]},
     "probability": 0.67, "probability_reason": "proven demand", "next_step": "simulate"},
    {"line": "ecommerce", "title": "Invented gadget", "thesis": "x", "evidence": [
        {"url": "https://made-up.example/x", "fact": "invented"}],
     "economics": {"price_usd": None, "unit_cost_usd": None, "units_per_month": None,
                   "inputs": []}, "probability": 0.9, "probability_reason": "", "next_step": ""},
]}


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


@pytest.fixture()
def sources(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real-0000")
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.setattr(clips, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(yt)))


def test_only_cited_ideas_survive_and_economics_are_computed_here():
    ideas, dropped = I.validate(REPLY["ideas"], {VID}, {"clips", "ecommerce"})
    assert dropped == 1 and len(ideas) == 1  # the made-up source is not evidence
    e = ideas[0]["economics"]
    assert e["monthly_profit_usd"] == 90.0 and e["assumptions"] == 1
    assert {i["source"] for i in e["inputs"]} == {"assumption", VID}
    re_, _ = I.validate([{**REPLY["ideas"][0], "line": "realestate"}], {VID}, {"realestate"})
    assert re_[0]["next_step"].startswith("Research only")


def test_scan_saves_sourced_ideas_and_home_shows_them(client, world, alice, maker, owner_db,
                                                      drain, sources):
    seen = {}
    r = client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                    json={"idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 202, r.text
    Worker(maker, router=router(REPLY, seen), retry_base_seconds=0).run_once()
    run, tasks = run_state(owner_db, r.json()["run_id"])
    assert run.status == "succeeded", tasks[0].error
    out = tasks[0].output
    assert out["dropped"] == 1 and len(out["ideas"]) == 1
    assert "APIFY_TOKEN" in out["mock"] and "web search is MOCK: set APIFY_TOKEN" in out["notes"]
    assert "2,400,000 views" in seen["prompt"]  # the real evidence went to the model
    o = owner_db.scalar(select(Opportunity).where(Opportunity.tenant_id == world.tenant_a,
                                                  Opportunity.category == "clips"))
    assert o.score == 67.0 and o.sources[0]["url"] == VID
    h = client.get(f"/tenants/{world.tenant_a}/jackson/home", headers=alice).json()
    assert h["feed"][0]["text"].startswith("New opportunity detected: GTA 6 reaction clip "
                                           "channel (Content & Clip Farming), est. 67% "
                                           "probability (model estimate), "
                                           "est. $90/month profit potential")
    assert h["directive"] == "Your focus today is GTA 6 reaction clip channel. Next: simulate"
    tiles = {t["key"]: t for t in h["tiles"]}
    assert tiles["ideas"]["value"] == 1 and tiles["revenue"]["value"] is None
    assert any("MOCK" in f["text"] and "APIFY_TOKEN" in f["text"] for f in h["feed"])
    other = client.get(f"/tenants/{world.tenant_b}/jackson/home", headers=alice)
    assert other.status_code in (403, 404)  # another tenant's home is not Alice's


def test_no_sources_means_no_ideas(client, world, alice, maker, owner_db, drain, monkeypatch):
    for v in ("YOUTUBE_API_KEY", "APIFY_TOKEN"):
        monkeypatch.delenv(v, raising=False)
    r = client.post(f"/tenants/{world.tenant_a}/ideas/scan", headers=alice,
                    json={"idempotency_key": uuid.uuid4().hex})
    Worker(maker, retry_base_seconds=0).run_once()
    out = run_state(owner_db, r.json()["run_id"])[1][0].output
    assert out["ideas"] == [] and "No real sources" in out["summary"]


def test_daily_schedule_emails_and_queues_tomorrow_then_stops(client, world, alice, maker,
                                                              owner_db, drain, sources):
    r = client.post(f"/tenants/{world.tenant_a}/ideas/daily", headers=alice,
                    json={"enabled": True, "hour_utc": 12})
    assert r.status_code == 200 and r.json()["on"] and "@" in r.json()["email"]
    again = client.post(f"/tenants/{world.tenant_a}/ideas/daily", headers=alice,
                        json={"enabled": True})
    assert again.json()["run_id"] == r.json()["run_id"]  # one schedule, not two
    Worker(maker, router=router(REPLY, {}), retry_base_seconds=0).run_once()
    run_id = uuid.UUID(r.json()["run_id"])
    tasks = owner_db.scalars(select(Task).where(Task.run_id == run_id)
                             .order_by(Task.sequence)).all()
    first, nxt = tasks[0], tasks[1]
    assert first.status == "succeeded" and nxt.status == "queued"
    assert nxt.next_attempt_at > datetime.now(UTC)  # tomorrow morning, not now
    em = first.output["email"]
    assert em["sent"] is False and em["mock"] is True and "RESEND_API_KEY" in em["reason"]
    assert "GTA 6 reaction clip channel" in em["preview"]
    assert "WHAT EACH DEPARTMENT DID" in em["preview"]
    assert Worker(maker, retry_base_seconds=0).run_once() is False  # nothing due yet
    off = client.post(f"/tenants/{world.tenant_a}/ideas/daily", headers=alice,
                      json={"enabled": False})
    assert off.json() == {"on": False}
    owner_db.expire_all()
    assert run_state(owner_db, str(run_id))[0].status == "canceled"


def test_next_morning():
    now = datetime(2026, 11, 28, 15, 0, tzinfo=UTC)
    assert I.next_morning(12, now) == datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    assert I.next_morning(18, now) == datetime(2026, 11, 28, 18, 0, tzinfo=UTC)

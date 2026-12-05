"""ADR-065: member growth. Jackson reads a community's rules first, skips any that limit
promotion, posts one disclosed, useful post from Steady's own account inside the Launch,
paces himself, and tracks the result as Reddit reports it. Reddit and the model are faked
(the model is labelled live in the test only)."""

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl

import httpx
import pytest
from conftest import auth, preview_ok
from sqlalchemy import select, update
from test_ventures import idea

from jackson_api import growth as G
from jackson_api import ventures as V
from jackson_api.connectors import reddit as R
from jackson_api.models import Approval, Business, ContentItem, LaunchStep, Task
from jackson_api.models_ai.mock_provider import MockProvider
from jackson_api.worker import Worker
from jackson_api.worker_errors import NonRetryableError

RULES = {
    "learnprogramming": [{"short_name": "Be kind", "description": "No insults."}],
    "Daytrading": [{"short_name": "No self-promotion",
                    "description": "Posts promoting your own course are removed."}],
}


class FakeReddit:
    def __init__(self):
        self.posts, self.calls = [], []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        p = req.url.path
        if req.url.host == "www.reddit.com" and p == "/api/v1/access_token":
            return httpx.Response(200, json={"access_token": "tok", "token_type": "bearer"})
        assert req.headers["authorization"] == "bearer tok"
        assert req.headers["user-agent"].startswith("jackson-os/1.0")
        if p.endswith("/about/rules"):
            return httpx.Response(200, json={"rules": RULES[p.split("/")[2]]})
        if p.endswith("/about"):
            return httpx.Response(200, json={"data": {"subreddit_type": "public",
                                                      "submission_type": "any"}})
        if p == "/api/submit":
            f = dict(parse_qsl(req.content.decode()))
            self.posts.append(f)
            return httpx.Response(200, json={"json": {"errors": [], "data": {
                "name": "t3_abc", "url": "https://www.reddit.com/r/x/comments/abc/"}}})
        if p == "/api/info":
            return httpx.Response(200, json={"data": {"children": [{"data": {
                "score": 41, "num_comments": 12, "upvote_ratio": 0.93,
                "removed_by_category": None, "permalink": "/r/x/comments/abc/"}}]}})
        return httpx.Response(404)


@pytest.fixture()
def reddit(monkeypatch):
    fake = FakeReddit()
    for v in R.VARS:
        monkeypatch.setenv(v, "u_" + v.lower())
    monkeypatch.setattr(R, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    return fake


@pytest.fixture()
def writer(monkeypatch):
    real = MockProvider.complete

    def complete(self, req, model):
        r = real(self, req, model)
        if "title" in (req.json_schema or {}).get("properties", {}):
            assert "Rules of r/" in req.system and "Be kind" in req.system
            return replace(r, mode="live", text=json.dumps({
                "title": "How I practise reading charts without risking money",
                "body": "Here's the routine I use: replay one old session a day, write down "
                        "every decision, then compare it with what happened."}))
        return r
    monkeypatch.setattr(MockProvider, "complete", complete)


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


PLAN = {"budget_usd": 0, "days": 14, "steps": [
    {"kind": "community_post", "title": "Share the replay routine", "params": {
        "platform": "reddit", "community": "r/learnprogramming",
        "brief": "Explain a daily replay-practice routine; no links."}},
    {"kind": "community_post", "title": "Same in Daytrading", "params": {
        "platform": "reddit", "community": "Daytrading", "brief": "Same routine."}},
    {"kind": "community_post", "title": "Again in the first sub", "params": {
        "platform": "reddit", "community": "learnprogramming", "brief": "Again."}},
]}


def test_promotion_rules_are_read_conservatively():
    assert G.promo_rules([{"name": "No self-promotion", "text": ""}]) == ["No self-promotion"]
    assert G.promo_rules([{"name": "Rule 3", "text": "No affiliate links or ads."}])
    assert G.promo_rules([{"name": "Be kind", "text": "No insults."}]) == []
    assert R.sub_name("/r/Daytrading") == "Daytrading"
    with pytest.raises(NonRetryableError):
        R.sub_name("not a sub!")
    sc = V.scope_for(V.clean_steps(PLAN["steps"]), 0, 14)
    assert sc["channels"]["social_accounts"] == ["reddit"]


def test_one_approval_then_rules_first_disclosed_paced_and_tracked(
        client, world, alice, maker, owner_db, drain, reddit, writer):
    owner_db.execute(update(Business).where(Business.id == world.biz_a)
                     .values(name="Replay Trainer"))
    owner_db.commit()
    oid = idea(owner_db, world, plan=PLAN)
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    a = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                    json=la["suggested_scope"])
    assert a.status_code == 200, a.text
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(5):
        w.run_once()
    owner_db.expire_all()
    s = {x.seq: x for x in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.launch_id == uuid.UUID(la["id"])))}
    assert s[1].status == "done", s[1].result
    assert s[1].result["community"] == "learnprogramming" and s[1].result["rules_read"] == 1
    # the sub's rules forbid promotion: Jackson doesn't post there
    assert s[2].status == "skipped" and "No self-promotion" in s[2].result["skipped"]
    # pacing: never twice in the same community within a week
    assert s[3].status == "skipped" and "already posted" in s[3].result["skipped"]
    # ADR-165: the post waits in Preview; nothing reaches Reddit without Steady's yes
    assert reddit.posts == [] and s[1].result["published"] is False
    c = owner_db.get(ContentItem, uuid.UUID(s[1].result["content_id"]))
    assert (c.channel, c.kind, c.status, c.launch_id) == (
        "reddit", "community_post", "in_review", uuid.UUID(la["id"]))
    r = client.post(f"/tenants/{world.tenant_a}/content/{c.id}/post", headers=alice, json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "preview_first"
    assert reddit.posts == []
    preview_ok(client, world.tenant_a, c.id, alice)
    r = client.post(f"/tenants/{world.tenant_a}/content/{c.id}/post", headers=alice, json={})
    assert r.status_code == 202 and r.json()["mock"] is False, r.text
    w.run_once()
    owner_db.expire_all()
    assert owner_db.get(ContentItem, c.id).status == "published"
    assert len(reddit.posts) == 1 and reddit.posts[0]["title"] == c.title
    body = reddit.posts[0]["text"]
    assert body.endswith("Disclosure: I run Replay Trainer.") and reddit.posts[0]["sr"] == \
        "learnprogramming"
    # rules were read before the post went out
    paths = [c.url.path for c in reddit.calls]
    assert paths.index("/r/learnprogramming/about/rules") < paths.index("/api/submit")
    assert owner_db.scalar(select(Approval.id).where(
        Approval.tenant_id == world.tenant_a, Approval.status == "pending")) is None
    # tracking runs later, exactly as Reddit reports
    tracks = owner_db.scalars(select(Task).where(Task.tenant_id == world.tenant_a,
                                                 Task.kind == "growth_track")).all()
    assert len(tracks) == 2 and all(t.next_attempt_at > datetime.now(UTC) + timedelta(hours=20)
                                    for t in tracks)
    owner_db.execute(update(Task).where(Task.id == tracks[0].id).values(next_attempt_at=None))
    owner_db.commit()
    w.run_once()
    owner_db.expire_all()
    got = owner_db.get(LaunchStep, s[1].id).result["tracked"]
    assert got[0]["score"] == 41 and got[0]["comments"] == 12 and got[0]["removed"] is False


def test_without_reddit_in_the_launch_the_post_still_only_drafts(
        client, world, alice, maker, owner_db, drain, reddit, writer):
    oid = idea(owner_db, world, plan={**PLAN, "steps": PLAN["steps"][:1]})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    sc = la["suggested_scope"]
    sc["channels"]["social_accounts"] = []
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                json=sc)
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    st = owner_db.scalar(select(LaunchStep).where(LaunchStep.launch_id == uuid.UUID(la["id"])))
    # ADR-165: drafted for Preview; posting needs his yes and Post either way
    assert st.status == "done" and st.result["published"] is False and reddit.posts == []


def test_a_mock_model_never_posts(client, world, alice, maker, owner_db, drain, reddit):
    oid = idea(owner_db, world, plan={**PLAN, "steps": PLAN["steps"][:1]})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                json=la["suggested_scope"])
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    st = owner_db.scalar(select(LaunchStep).where(LaunchStep.launch_id == uuid.UUID(la["id"])))
    assert st.status == "failed" and "MOCK" in st.result["error"] and reddit.posts == []


def test_reddit_missing_is_one_exact_ask(client, world, alice, maker, owner_db, drain,
                                        monkeypatch):
    for v in R.VARS:
        monkeypatch.delenv(v, raising=False)
    oid = idea(owner_db, world, plan={**PLAN, "steps": PLAN["steps"][:1]})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                json=la["suggested_scope"])
    Worker(maker, retry_base_seconds=0).run_once()
    owner_db.expire_all()
    st = owner_db.scalar(select(LaunchStep).where(LaunchStep.launch_id == uuid.UUID(la["id"])))
    assert st.status == "waiting_human" and "REDDIT_CLIENT_ID" in st.ask

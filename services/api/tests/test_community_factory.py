"""ADR-064: the community factory. Inside an approved venture Jackson builds out the server
Steady created once (only the missing channels and roles, a pinned welcome) and runs his own
scheduled bots there. Discord's and Telegram's networks are faked."""

import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from conftest import auth, preview_ok
from sqlalchemy import select, update
from test_ventures import idea

from jackson_api import community_factory as F
from jackson_api import ventures as V
from jackson_api.connectors import community as K
from jackson_api.models import Approval, ContentItem, Launch, LaunchStep, Task
from jackson_api.worker import Worker

BOT, GUILD = "MTE" + "d" * 50, "900"
TG = "123456:" + "T" * 30


class FakeServer:
    """A Discord server that really keeps its channels, roles, messages and pins."""

    def __init__(self):
        self.channels = [{"id": "1", "name": "general", "type": 0},
                         {"id": "2", "name": "Voice", "type": 2}]
        self.roles = [{"id": "r0", "name": "@everyone"}, {"id": "r1", "name": "Student"}]
        self.messages, self.pins, self.tg = [], [], []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        p, m = req.url.path, req.method
        if req.url.host == "api.telegram.org":
            meth = p.rsplit("/", 1)[-1]
            self.tg.append((meth, json.loads(req.content or b"{}")))
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}
                                             if meth == "sendMessage" else True})
        assert req.headers["authorization"] == f"Bot {BOT}"
        g = f"/api/v10/guilds/{GUILD}"
        if p == f"{g}/channels" and m == "GET":
            return httpx.Response(200, json=self.channels)
        if p == f"{g}/channels" and m == "POST":
            c = {"id": f"c{len(self.channels)}", "type": 0, **json.loads(req.content)}
            self.channels.append(c)
            return httpx.Response(201, json=c)
        if p == f"{g}/roles" and m == "GET":
            return httpx.Response(200, json=self.roles)
        if p == f"{g}/roles" and m == "POST":
            r = {"id": f"r{len(self.roles)}", **json.loads(req.content)}
            self.roles.append(r)
            return httpx.Response(200, json=r)
        if "/pins/" in p and m == "PUT":
            self.pins.append(p.rsplit("/", 1)[-1])
            return httpx.Response(204)
        if p.endswith("/messages") and m == "POST":
            cid = p.split("/")[-2]
            mid = f"m{len(self.messages)}"
            self.messages.append({"id": mid, "channel": cid,
                                  "content": json.loads(req.content)["content"]})
            return httpx.Response(200, json={"id": mid})
        return httpx.Response(404, json={"message": "unknown"})


@pytest.fixture()
def server(monkeypatch):
    fake = FakeServer()
    for k, v in {"DISCORD_BOT_TOKEN": BOT, "DISCORD_GUILD_ID": GUILD,
                 "TELEGRAM_BOT_TOKEN": TG, "TELEGRAM_CHAT_ID": "-100"}.items():
        monkeypatch.setenv(k, v)
    mk = lambda: httpx.Client(transport=httpx.MockTransport(fake))  # noqa: E731
    monkeypatch.setattr(K, "_new_client", mk)
    return fake


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


PLAN = {"budget_usd": 0, "days": 30, "steps": [
    {"kind": "community_setup", "title": "Build out the server", "params": {
        "platform": "discord", "channels": ["welcome", "general", "Daily Lessons"],
        "roles": ["Student", "Member"], "welcome": "Welcome to Replay Traders. Start in "
        "#daily-lessons and read the pinned rules."}},
    {"kind": "community_bot", "title": "Course promo every weekday", "params": {
        "platform": "discord", "bot": "promo", "channel": "general", "hour_utc": "14",
        "text": "The Replay Trainer course is open. Details in #welcome."}},
]}


def _steps(owner_db, lid):
    owner_db.expire_all()
    return {s.seq: s for s in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.launch_id == uuid.UUID(lid)))}


def test_bots_skip_weekends_and_run_at_their_hour():
    sat = datetime(2026, 11, 28, 15, tzinfo=UTC)
    assert F.next_run(13, True, sat) == datetime(2026, 11, 30, 13, tzinfo=UTC)
    assert F.next_run(13, False, sat) == datetime(2026, 11, 29, 13, tzinfo=UTC)
    assert F.next_run(16, False, sat) == datetime(2026, 11, 28, 16, tzinfo=UTC)


def test_the_scope_asks_for_community_admin_and_the_platform():
    sc = V.scope_for(V.clean_steps(PLAN["steps"]), 0, 30)
    assert sc["channels"]["community_admin"] is True
    assert sc["channels"]["social_accounts"] == ["discord"]


def test_one_approval_builds_the_server_then_the_bot_runs_on_its_schedule(
        client, world, alice, maker, owner_db, drain, server):
    oid = idea(owner_db, world, plan=PLAN)
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    assert la["suggested_scope"]["channels"]["community_admin"] is True
    a = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                    json=la["suggested_scope"])
    assert a.status_code == 200, a.text
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    s = _steps(owner_db, la["id"])
    assert s[1].status == "done", s[1].result
    # only what was missing was created; nothing duplicated
    assert s[1].result["channels_created"] == ["welcome", "daily-lessons"]
    assert s[1].result["roles_created"] == ["Member"]
    names = [c["name"] for c in server.channels]
    assert names.count("general") == 1 and names.count("welcome") == 1
    # ADR-165: the welcome is a draft in Preview; nothing is posted or pinned yet
    assert server.messages == [] and server.pins == []
    wc = owner_db.get(ContentItem, uuid.UUID(s[1].result["welcome_content_id"]))
    assert (wc.channel, wc.kind, wc.status) == ("discord", "welcome", "in_review")
    assert s[2].status == "done" and s[2].result["bot"] == "promo"
    # no per-post approval inside the launch
    assert owner_db.scalar(select(Approval.id).where(
        Approval.tenant_id == world.tenant_a, Approval.status == "pending")) is None
    # the bot is scheduled, not posted yet
    bot = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                             Task.kind == "community_bot"))
    assert bot.status == "queued" and bot.next_attempt_at > datetime.now(UTC)
    owner_db.execute(update(Task).where(Task.id == bot.id).values(next_attempt_at=None))
    owner_db.commit()
    w.run_once()
    owner_db.expire_all()
    bot = owner_db.get(Task, bot.id)
    # its words aren't approved in Preview yet: one draft, nothing posted
    assert bot.status == "succeeded" and bot.output["posted"] is False, bot.output
    assert server.messages == []
    promo_c = owner_db.get(ContentItem, uuid.UUID(bot.output["content_id"]))
    assert promo_c.kind == "bot_promo" and "Promotion from this community's owner" in \
        promo_c.body
    # Steady approves the welcome in Preview and presses Post: it goes out and is pinned
    preview_ok(client, world.tenant_a, wc.id, alice)
    r = client.post(f"/tenants/{world.tenant_a}/content/{wc.id}/post", headers=alice, json={})
    assert r.status_code == 202, r.text
    w.run_once()
    welcome = server.messages[0]
    assert welcome["channel"] == next(c["id"] for c in server.channels
                                      if c["name"] == "welcome")
    assert server.pins == [welcome["id"]]
    # he approves the promo's exact words: the bot's next run posts them
    preview_ok(client, world.tenant_a, promo_c.id, alice)
    nxt = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                             Task.kind == "community_bot",
                                             Task.status == "queued"))
    owner_db.execute(update(Task).where(Task.id == nxt.id).values(next_attempt_at=None))
    owner_db.commit()
    w.run_once()
    owner_db.expire_all()
    assert owner_db.get(Task, nxt.id).output["posted"] is True
    promo = server.messages[-1]
    assert promo["channel"] == "1" and "Promotion from this community's owner" in \
        promo["content"]
    nxt = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                             Task.kind == "community_bot",
                                             Task.status == "queued"))
    assert nxt is not None  # it keeps going while the launch is active
    # Steady pauses the launch: the worker holds the bot's work, nothing is posted
    lid = uuid.UUID(la["id"])
    owner_db.execute(update(Launch).where(Launch.id == lid).values(status="paused"))
    owner_db.execute(update(Task).where(Task.id == nxt.id).values(next_attempt_at=None))
    owner_db.commit()
    n = len(server.messages)
    w.run_once()
    owner_db.expire_all()
    assert owner_db.get(Task, nxt.id).status == "queued" and len(server.messages) == n
    # the launch's window ends: the bot stops by itself instead of posting again
    owner_db.execute(update(Launch).where(Launch.id == lid).values(
        status="active", starts_at=datetime(2019, 1, 1, tzinfo=UTC),
        ends_at=datetime(2020, 1, 1, tzinfo=UTC)))
    owner_db.commit()
    w.run_once()
    owner_db.expire_all()
    assert "stopped" in owner_db.get(Task, nxt.id).output and len(server.messages) == n
    assert owner_db.scalar(select(Task.id).where(
        Task.tenant_id == world.tenant_a, Task.kind == "community_bot",
        Task.status == "queued")) is None


def test_without_community_admin_the_setup_waits_for_steady(client, world, alice, maker,
                                                           owner_db, drain, server):
    oid = idea(owner_db, world, plan={**PLAN, "steps": PLAN["steps"][:1]})
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    sc = la["suggested_scope"]
    sc["channels"]["community_admin"] = False
    client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                json=sc)
    Worker(maker, retry_base_seconds=0).run_once()
    t = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                           Task.kind == "venture_step"))
    assert t.status == "waiting_approval"
    assert [c["name"] for c in server.channels] == ["general", "Voice"]  # nothing changed



def test_telegram_announcement_and_welcome_wait_in_preview(client, world, alice, maker,
                                                          owner_db, drain, server):
    """ADR-165: inside a Launch, nothing reaches Telegram until Steady approves the exact
    words in Preview and presses Post. Changing the words clears that yes."""
    plan = {"budget_usd": 0, "days": 30, "steps": [
        {"kind": "community_setup", "title": "Pin the welcome", "params": {
            "platform": "telegram", "welcome": "Welcome. Start with the pinned lesson."}},
        {"kind": "announce", "title": "Open the doors", "params": {
            "platform": "telegram", "text": "Lesson one is up in the chat."}}]}
    oid = idea(owner_db, world, plan=plan)
    la = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice,
                     json={}).json()
    a = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                    json=la["suggested_scope"])
    assert a.status_code == 200, a.text
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    s = _steps(owner_db, la["id"])
    assert s[1].status == "done" and s[2].status == "done", (s[1].result, s[2].result)
    assert server.tg == []  # nothing sent
    wid = uuid.UUID(s[1].result["welcome_content_id"])
    aid = uuid.UUID(s[2].result["content_id"])
    ann = owner_db.get(ContentItem, aid)
    assert (ann.channel, ann.kind, ann.body) == ("telegram", "announce",
                                                 "Lesson one is up in the chat.")
    post = lambda cid: client.post(  # noqa: E731
        f"/tenants/{world.tenant_a}/content/{cid}/post", headers=alice, json={})
    assert post(aid).json()["detail"]["code"] == "preview_first"
    # he approves, then edits the words: the yes is gone until he looks again
    preview_ok(client, world.tenant_a, aid, alice)
    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{aid}/edit", headers=alice,
                    json={"text": "Lesson one is up. Say hi in the chat."})
    assert r.status_code == 200, r.text
    assert post(aid).json()["detail"]["code"] == "preview_first"
    preview_ok(client, world.tenant_a, aid, alice)
    preview_ok(client, world.tenant_a, wid, alice)
    assert post(aid).status_code == 202 and post(wid).status_code == 202
    for _ in range(2):
        w.run_once()
    sent = [b["text"] for m, b in server.tg if m == "sendMessage"]
    assert sorted(sent) == ["Lesson one is up. Say hi in the chat.",
                            "Welcome. Start with the pinned lesson."]
    assert [m for m, _ in server.tg].count("pinChatMessage") == 1  # only the welcome
    owner_db.expire_all()
    assert owner_db.get(ContentItem, aid).status == "published"

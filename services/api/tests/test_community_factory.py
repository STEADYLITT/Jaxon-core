"""ADR-064: the community factory. Inside an approved venture Jackson builds out the server
Steady created once (only the missing channels and roles, a pinned welcome) and runs his own
scheduled bots there. Discord's, Telegram's and Alpaca's networks are faked."""

import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from conftest import auth
from sqlalchemy import select, update
from test_ventures import idea

from jackson_api import community_factory as F
from jackson_api import ventures as V
from jackson_api.connectors import broker
from jackson_api.connectors import community as K
from jackson_api.models import Approval, Launch, LaunchStep, Task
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
        if req.url.host == "data.alpaca.markets":
            sym = p.split("/")[-2]
            return httpx.Response(200, json={"bars": [{"t": "d1", "c": 100.0},
                                                      {"t": "d2", "c": 102.5}]
                                             if sym == "SPY" else []})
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
        "platform": "discord", "channels": ["welcome", "general", "Daily Watchlist"],
        "roles": ["Student", "Member"], "welcome": "Welcome to Replay Traders. Start in "
        "#daily-watchlist and read the pinned rules."}},
    {"kind": "community_bot", "title": "Course promo every weekday", "params": {
        "platform": "discord", "bot": "promo", "channel": "general", "hour_utc": "14",
        "text": "The Replay Trainer course is open. Details in #welcome."}},
]}


def _steps(owner_db, lid):
    owner_db.expire_all()
    return {s.seq: s for s in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.launch_id == uuid.UUID(lid)))}


def test_watchlist_is_real_data_or_nothing_and_always_says_not_advice():
    assert F.watchlist_text([]) is None
    assert F.watchlist_text([{"symbol": "SPY", "close": None, "prev_close": 1}]) is None
    t = F.watchlist_text([{"symbol": "SPY", "close": 102.5, "prev_close": 100.0}])
    assert "SPY: 102.50 (+2.50% vs prior close)" in t and F.NFA in t
    assert not any(w in t.lower() for w in ("buy ", "sell ", "target"))


def test_bots_skip_weekends_and_run_at_their_hour():
    sat = datetime(2026, 11, 28, 15, tzinfo=UTC)
    assert F.next_run(13, True, sat) == datetime(2026, 11, 30, 13, tzinfo=UTC)
    assert F.next_run(13, False, sat) == datetime(2026, 11, 29, 13, tzinfo=UTC)
    assert F.next_run(16, False, sat) == datetime(2026, 11, 28, 16, tzinfo=UTC)


def test_the_scope_asks_for_community_admin_and_the_platform():
    sc = V.scope_for(V.clean_steps(PLAN["steps"]), 0, 30)
    assert sc["channels"]["community_admin"] is True
    assert sc["channels"]["social_accounts"] == ["discord"]
    # a bot that reads market data needs those keys too, named exactly
    import os
    os.environ.pop("ALPACA_PAPER_KEY_ID", None)
    assert "ALPACA_PAPER_KEY_ID" in V.hands_missing("community_bot", {"bot": "watchlist"})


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
    assert s[1].result["channels_created"] == ["welcome", "daily-watchlist"]
    assert s[1].result["roles_created"] == ["Member"]
    names = [c["name"] for c in server.channels]
    assert names.count("general") == 1 and names.count("welcome") == 1
    welcome = server.messages[0]
    assert welcome["channel"] == next(c["id"] for c in server.channels
                                      if c["name"] == "welcome")
    assert server.pins == [welcome["id"]]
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
    assert bot.status == "succeeded" and bot.output["posted"] is True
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


def test_watchlist_posts_real_closes_and_skips_symbols_without_data(world, server,
                                                                    monkeypatch):
    monkeypatch.setenv("ALPACA_PAPER_KEY_ID", "PK" + "x" * 18)
    monkeypatch.setenv("ALPACA_PAPER_SECRET_KEY", "s" * 40)
    monkeypatch.setattr(broker, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(server)),
                        raising=False)

    class Ctx:
        tenant_id = world.tenant_a

        def authorize(self, action):
            self.action = action

    c = Ctx()
    out = F.tick(c, {"bot": "watchlist", "platform": "telegram", "symbols": "SPY|QQQ"})
    assert out["posted"] is True and c.action.target == "telegram"
    text = server.tg[-1][1]["text"]
    assert "SPY: 102.50" in text and "QQQ" not in text and F.NFA in text

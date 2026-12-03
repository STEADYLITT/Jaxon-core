"""ADR-138: the chat gateway. Steady (only) commands Jackson from Telegram or Discord:
a command becomes a real run, 'status' reads real rows, 'stop' is Global Stop. Approvals
stay in the Console."""

import json
import time

import httpx
import pytest
from conftest import auth
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import select

from jackson_api import connections as C
from jackson_api.connectors import community as K
from jackson_api.models import AuditEvent, Event, Tenant, WorkflowRun

SECRET = "gw-secret-1234567890"


@pytest.fixture()
def tg(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("OWNER_TELEGRAM_ID", "777")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://jackson.example")
    sent = []

    def fake(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        sent.append((request.url.path.rsplit("/", 1)[-1], body))
        if request.url.path.endswith("/getMe"):
            return httpx.Response(200, json={"ok": True, "result": {"username": "jackson_bot"}})
        if request.url.path.endswith("/getWebhookInfo"):
            return httpx.Response(200, json={"ok": True, "result": {
                "url": "https://jackson.example/webhooks/telegram/x",
                "allowed_updates": ["chat_join_request", "message"]}})
        return httpx.Response(200, json={"ok": True, "result": True})

    monkeypatch.setattr(K, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    monkeypatch.setattr(C, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    return sent


def _tg(client, world, user_id, text):
    return client.post(f"/webhooks/telegram/{world.tenant_a}",
                       headers={"x-telegram-bot-api-secret-token": SECRET},
                       json={"update_id": 1, "message": {
                           "message_id": 5, "from": {"id": user_id},
                           "chat": {"id": user_id, "type": "private"}, "text": text}})


def _runs(owner_db, world):
    owner_db.expire_all()
    return owner_db.scalars(select(WorkflowRun).where(
        WorkflowRun.tenant_id == world.tenant_a)).all()


def test_owner_command_on_telegram_becomes_a_routed_run_and_gets_a_reply(
        client, world, owner_db, tg, drain):
    r = _tg(client, world, 777, "Draft 3 posts about the summer offer")
    assert r.status_code == 200 and r.json()["gateway"] == "command"
    runs = _runs(owner_db, world)
    assert [x.objective for x in runs] == ["Draft 3 posts about the summer offer"]
    reply = next(b for m, b in tg if m == "sendMessage")
    assert reply["chat_id"] == 777 and "waits for your yes" in reply["text"]
    types = set(owner_db.scalars(select(Event.type).where(Event.tenant_id == world.tenant_a)))
    assert {"gateway.message", "command.issued"} <= types
    assert owner_db.scalar(select(AuditEvent.id).where(
        AuditEvent.tenant_id == world.tenant_a, AuditEvent.action == "gateway.command"))


def test_anyone_else_is_refused_politely_and_nothing_happens(client, world, owner_db, tg,
                                                              drain):
    r = _tg(client, world, 999, "Spend $500 on ads")
    assert r.json()["gateway"] == "ignored"
    assert _runs(owner_db, world) == []
    reply = next(b for m, b in tg if m == "sendMessage")
    assert reply["text"] == "Jackson only takes commands from its owner here."


def test_status_reads_real_rows_and_stop_is_global_stop(client, world, owner_db, tg, drain):
    r = _tg(client, world, 777, "status")
    assert r.json()["gateway"] == "status"
    text = [b for m, b in tg if m == "sendMessage"][-1]["text"]
    assert "Waiting on your yes: 0" in text and "AI spend today: $0.00" in text
    r = _tg(client, world, 777, "/stop")
    assert r.json()["gateway"] == "stop"
    owner_db.expire_all()
    assert owner_db.get(Tenant, world.tenant_a).stopped_at is not None
    text = [b for m, b in tg if m == "sendMessage"][-1]["text"]
    assert text.startswith("GLOBAL STOP is on")
    # after a stop, a new command is refused in plain words
    r = _tg(client, world, 777, "Do something")
    assert r.json()["gateway"] == "refused"
    assert "global stop" in [b for m, b in tg if m == "sendMessage"][-1]["text"].lower()


def test_wrong_secret_is_refused(client, world, tg):
    r = client.post(f"/webhooks/telegram/{world.tenant_a}",
                    headers={"x-telegram-bot-api-secret-token": "nope"}, json={})
    assert r.status_code == 401


def test_telegram_connect_sets_the_webhook_with_messages(client, world, make_token, tg):
    h = auth(make_token, world.alice)
    r = client.post(f"/tenants/{world.tenant_a}/gateway/telegram/setup", headers=h)
    assert r.status_code == 201, r.text
    call = next(b for m, b in tg if m == "setWebhook")
    assert call["allowed_updates"] == ["chat_join_request", "message"]
    assert call["url"] == f"https://jackson.example/webhooks/telegram/{world.tenant_a}"
    assert client.post(f"/tenants/{world.tenant_a}/gateway/telegram/setup",
                       headers=auth(make_token, world.carol)).status_code == 403
    t = client.post(f"/tenants/{world.tenant_a}/admin/connectors/gateway_telegram/test",
                    headers=h)
    assert t.status_code == 200 and "pointed at Jackson" in t.text


# --- Discord ------------------------------------------------------------------------------------

@pytest.fixture()
def dc(monkeypatch):
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    for k, v in {"DISCORD_PUBLIC_KEY": pub, "OWNER_DISCORD_ID": "4242",
                 "DISCORD_BOT_TOKEN": "bot", "DISCORD_APPLICATION_ID": "111",
                 "DISCORD_GUILD_ID": "222", "PUBLIC_BASE_URL": "https://jackson.example"}.items():
        monkeypatch.setenv(k, v)
    return key


def _signed(client, world, key, payload):
    body = json.dumps(payload).encode()
    ts = str(int(time.time()))
    sig = key.sign(ts.encode() + body).hex()
    return client.post(f"/webhooks/discord/{world.tenant_a}", content=body,
                       headers={"x-signature-ed25519": sig, "x-signature-timestamp": ts,
                                "content-type": "application/json"})


def _slash(user, text):
    return {"type": 2, "data": {"name": "jackson", "options": [{"name": "text", "value": text}]},
            "member": {"user": {"id": user}}}


def test_discord_ping_and_signature(client, world, dc):
    assert _signed(client, world, dc, {"type": 1}).json() == {"type": 1}
    bad = Ed25519PrivateKey.generate()
    assert _signed(client, world, bad, {"type": 1}).status_code == 401


def test_discord_slash_command_from_owner_only(client, world, owner_db, dc, drain):
    r = _signed(client, world, dc, _slash("4242", "Find 3 trending gadgets"))
    out = r.json()
    assert out["type"] == 4 and out["data"]["flags"] == 64
    assert "Find 3 trending gadgets" in out["data"]["content"]
    assert [x.objective for x in _runs(owner_db, world)] == ["Find 3 trending gadgets"]
    r = _signed(client, world, dc, _slash("1", "Spend everything"))
    assert r.json()["data"]["content"] == "Jackson only takes commands from its owner here."
    assert len(_runs(owner_db, world)) == 1


def test_discord_connect_registers_jackson(client, world, make_token, dc, monkeypatch):
    calls = []

    def fake(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "PUT":
            return httpx.Response(200, json=[{"name": "jackson"}])
        return httpx.Response(200, json=[{"name": "jackson"}])

    monkeypatch.setattr(K, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    monkeypatch.setattr(C, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(fake)))
    h = auth(make_token, world.alice)
    r = client.post(f"/tenants/{world.tenant_a}/gateway/discord/setup", headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["interactions_url"] == f"https://jackson.example/webhooks/discord/{world.tenant_a}"
    assert calls[0] == ("PUT", "/api/v10/applications/111/guilds/222/commands")
    t = client.post(f"/tenants/{world.tenant_a}/admin/connectors/gateway_discord/test",
                    headers=h)
    assert t.status_code == 200 and "registered" in t.text

"""ADR-092: live tiles read real data where a connector is LIVE (YouTube statistics,
Shopify product and draft counts read only, Whop rows, Resend delivery states, Claude
usage, connection health), each with when it was read. Not configured = MOCK with the
variable; a failing API = ERROR with the reason, never a number."""

import httpx
import pytest
from conftest import auth
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api import live_tiles as L
from jackson_api.connectors import analytics


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    L._CACHE.clear()
    for v in ("YOUTUBE_API_KEY", "YOUTUBE_CHANNEL_IDS", "SHOPIFY_STORE_DOMAIN",
              "SHOPIFY_ADMIN_API_TOKEN", "SHOPIFY_CLIENT_ID", "SHOPIFY_CLIENT_SECRET",
              "RESEND_API_KEY", "WHOP_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(v, raising=False)


class FakeShop:
    calls = 0

    def _gql(self, q, v):
        FakeShop.calls += 1
        assert "mutation" not in q  # read only
        return {"data": {"all": {"count": 14}, "drafts": {"count": 5},
                         "active": {"count": 9}}}


def yt(req):
    assert req.url.path.endswith("/channels")
    return httpx.Response(200, json={"items": [
        {"id": "UC1", "statistics": {"subscriberCount": "12300", "viewCount": "1450000",
                                     "videoCount": "210"}}]})


def resend(req):
    assert req.method == "GET" and req.url.path == "/emails"
    return httpx.Response(200, json={"data": [
        {"last_event": "delivered"}, {"last_event": "delivered"}, {"last_event": "bounced"}]})


def by(tiles):
    return {t["key"]: t for t in tiles}


def test_live_tiles_read_real_numbers(client, world, alice, owner_db, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-key")
    monkeypatch.setenv("YOUTUBE_CHANNEL_IDS", "UC1")
    monkeypatch.setattr(analytics, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(yt)))
    monkeypatch.setenv("SHOPIFY_STORE_DOMAIN", "steady.myshopify.com")
    monkeypatch.setenv("SHOPIFY_ADMIN_API_TOKEN", "shpat")
    monkeypatch.setattr(L, "_shopify", lambda: FakeShop())
    monkeypatch.setenv("RESEND_API_KEY", "re_key")
    monkeypatch.setattr(L, "_http", lambda: httpx.Client(
        base_url="https://api.resend.com", transport=httpx.MockTransport(resend)))
    monkeypatch.setenv("WHOP_API_KEY", "whop")
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    r = client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()
    t = by(r["tiles"])
    vals = lambda k: {v["label"]: v["value"] for v in t[k]["values"]}  # noqa: E731
    assert t["youtube"]["state"] == "LIVE" and vals("youtube") == {
        "subscribers": 12300, "views": 1450000, "videos": 210}
    assert vals("shopify") == {"products": 14, "drafts": 5, "active": 9}
    assert vals("resend") == {"last emails": 3, "delivered": 2, "bounced": 1}
    w = vals("whop")
    assert w["active members"] == 2 and w["lapsed"] == 3 and w["sales today"] == 3
    assert w["today"] == 19700 and t["whop"]["updated_at"]
    assert all(t[k]["updated_at"] for k in ("youtube", "shopify", "resend"))
    assert t["claude"]["state"] == "MOCK" and "ANTHROPIC_API_KEY" in t["claude"]["note"]
    assert t["health"]["values"][0]["label"] == "live"
    n = FakeShop.calls
    again = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert FakeShop.calls == n and again["shopify"]["cached"]  # cached: no new API call
    client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice, params={"refresh": True})
    assert FakeShop.calls == n + 1


def test_not_configured_is_mock_and_failures_are_errors(client, world, alice, monkeypatch):
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["youtube"]["state"] == "MOCK" and "YOUTUBE_CHANNEL_IDS" in t["youtube"]["note"]
    assert t["shopify"]["state"] == "MOCK" and t["whop"]["state"] == "MOCK"
    assert all(not x["values"] for x in t.values() if x["state"] == "MOCK")
    L._CACHE.clear()
    monkeypatch.setenv("RESEND_API_KEY", "re_key")
    monkeypatch.setattr(L, "_http", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(401, json={"message": "bad key"}))))
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["resend"]["state"] == "ERROR" and t["resend"]["values"] == []
    assert "Resend HTTP 401: bad key" in t["resend"]["note"]
    # a valid Sending-access key gets 401 restricted_api_key on the list call: not an error
    L._CACHE.clear()
    monkeypatch.setattr(L, "_http", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(401, json={"name": "restricted_api_key",
                                              "message": "restricted to only send emails"}))))
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["resend"]["state"] == "LIVE" and "sending-only key" in t["resend"]["note"]
    other = client.get(f"/tenants/{world.tenant_b}/tiles", headers=alice)
    assert other.status_code in (403, 404)


def test_warnings_name_only_what_is_missing_and_never_go_stale(client, world, alice,
                                                               monkeypatch):
    """ADR-100: the YouTube warning names only the missing variable; MOCK and ERROR tiles
    aren't cached, so setting a variable or a recovered API shows on the next load."""
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-key")
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["youtube"]["note"].startswith("set YOUTUBE_CHANNEL_IDS (your channel ids")
    assert "YOUTUBE_API_KEY" not in t["youtube"]["note"]
    assert t["resend"]["note"] == "set RESEND_API_KEY"
    monkeypatch.setenv("YOUTUBE_CHANNEL_IDS", "UC1")
    monkeypatch.setattr(analytics, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(yt)))
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["youtube"]["state"] == "LIVE" and not t["youtube"]["cached"]  # not stale
    monkeypatch.setenv("RESEND_API_KEY", "re_key")
    calls = []

    def flaky(req):
        calls.append(1)
        return httpx.Response(503) if len(calls) == 1 else resend(req)
    monkeypatch.setattr(L, "_http", lambda: httpx.Client(
        base_url="https://api.resend.com", transport=httpx.MockTransport(flaky)))
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["resend"]["state"] == "ERROR"
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    assert t["resend"]["state"] == "LIVE"  # the error wasn't kept for 10 minutes


def test_whop_with_no_rows_says_why_instead_of_zero_dollars(client, world, alice, owner_db,
                                                           monkeypatch):
    """ADR-127: no Whop rows means the sync hasn't read them yet (Steady has real past
    sales), never $0.00 shown as if it were a measured number."""
    monkeypatch.setenv("WHOP_API_KEY", "whop")
    courses_biz(owner_db, world, name="Steady Trades University")
    t = by(client.get(f"/tenants/{world.tenant_a}/tiles", headers=alice).json()["tiles"])
    w = t["whop"]
    assert w["state"] == "LIVE" and "no Whop sales synced yet" in w["note"]
    assert "no Whop sync has run yet" in w["note"]
    assert all(v["unit"] != "cents" for v in w["values"])  # no $0.00 anywhere

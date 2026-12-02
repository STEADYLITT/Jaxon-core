"""ADR-085: the connector watchdog. Every LIVE connection is re-tested on each deploy and
once a day; one that fails turns ERROR everywhere and raises an alert in the console and
the morning page naming the variables to check. MOCK connections are never called."""

import pytest
from conftest import auth

from jackson_api import connections as C
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_a_live_connection_that_fails_turns_error_and_is_named(
        client, world, alice, maker, monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "yt-" + "k" * 30)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    calls = []

    def fine(ctx):
        calls.append("youtube")
        return {"channel": "ok"}
    monkeypatch.setattr(C.BY_ID["youtube"], "test", fine)
    monkeypatch.setattr(C.BY_ID["research"], "test", lambda ctx: calls.append("research"))
    out = Worker(maker).watchdog("deploy")
    assert out["tested"] == ["youtube"] and out["failed"] == []
    assert "research" not in calls  # MOCK: never called
    # a day later YouTube refuses the key
    def broken(ctx):
        raise C.TestFailed("YouTube refused the key")
    monkeypatch.setattr(C.BY_ID["youtube"], "test", broken)
    w = Worker(maker)
    assert w.watchdog("daily") is None  # not due yet: it ran less than 24h ago
    out = w.watchdog("deploy")  # every deploy re-tests
    assert out["failed"] == ["youtube"]
    rows = {r["id"]: r for r in client.get(f"/tenants/{world.tenant_a}/admin/connectors",
                                           headers=alice).json()}
    assert rows["youtube"]["mode"] == "ERROR" and rows["youtube"]["last_test"]["by"] == "watchdog"
    d = client.get(f"/tenants/{world.tenant_a}/dashboard", headers=alice).json()
    msg = [a["message"] for a in d["alerts"] if a["kind"] == "connector_error"]
    assert msg and "YOUTUBE_API_KEY" in msg[0] and "yt-kkk" not in str(d)
    m = client.get(f"/tenants/{world.tenant_a}/companies-morning", headers=alice).json()
    assert "CONNECTION ERRORS" in m["text"] and "YOUTUBE_API_KEY" in m["text"]
    s = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    assert "youtube" not in {c["id"] for c in s["connected"]}
    # fixed: the next check turns it LIVE again
    monkeypatch.setattr(C.BY_ID["youtube"], "test", fine)
    assert Worker(maker).watchdog("deploy")["failed"] == []
    rows = {r["id"]: r for r in client.get(f"/tenants/{world.tenant_a}/admin/connectors",
                                           headers=alice).json()}
    assert rows["youtube"]["mode"] == "LIVE"


def test_resend_watchdog_check_is_read_only_and_names_the_real_problem(monkeypatch):
    """The watchdog has no person to email: it checks the key read-only and sends nothing.
    Before, it always failed with "no email address" and blamed the variables."""
    import httpx

    monkeypatch.setenv("RESEND_API_KEY", "re_" + "x" * 30)
    monkeypatch.setenv("RESEND_FROM", "Jackson <hi@example.com>")
    seen = []

    def handler(code):
        def h(req):
            seen.append((req.method, req.url.path))
            return httpx.Response(code, json={"data": []})
        return h
    monkeypatch.setattr(C, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(handler(200))))
    r = C.run_test(C.BY_ID["email"], {"owner_email": None})
    assert r["ok"] and r["result"]["sent"] is False
    assert seen == [("GET", "/emails")]  # read only: no POST, nothing sent
    monkeypatch.setattr(C, "_new_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(handler(401))))
    r = C.run_test(C.BY_ID["email"], {"owner_email": None})
    assert not r["ok"] and "rejected RESEND_API_KEY" in r["error"]
    # a valid key with Sending access only: Resend says 401 restricted_api_key. Not broken.
    monkeypatch.setattr(C, "_new_client", lambda: httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(401, json={"name": "restricted_api_key", "message":
                                              "This API key is restricted to only send emails"}))))
    r = C.run_test(C.BY_ID["email"], {"owner_email": None})
    assert r["ok"] and r["result"]["key_kind"] == "sending only" and r["result"]["sent"] is False
    monkeypatch.setenv("RESEND_FROM", "not an address")
    r = C.run_test(C.BY_ID["email"], {"owner_email": None})
    assert not r["ok"] and "RESEND_FROM" in r["error"]

"""ADR-086: health and deploy awareness. The tile shows the last deploy and whether the
worker restarted unexpectedly (a start with no clean stop before it); a missing variable
gives a clear message instead of a crash loop."""

import pytest
from conftest import auth

from jackson_api import system_health as H
from jackson_api import worker as W


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_unexpected_restarts_and_deploys_are_told_apart(client, world, alice, maker,
                                                       monkeypatch):
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "dep-1")
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "abc1234def5678")
    with maker() as db:
        assert H.record_worker(db, "worker.started", "w1")["previous"] is None
    with maker() as db:  # started again with no clean stop: the last run crashed
        f = H.record_worker(db, "worker.started", "w2")
    assert f["unexpected"] and f["same_deploy"]
    s = client.get(f"/tenants/{world.tenant_a}/system", headers=alice).json()
    assert s["worker"]["last_start"] == "unexpectedly" and s["worker"]["restart_without_deploy"]
    assert s["worker"]["unexpected_restarts_7d"] == 1 and s["worker"]["commit"] == "abc1234def56"
    assert s["startup_problems"] == []  # not production in tests
    with maker() as db:  # a clean stop (a deploy sends SIGTERM), then the new deploy starts
        H.record_worker(db, "worker.stopped", "w2")
    monkeypatch.setenv("RAILWAY_DEPLOYMENT_ID", "dep-2")
    with maker() as db:
        f = H.record_worker(db, "worker.started", "w3")
    assert not f["unexpected"] and not f["same_deploy"]
    s = client.get(f"/tenants/{world.tenant_a}/system", headers=alice).json()
    assert s["worker"]["last_start"] == "cleanly" and s["worker"]["deployment"] == "dep-2"
    city = client.get(f"/tenants/{world.tenant_a}/city/state", headers=alice).json()
    assert city["system"]["unexpected"] is False and city["system"]["unexpected_7d"] == 1


def test_missing_worker_database_url_waits_with_a_clear_message(monkeypatch):
    monkeypatch.delenv("WORKER_DATABASE_URL", raising=False)
    said = []

    class Stop(Exception):
        pass

    def no_sleep(s):
        raise Stop()
    monkeypatch.setattr(W.time, "sleep", no_sleep)
    monkeypatch.setattr(W.log, "error", lambda msg, *a: said.append(msg % a if a else msg))
    with pytest.raises(Stop):
        W.main()
    assert said and "WORKER_DATABASE_URL is not set" in said[0] and "Railway" in said[0]

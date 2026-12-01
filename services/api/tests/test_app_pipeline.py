"""ADR-106: after EXECUTE, the pipeline: each department's steps from real step rows,
progress from completed steps, who is on it, when it started, an ETA only from real past
run times ("estimating" until there is history), WAITING ON YOU with exactly what to do,
failures with the reason and a Retry, and LIVE once everything is done."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import func, select
from test_app_ideas import idea
from test_whop import courses_biz

from jackson_api.db import bind_tenant
from jackson_api.models import LaunchStep
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_pipeline_states_eta_ask_and_retry(client, world, alice, maker, owner_db, drain,
                                           monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    lid = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute", headers=alice,
                      json={}).json()["id"]
    p = client.get(f"/tenants/{world.tenant_a}/app/launches/{lid}/pipeline",
                   headers=alice).json()
    assert p["total"] == 3 and p["done"] == 0 and p["progress"] == 0
    assert {d["name"] for d in p["departments"]} == {"Courses", "R&D", "You"}
    assert all(s["eta"]["text"] == "estimating" for s in p["steps"] if s["state"] == "queued")
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(12):
        w.run_once()
    p = client.get(f"/tenants/{world.tenant_a}/app/launches/{lid}/pipeline",
                   headers=alice).json()
    states = {s["kind"]: s["state"] for s in p["steps"]}
    assert states["course_build"] == "working"  # the build task runs: shown, not faked
    working = next(s for s in p["steps"] if s["kind"] == "course_build")
    assert working["started_at"] and working["who"]
    bind_tenant(owner_db, world.tenant_a)
    steps = {x.kind: x for x in owner_db.scalars(select(LaunchStep).where(
        LaunchStep.tenant_id == world.tenant_a))}
    steps["course_build"].status = "done"
    steps["course_build"].done_at = datetime.now(UTC)
    steps["research"].status = "waiting_human"
    steps["research"].ask = "Set APIFY_TOKEN in Railway, then press Done"
    owner_db.commit()
    p = client.get(f"/tenants/{world.tenant_a}/app/launches/{lid}/pipeline",
                   headers=alice).json()
    assert p["done"] == 1 and p["progress"] == 33
    assert [s["ask"] for s in p["waiting_on_you"]] == [
        "Set APIFY_TOKEN in Railway, then press Done"]
    course = next(d for d in p["departments"] if d["name"] == "Courses")
    assert course["progress"] == 100 and course["state"] == "done"
    rd = next(d for d in p["departments"] if d["name"] == "R&D")
    assert rd["state"] == "waiting on you"
    # a failed step shows its reason and can be retried
    bind_tenant(owner_db, world.tenant_a)
    st = owner_db.scalar(select(LaunchStep).where(LaunchStep.kind == "human",
                                                  LaunchStep.tenant_id == world.tenant_a))
    st.status, st.result = "failed", {"error": "Whop refused the request: plan not found"}
    owner_db.commit()
    p = client.get(f"/tenants/{world.tenant_a}/app/launches/{lid}/pipeline",
                   headers=alice).json()
    bad = next(s for s in p["steps"] if s["kind"] == "human")
    assert bad["state"] == "failed" and bad["retry"] and "plan not found" in bad["error"]
    r = client.post(f"/tenants/{world.tenant_a}/app/launches/{lid}/steps/{bad['id']}/retry",
                    headers=alice)
    assert r.status_code == 200, r.text
    owner_db.expire_all()
    assert owner_db.get(LaunchStep, st.id).status == "pending"
    again = client.post(f"/tenants/{world.tenant_a}/app/launches/{lid}/steps/{bad['id']}/retry",
                        headers=alice)
    assert again.status_code == 409
    # one runner per launch: while one is queued, a second retry reuses it (no double runs)
    from jackson_api.models import Task

    assert r.json()["runner"] == "new"
    bind_tenant(owner_db, world.tenant_a)
    st = owner_db.get(LaunchStep, st.id)
    st.status = "failed"
    owner_db.commit()
    count = lambda: owner_db.scalar(select(func.count()).select_from(Task).where(  # noqa: E731
        Task.tenant_id == world.tenant_a, Task.kind == "venture_step"))
    before = count()
    r2 = client.post(f"/tenants/{world.tenant_a}/app/launches/{lid}/steps/{bad['id']}/retry",
                     headers=alice)
    assert r2.status_code == 200 and r2.json()["runner"] == "existing"
    assert r2.json()["run_id"] is None
    owner_db.expire_all()
    assert count() == before


def test_eta_comes_from_real_history_only(world, owner_db):
    from jackson_api.app44 import _eta, _step_history

    assert _eta({}, "research", "queued")["text"] == "estimating"
    h = {"research": [60.0, 120.0, 600.0]}
    assert _eta(h, "research", "working")["text"] == "~2 min (median of 3 past run(s))"
    assert _eta(h, "research", "done")["text"] is None
    assert _step_history(owner_db, world.tenant_a) == {}
    assert datetime.now(UTC) - timedelta(seconds=1) < datetime.now(UTC)

"""ADR-217: every approval does something. Approving any approval type creates a real
queued job (a run with a task) that a worker picks up, and the item shows Queued, Running,
Done or Failed with a plain reason. No approval ends in silence."""

import uuid

from conftest import auth, preview_ok
from sqlalchemy import text
from test_app_ideas import idea
from test_idea_launch import IDEA, checks, u  # noqa: F401
from test_whop import courses_biz

from jackson_api import jobs as J
from jackson_api.db import bind_tenant
from jackson_api.models import ContentItem
from jackson_api.worker import Worker


def run_job(maker, owner_db, tenant, run_id, *, tries=12) -> dict:
    """Let a real worker pick tasks until this job has left the queue."""
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(tries):
        owner_db.expire_all()
        bind_tenant(owner_db, tenant)
        v = J.view(owner_db, tenant, run_id)
        if v["state"] in ("done", "failed", "waiting"):
            return v
        if not w.run_once():
            break
    owner_db.expire_all()
    bind_tenant(owner_db, tenant)
    return J.view(owner_db, tenant, run_id)


def assert_ran(maker, owner_db, tenant, job):
    assert job and job["state"] in ("queued", "running", "done") and job["label"], job
    assert job["reason"]
    tasks = owner_db.execute(text("select kind from tasks where run_id = :r"),
                             {"r": job["run_id"]}).all()
    assert tasks, "the approval made no task"
    v = run_job(maker, owner_db, tenant, job["run_id"])
    assert v["state"] != "queued", v  # a worker picked it up
    assert v["label"] in ("Done", "Failed", "Running", "Waiting for you") and v["reason"]
    return v


def _draft(owner_db, world, body="New this week: our starter kit. Link in bio.",
           channel="facebook", sponsored=False):
    bind_tenant(owner_db, world.tenant_a)
    c = ContentItem(tenant_id=world.tenant_a, channel=channel, kind="post",
                    title=f"Draft {uuid.uuid4().hex[:4]}", body=body, hashtags=[],
                    sponsored=sponsored, assets=[], status="in_review", review={"passed": True})
    owner_db.add(c)
    owner_db.commit()
    return c.id


def test_executing_an_idea_queues_its_launch_and_starts_the_needs_flow(
        client, world, make_token, owner_db, maker, drain):
    h = auth(make_token, world.alice)
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    r = client.post(f"/tenants/{world.tenant_a}/app/ideas/{oid}/execute", headers=h, json={})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["kit"]["id"] == oid  # the Launch Plan and Needs flow started too
    kit = client.get(u(world, f"/{oid}"), headers=h).json()
    assert kit["status"] == "running" and kit["standing"] and kit["wizard"]
    assert_ran(maker, owner_db, world.tenant_a, out["job"])


def test_a_kit_approval_is_a_job(client, world, make_token, owner_db, maker, drain,
                                 checks):  # noqa: F811
    h = auth(make_token, world.alice)
    kid = client.post(u(world), json={"idea": IDEA}, headers=h).json()["id"]
    r = client.post(u(world, f"/{kid}/approve"), json={"daily_cap_usd": 3,
                                                       "monthly_cap_usd": 75}, headers=h)
    assert r.status_code == 200, r.text
    v = assert_ran(maker, owner_db, world.tenant_a, r.json()["job"])
    assert v["state"] == "done" and "Setup 0 of" in v["reason"]


def test_a_preview_yes_is_a_job(client, world, make_token, owner_db, maker, drain):
    h = auth(make_token, world.alice)
    one = _draft(owner_db, world, "Post 1: our starter kit is out.")
    items = client.get(f"/tenants/{world.tenant_a}/app/preview", headers=h).json()["items"]
    it = next(x for x in items if x["id"] == str(one))
    r = client.post(f"/tenants/{world.tenant_a}/app/preview/{one}/approve", headers=h,
                    json={"hash": it["hash"]})
    assert r.status_code == 200, r.text
    v = assert_ran(maker, owner_db, world.tenant_a, r.json()["job"])
    assert v["state"] == "done" and "exact words" in v["reason"]


def test_every_immediate_approval_kind_has_a_worker_that_reports(world, owner_db, maker,
                                                                  drain):
    """agent, pivot, say, note, preview, kit: each queues approval_apply, and the
    worker either says what changed (Done) or why it couldn't (Failed)."""
    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.execute(text("select id from users where auth_subject = :s"),
                           {"s": world.alice}).scalar()
    runs = {}
    for kind, data in (("pivot", {"choice": "price"}), ("say", {"key": "dm1", "choice": "B"}),
                       ("note", {"summary": "noted"}),
                       ("agent", {}), ("preview", {"hash": "nope"}), ("kit", {})):
        runs[kind] = J.dispatch(owner_db, world.tenant_a, uid, kind, uuid.uuid4(), kind,
                                data=data).id
    owner_db.commit()
    assert set(runs) == set(J.APPLY)
    seen = {k: run_job(maker, owner_db, world.tenant_a, r) for k, r in runs.items()}
    for k in ("pivot", "say", "note"):
        assert seen[k]["state"] == "done", (k, seen[k])
    for k in ("agent", "preview", "kit"):  # nothing there: failed, with the reason
        assert seen[k]["state"] == "failed" and "no longer exists" in seen[k]["reason"]


def test_a_job_nobody_picks_up_says_so(world, owner_db, drain):
    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.execute(text("select id from users where auth_subject = :s"),
                           {"s": world.alice}).scalar()
    run = J.dispatch(owner_db, world.tenant_a, uid, "note", uuid.uuid4(), "x")
    owner_db.flush()
    owner_db.execute(text("update tasks set created_at = now() - interval '30 minutes' "
                          "where run_id = :r"), {"r": run.id})
    v = J.view(owner_db, world.tenant_a, run.id)
    assert v["state"] == "queued" and "worker isn't running" in v["reason"]
    owner_db.rollback()


def test_jobs_api(client, world, make_token, owner_db, drain):
    h = auth(make_token, world.alice)
    cid = _draft(owner_db, world)
    preview_ok(client, world.tenant_a, cid, h)
    jobs = client.get(f"/tenants/{world.tenant_a}/jobs", headers=h).json()["jobs"]
    assert jobs and jobs[0]["label"] == "Queued"
    one = client.get(f"/tenants/{world.tenant_a}/jobs/{jobs[0]['run_id']}", headers=h)
    assert one.status_code == 200 and one.json()["state"] == "queued"
    other = client.get(f"/tenants/{world.tenant_b}/jobs", headers=h)
    assert other.status_code in (403, 404)


def test_approving_an_agent_is_a_job(client, world, make_token, owner_db, maker, drain):
    from test_agents import create

    h = auth(make_token, world.alice)
    spec = create(client, world, h)
    r = client.post(f"/tenants/{world.tenant_a}/agents/{spec['id']}/approve", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "testing" and r.json()["job"]["kind"] == "agent_eval"
    assert_ran(maker, owner_db, world.tenant_a, r.json()["job"])


def test_approving_a_launch_is_a_job_even_with_nothing_left_to_do(
        client, world, make_token, owner_db, maker, drain):
    h = auth(make_token, world.alice)
    courses_biz(owner_db, world, name="Steady Trades University")
    oid = idea(owner_db, world)
    p = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=h, json={})
    assert p.status_code == 201, p.text
    r = client.post(f"/tenants/{world.tenant_a}/launches/{p.json()['id']}/approve", headers=h,
                    json={"total_budget_cents": 2500, "daily_cap_cents": 500,
                          "duration_days": 10})
    assert r.status_code == 200, r.text
    assert_ran(maker, owner_db, world.tenant_a, r.json()["job"])

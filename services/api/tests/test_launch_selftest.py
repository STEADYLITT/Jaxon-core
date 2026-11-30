"""ADR-081: end-to-end Launch self-test in the sandbox. One full Launch goes idea ->
proposed -> approved -> built -> drafted with no outside keys (every hand MOCK), and the test
records exactly where it stops. The findings are written up in docs/SELFTEST.md."""

import json
import os
import uuid

import pytest
from conftest import auth
from sqlalchemy import select
from test_ventures import idea

from jackson_api.models import Approval, LaunchStep, Task
from jackson_api.worker import Worker

PLAN = {"budget_usd": 10, "days": 7, "steps": [
    {"kind": "research", "title": "Find where traders talk about replay practice",
     "params": {"terms": ["trading replay practice"]}},
    {"kind": "social_post", "title": "Write the launch post",
     "params": {"channel": "x", "brief": "Replay Trainer is live: practise on past markets."}},
    {"kind": "ad_draft", "title": "Draft a paused ad", "params": {
        "platform": "meta", "name": "Replay Trainer launch", "objective": "traffic",
        "daily_budget_cents": 500, "copy": "Practise trading on replayed markets."}},
    {"kind": "announce", "title": "Tell the community", "params": {
        "platform": "discord", "text": "Replay Trainer is live."}},
    {"kind": "store_build", "title": "Build the store draft", "params": {}},
    {"kind": "site_build", "title": "Build the website", "params": {
        "business_name": "Replay Trainer", "tagline": "Practise on replayed markets"}},
    {"kind": "course_build", "title": "Build the course draft", "params": {
        "brief": "Replay Trainer: practising trading decisions on replayed markets"}},
]}
KEYS = ("APIFY_TOKEN", "UPLOADPOST_API_KEY", "UPLOADPOST_USER", "META_ACCESS_TOKEN",
        "META_AD_ACCOUNT_ID", "DISCORD_BOT_TOKEN", "TELEGRAM_BOT_TOKEN", "ANTHROPIC_API_KEY")


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_one_launch_end_to_end_in_the_sandbox(client, world, alice, maker, owner_db, drain,
                                              monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    report = {}
    oid = idea(owner_db, world, plan=PLAN, line="courses")
    from jackson_api.models import Opportunity

    owner_db.execute(Opportunity.__table__.update().where(Opportunity.id == oid).values(
        economics={"inputs": {"price": 49.0}, "contribution_margin_pct": 80.0,
                   "monthly_profit_usd": None}))
    owner_db.commit()
    # Steady grants Shopify drafts to the business (his yes; drafts are never published)
    g = client.post(f"/tenants/{world.tenant_a}/tool-grants", headers=alice,
                    json={"tool_name": "shopify.drafts", "business_id": str(world.biz_a)})
    assert g.status_code == 201, g.text
    report["1 idea"] = f"ok: a sourced idea with a {len(PLAN['steps'])}-step plan"
    p = client.post(f"/tenants/{world.tenant_a}/ideas/{oid}/propose", headers=alice, json={})
    assert p.status_code == 201, p.text
    la = p.json()
    report["2 proposed"] = f"ok: Launch {la['status']} with {len(la['steps'])} steps"
    a = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/approve", headers=alice,
                    json=la["suggested_scope"])
    assert a.status_code == 200, a.text
    report["3 approved"] = "ok: one approval with scope " + json.dumps(
        {k: la["suggested_scope"][k] for k in ("total_budget_cents", "channels")})
    w = Worker(maker, retry_base_seconds=0)
    breaks = []
    for _ in range(12):  # Steady presses "Done" on each blocked step, as he would
        for _ in range(10):
            w.run_once()
        owner_db.expire_all()
        blocked = owner_db.scalar(select(LaunchStep).where(
            LaunchStep.launch_id == uuid.UUID(la["id"]),
            LaunchStep.status == "waiting_human").order_by(LaunchStep.seq))
        if blocked is None:
            break
        breaks.append({"step": blocked.seq, "kind": blocked.kind, "ask": blocked.ask})
        how = "done" if blocked.kind == "human" else "skip"  # a missing key: Steady skips
        r = client.post(f"/tenants/{world.tenant_a}/launches/{la['id']}/steps/{blocked.id}/{how}",
                        headers=alice)
        assert r.status_code == 200, r.text
    report["breaks"] = breaks
    owner_db.expire_all()
    steps = owner_db.scalars(select(LaunchStep).where(
        LaunchStep.launch_id == uuid.UUID(la["id"])).order_by(LaunchStep.seq)).all()
    report["4 steps"] = [{"step": s.seq, "kind": s.kind, "status": s.status,
                          "ask": (s.ask or "")[:160], "result": s.result} for s in steps]
    tasks = owner_db.scalars(select(Task).where(Task.tenant_id == world.tenant_a)).all()
    report["5 tasks"] = sorted({f"{t.kind}:{t.status}" for t in tasks})
    report["errors"] = [f"{t.kind}: {t.error}" for t in tasks if t.status == "failed"]
    report["6 approvals"] = [a.description[:120] for a in owner_db.scalars(select(Approval).where(
        Approval.tenant_id == world.tenant_a)).all()]
    out = os.environ.get("SELFTEST_OUT")
    if out:
        with open(out, "w") as f:
            json.dump(report, f, indent=2, default=str)
    # every step ends in a clear state: done, or waiting on Steady with the exact reason.
    # None fails silently and none is left running.
    assert all(s.status in ("done", "waiting_human", "skipped") for s in steps), report["4 steps"]
    # the findings in docs/SELFTEST.md (ADR-083): writing steps draft without their
    # publishing accounts; build steps build drafts; only research and Discord still wait
    by = {s.kind: s for s in steps}
    needs = {b["kind"]: b["ask"] for b in breaks}
    assert set(needs) == {"research", "announce"}, needs
    assert "APIFY_TOKEN" in needs["research"] and "DISCORD_BOT_TOKEN" in needs["announce"]
    for k in ("social_post", "ad_draft"):
        assert by[k].status == "done" and by[k].result["drafted"] is True, by[k].result
        assert by[k].result["published"] is False
    for k in ("store_build", "site_build", "course_build"):
        assert by[k].status == "done" and by[k].result["queued"], by[k].result
    built = {t.kind: t.status for t in tasks if t.kind in (
        "store_build", "site_build", "course_build")}
    report["7 built"] = built
    if out:
        with open(out, "w") as f:
            json.dump(report, f, indent=2, default=str)
    assert built == {"store_build": "succeeded", "site_build": "succeeded",
                     "course_build": "succeeded"}, built
    from jackson_api.models import ContentItem, ShopProduct

    drafts = owner_db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == world.tenant_a)).all()
    assert drafts and all(d.status != "published" for d in drafts)
    assert all(p.status == "DRAFT" for p in owner_db.scalars(select(ShopProduct).where(
        ShopProduct.tenant_id == world.tenant_a)).all())
    assert not report["6 approvals"]  # nothing was posted, spent or sent

"""ADR-149: the nightly self-report on Home. Every number comes from real rows in the
window; MOCK is labelled; one thing for Steady to do."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth, run_state
from sqlalchemy import select, update

from jackson_api import overnight as O
from jackson_api.db import bind_tenant
from jackson_api.models import ContentItem, ModelUsage, Task, User
from jackson_api.worker import TaskResult, Worker
from jackson_api.worker_errors import NonRetryableError


@pytest.fixture()
def h(make_token, world):
    return auth(make_token, world.alice)


def test_window_is_since_8pm_last_night_in_steadys_time_zone():
    morning = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)  # 8 AM in Chicago
    start, end, tz = O.window(morning, "America/Chicago")
    assert tz == "America/Chicago" and end == morning
    assert start == datetime(2026, 12, 5, 2, 0, tzinfo=UTC)  # 8 PM Dec 4 in Chicago
    evening = datetime(2026, 12, 6, 3, 0, tzinfo=UTC)  # 9 PM Dec 5 in Chicago
    assert O.window(evening, "America/Chicago")[0] == datetime(2026, 12, 5, 2, 0, tzinfo=UTC)
    s, _, tz = O.window(morning, "Not/AZone")
    assert tz == "UTC" and s == datetime(2026, 12, 4, 20, 0, tzinfo=UTC)
    assert O.words("idea_scan", 1) == "1 idea scan" and O.words("x_y", 2) == "2 x y runs"


def _run(client, world, h, maker, handler):
    r = client.post(f"/tenants/{world.tenant_a}/commands", headers=h, json={
        "type": "PLAN", "objective": "night", "idempotency_key": uuid.uuid4().hex})
    Worker(maker, handlers={"plan": handler}, retry_base_seconds=0).run_once()
    return r.json()["id"]


def test_quiet_night_says_so_and_still_gives_one_thing(client, world, h, owner_db):
    r = O.report(owner_db, world.tenant_a)
    assert r["quiet"] and r["headline"] == "Quiet night: Jackson didn't run anything."
    assert r["lines"] == [] and r["spent"]["ai_usd"] == 0
    assert r["one_thing"]["text"]


def test_counts_only_real_rows_in_the_window(client, world, h, owner_db, maker, drain):
    ok = _run(client, world, h, maker, lambda ctx: TaskResult({"ok": True}))
    bad = _run(client, world, h, maker, lambda ctx: (_ for _ in ()).throw(
        NonRetryableError("Shopify refused SHOPIFY_TOKEN")))
    old = _run(client, world, h, maker, lambda ctx: TaskResult({"ok": True}))
    _, old_tasks = run_state(owner_db, old)
    owner_db.execute(update(Task).where(Task.id == old_tasks[0].id).values(
        finished_at=datetime.now(UTC) - timedelta(days=2)))
    bind_tenant(owner_db, world.tenant_a)
    run_id = uuid.UUID(ok)
    for mode, cost in (("live", 120_000), ("live", 30_000), ("mock", 0)):
        owner_db.add(ModelUsage(tenant_id=world.tenant_a, run_id=run_id, provider="anthropic",
                                model="m", mode=mode, profile="default", input_tokens=1,
                                output_tokens=1, cost_usd_micros=cost))
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    for ext in ("mock-1", None):
        owner_db.add(ContentItem(tenant_id=world.tenant_a, channel="facebook", kind="post",
                                 title="t", body="b", hashtags=[], assets=[],
                                 status="published" if ext else "draft", review={},
                                 external_post_id=ext, approved_by=uid if ext else None,
                                 approved_at=datetime.now(UTC) if ext else None))
    owner_db.commit()

    r = O.report(owner_db, world.tenant_a, tz="America/Chicago")
    assert not r["quiet"] and r["tz"] == "America/Chicago"
    assert [d["count"] for d in r["did"]] == [1] and r["did"][0]["kind"] == "plan"
    assert r["failed"] == [{"kind": "plan", "count": 1}]
    assert r["spent"]["ai_usd"] == 0.15 and r["spent"]["ai_calls"] == 2
    assert r["spent"]["mock_calls"] == 1 and "$0.15 on AI" in r["spent"]["words"]
    assert r["went_out"] == {"posts": 0, "posts_mock": 1, "emails": 0, "emails_mock": 0}
    assert r["drafts"] == 2
    text = "\n".join(r["lines"])
    assert "Finished 1 job(s): 1 plan." in text
    assert "Nothing was posted or sent for real." in text
    assert "MOCK only (practice, nobody saw it): 1 post(s), 0 email(s)." in text
    assert "1 job(s) failed" in text and "More → Safety" in text
    assert r["headline"] == "Overnight Jackson finished 1 job(s), 1 failed and spent $0.15 on AI."
    assert bad  # the failed run exists
    lines = O.brief_lines(r)
    assert lines[0] == "OVERNIGHT" and any(x.startswith("- The one thing for you:")
                                           for x in lines)


def test_home_carries_the_report_in_steadys_time_zone(client, world, h):
    r = client.get(f"/tenants/{world.tenant_a}/app/home?tz=America/New_York", headers=h)
    assert r.status_code == 200, r.text
    n = r.json()["overnight"]
    assert n["tz"] == "America/New_York" and n["one_thing"]["source"] in (
        "next_step", "approvals", "none")


def test_console_home_shows_overnight_first(client, world, make_token):
    from test_console_ui import console

    with console(client, world, make_token(world.alice)) as (page, errors):
        page.evaluate("location.hash = 'home'")
        page.wait_for_selector("#night49", timeout=15_000)
        # ADR-210: the Real Estate cards open Home; the overnight card is still there below them
        ids = page.eval_on_selector_all("#tab-home > *", "els => els.map(e => e.id)")
        assert ids[0] == "re210"
        assert "night49" in ids and ids.index("night49") > ids.index("intake206")
        assert page.locator("#night49").is_visible()
        text = page.locator("#night49").inner_text()
        assert "Quiet night" in text and "The one thing for you" in text
        assert not errors, errors

"""ADR-088: the daily Money page (real Whop rows only) and drafts for the next three days
of posts, waiting in Approvals. Code usage is "not read"; nothing is posted."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api.models import Approval, Task
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def ends(hours=30):
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


def test_money_page_is_real_whop_rows(client, world, alice, owner_db):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    m = client.get(f"/tenants/{world.tenant_a}/money", headers=alice,
                   params={"codes": "blackfriday,REPLAY1", "ends_at": ends()}).json()
    assert m["business"] == "Steady Trades University"  # picked by default
    assert m["today"]["sales"] == 3 and m["today"]["revenue_cents"] == 19700
    assert m["sales_7d"] == 3 and len(m["week"]) == 7
    assert m["members"] == {"active": 2, "lapsed": 3, "new_7d": 2}
    assert m["codes"]["names"] == ["BLACKFRIDAY", "REPLAY1"] and m["codes"]["uses"] is None
    assert "hours left" in m["codes"]["state"] and "not read" in m["codes"]["uses_note"]
    assert any("end within 36 hours" in x for x in m["next"])
    assert any("3 lapsed members" in x for x in m["next"])
    empty = client.get(f"/tenants/{world.tenant_a}/money", headers=alice,
                       params={"business_id": str(world.biz_a)}).json()
    assert empty["sales_7d"] == 0 and any("No Whop sales in 7 days" in x for x in empty["next"])


def test_three_days_of_post_drafts_wait_in_approvals(client, world, alice, maker, owner_db,
                                                     drain):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    r = client.post(f"/tenants/{world.tenant_a}/money/posts", headers=alice,
                    json={"codes": ["BLACKFRIDAY", "REPLAY1"], "ends_at": ends()})
    assert r.status_code == 202 and r.json()["posted"] is False
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    asks = owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                   Approval.status == "pending")).all()
    text = "\n".join(a.description for a in asks)
    assert len(asks) == 3 and all(a.category == "public_post" for a in asks)
    assert "countdown" in text and "last day" in text and "after" in text
    assert "Steady Trades University" in text and "not read" in text
    tasks = owner_db.scalars(select(Task).where(Task.tenant_id == world.tenant_a,
                                                Task.kind == "day_post")).all()
    assert len(tasks) == 3 and all(t.status == "waiting_approval" for t in tasks)


def test_money_on_jacksons_home(client, world, make_token, owner_db):
    from test_console_ui import console

    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    with console(client, world, make_token(world.alice)) as (page, errors):
        page.wait_for_selector("#mn-sum:has-text('Steady Trades University')")
        assert "3 lapsed" in page.text_content("#mn-sum")
        assert errors == []

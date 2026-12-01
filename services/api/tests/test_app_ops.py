"""ADR-107: the Ops tab: every command that went out with its state, tasks, agents, what
it built, failures and times, filterable by state and searchable."""

import pytest
from conftest import auth, new_run
from test_drafting import ends
from test_offer_push import whop_rows
from test_whop import courses_biz

from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_ops_lists_real_runs_with_filters(client, world, alice, maker, owner_db, drain,
                                          make_token):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    whop_rows(owner_db, world, stu)
    client.post(f"/tenants/{world.tenant_a}/money/posts", headers=alice,
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    new_run(client, world, make_token)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(6):
        w.run_once()
    r = client.get(f"/tenants/{world.tenant_a}/app/ops", headers=alice).json()
    assert r["counts"]["all"] == 4 and r["counts"]["waiting"] == 3
    post = next(x for x in r["rows"] if x["objective"].startswith("Weekend post"))
    assert post["status"] == "waiting_approval" and post["tasks"] == 1
    assert post["agents"] and post["started_at"] and post["finished_at"] is None
    waiting = client.get(f"/tenants/{world.tenant_a}/app/ops", headers=alice,
                         params={"status": "waiting"}).json()["rows"]
    assert len(waiting) == 3 and all(x["status"] == "waiting_approval" for x in waiting)
    found = client.get(f"/tenants/{world.tenant_a}/app/ops", headers=alice,
                       params={"q": "weekend post"}).json()["rows"]
    assert len(found) == 3
    assert client.get(f"/tenants/{world.tenant_b}/app/ops", headers=alice).status_code in (
        403, 404)

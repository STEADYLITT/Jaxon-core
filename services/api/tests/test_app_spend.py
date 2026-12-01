"""ADR-108: the Spend tab: real AI and money line items grouped by task, agent, department,
model or tool, each line clickable to its runs; cap left; projected month is an ESTIMATE."""

import uuid

import pytest
from conftest import auth, new_run, run_state

from jackson_api.db import bind_tenant
from jackson_api.models import LedgerEntry, ModelUsage
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def test_spend_lines_group_and_link_to_runs(client, world, alice, maker, owner_db,
                                            make_token, monkeypatch):
    monkeypatch.setenv("MODEL_MONTHLY_BUDGET_USD", "20")
    rid = new_run(client, world, make_token, objective="Find a trades course niche")
    Worker(maker, retry_base_seconds=0).run_once()
    _, tasks = run_state(owner_db, rid)
    run = uuid.UUID(rid)
    bind_tenant(owner_db, world.tenant_a)
    owner_db.add_all([
        ModelUsage(tenant_id=world.tenant_a, run_id=run, task_id=tasks[0].id,
                   provider="anthropic", model="big", mode="live", profile="standard",
                   input_tokens=1, output_tokens=1, cost_usd_micros=1_500_000),
        ModelUsage(tenant_id=world.tenant_a, run_id=run, provider="local", model="small",
                   mode="mock", profile="cheap", input_tokens=1, output_tokens=1,
                   cost_usd_micros=0),
        LedgerEntry(tenant_id=world.tenant_a, run_id=run, kind="commit", amount_cents=300,
                    description="fal.ai: image", idempotency_key=f"x-{uuid.uuid4()}")])
    owner_db.commit()
    s = client.get(f"/tenants/{world.tenant_a}/app/spend", headers=alice).json()
    assert s["total_usd"] == 4.5 and s["group"] == "task"
    by_name = {ln["name"]: ln for ln in s["lines"]}
    assert by_name[tasks[0].title]["usd"] == 1.5
    assert by_name["Find a trades course niche"]["usd"] == 3.0
    assert s["lines"][0]["usd"] == 3.0
    assert all(r["id"] == rid for ln in s["lines"] for r in ln["runs"])
    assert s["ai"]["month_usd"] == 1.5 and s["ai"]["remaining_usd"] == 18.5
    assert s["projected"]["label"] == "ESTIMATE" and s["projected"]["assumptions"]
    by_model = client.get(f"/tenants/{world.tenant_a}/app/spend", headers=alice,
                          params={"group": "model"}).json()["lines"]
    names = {ln["name"]: ln for ln in by_model}
    assert names["anthropic/big"]["usd"] == 1.5 and names["local/small"]["mock"]
    assert names["Not an AI call"]["usd"] == 3.0
    tools = {ln["name"] for ln in client.get(f"/tenants/{world.tenant_a}/app/spend",
                                              headers=alice,
                                              params={"group": "tool"}).json()["lines"]}
    assert tools == {"AI model", "fal.ai"}
    one = client.get(f"/tenants/{world.tenant_a}/app/ops", headers=alice,
                     params={"run": rid}).json()["rows"]
    assert [x["id"] for x in one] == [rid]
    assert client.get(f"/tenants/{world.tenant_b}/app/spend", headers=alice).status_code in (
        403, 404)

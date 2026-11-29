"""ADR-080: the BLACKFRIDAY + REPLAY1 push. Jackson drafts (never sends) an offer plan from
real Whop rows only and queues the drafts in Approvals; what it can't read it says."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz

from jackson_api.models import Approval, RevenueEntry, Task, WhopMember
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def ends(days=2):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def whop_rows(owner_db, world, biz):
    from jackson_api.db import bind_tenant

    bind_tenant(owner_db, world.tenant_a)
    for i, cents in enumerate((4900, 4900, 9900)):
        owner_db.add(RevenueEntry(tenant_id=world.tenant_a, business_id=biz, kind="actual",
                                  amount_cents=cents, currency="USD", period="2026-11",
                                  source="whop", reference=f"whop:pay_{i}"))
    for i, st in enumerate(("active", "active", "canceled", "expired", "canceled")):
        owner_db.add(WhopMember(tenant_id=world.tenant_a, membership_id=f"mem_{i}",
                                business_id=biz, status=st))
    owner_db.commit()


def test_facts_are_real_rows_and_say_what_isnt_read(client, world, alice, owner_db):
    biz = courses_biz(owner_db, world, name="Replay Trainer")
    f = client.get(f"/tenants/{world.tenant_a}/offers/facts", headers=alice).json()
    assert f["sales_90d"] == 0 and f["past_buyers"] == 0 and f["avg_sale_cents"] is None
    whop_rows(owner_db, world, biz)
    f = client.get(f"/tenants/{world.tenant_a}/offers/facts", headers=alice).json()
    assert (f["sales_90d"], f["revenue_90d_cents"], f["avg_sale_cents"]) == (3, 19700, 6566)
    assert (f["members_active"], f["members_lapsed"]) == (2, 3)
    assert f["code_uses"] is None and "not read" in f["code_uses_note"]


def test_push_drafts_three_messages_into_approvals_and_sends_nothing(
        client, world, alice, maker, owner_db, drain, make_token):
    biz = courses_biz(owner_db, world, name="Replay Trainer")
    whop_rows(owner_db, world, biz)
    carol = auth(make_token, world.carol)
    body = {"codes": ["blackfriday", "REPLAY1"], "ends_at": ends(), "business_id": str(biz)}
    assert client.post(f"/tenants/{world.tenant_a}/offers/push", headers=carol,
                       json=body).status_code == 403
    r = client.post(f"/tenants/{world.tenant_a}/offers/push", headers=alice, json=body)
    assert r.status_code == 202, r.text
    assert r.json()["sent"] is False
    # the same push twice starts nothing new
    client.post(f"/tenants/{world.tenant_a}/offers/push", headers=alice, json=body)
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    asks = owner_db.scalars(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                   Approval.status == "pending")).all()
    assert len(asks) == 3
    text = "\n".join(a.description for a in asks)
    assert "BLACKFRIDAY / REPLAY1" in text and "audience: 3 real Whop members" in text
    assert "audience: 2 real Whop members" in text
    assert "3 sales / $197.00 in 90 days" in text and "not read" in text
    post = next(a for a in asks if a.category == "public_post")
    client.post(f"/tenants/{world.tenant_a}/approvals/{post.id}/decision", headers=alice,
                json={"decision": "approve"})
    for _ in range(2):
        w.run_once()
    t = owner_db.scalar(select(Task).where(Task.tenant_id == world.tenant_a,
                                           Task.kind == "offer_draft",
                                           Task.status == "succeeded"))
    assert t is not None and t.output["sent"] is False


def test_ended_codes_and_empty_audiences_draft_nothing(client, world, alice, maker, owner_db,
                                                        drain):
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    r = client.post(f"/tenants/{world.tenant_a}/offers/push", headers=alice,
                    json={"codes": ["BLACKFRIDAY"], "ends_at": past})
    assert r.status_code == 409
    client.post(f"/tenants/{world.tenant_a}/offers/push", headers=alice,
                json={"codes": ["BLACKFRIDAY"], "ends_at": ends()})
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(4):
        w.run_once()
    assert owner_db.scalar(select(Approval).where(Approval.tenant_id == world.tenant_a)) is None
    outs = [t.output for t in owner_db.scalars(select(Task).where(
        Task.tenant_id == world.tenant_a, Task.kind == "offer_draft")).all()]
    assert len(outs) == 3 and all("real count is 0" in o["skipped"] for o in outs)

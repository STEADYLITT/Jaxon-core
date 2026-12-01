"""ADR-098: Whop member names and purchase history, exactly as Whop sends them, in the STU
week plan and the contact drafts. Shown to the owner only; a member Whop sent no name for
shows as "member <id> (no name from Whop)"; nothing is invented."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import select
from test_whop import courses_biz

from jackson_api.db import bind_tenant
from jackson_api.models import Approval, WhopMember
from jackson_api.whop_sync import record_payment, upsert_member
from jackson_api.worker import Worker


@pytest.fixture()
def alice(make_token, world):
    return auth(make_token, world.alice)


def seed(owner_db, world, stu):
    bind_tenant(owner_db, world.tenant_a)
    now = datetime.now(UTC)
    upsert_member(owner_db, world.tenant_a, {
        "id": "mem_new", "status": "active", "user_id": "user_1",
        "user": {"id": "user_1", "name": "Dana Ruiz", "username": "danabuilds"}})
    upsert_member(owner_db, world.tenant_a, {"id": "mem_anon", "status": "active",
                                             "user_id": "user_2"})
    owner_db.flush()
    for mid in ("mem_new", "mem_anon"):
        row = owner_db.scalar(select(WhopMember).where(WhopMember.membership_id == mid,
                                                       WhopMember.tenant_id == world.tenant_a))
        row.business_id, row.created_at = stu, now - timedelta(days=1)
    for pid, cents in (("pay_1", "49.00"), ("pay_2", "99.00")):
        record_payment(owner_db, world.tenant_a, {
            "id": pid, "status": "paid", "total": {"amount": cents},
            "membership": {"id": "mem_new"}, "product": {"title": "Trades Blueprint"},
            "user": {"id": "user_1", "name": "Dana Ruiz"},
            "paid_at": (now - timedelta(hours=2 if pid == "pay_2" else 30)).isoformat()})
    record_payment(owner_db, world.tenant_a, {  # the same payment again: recorded once
        "id": "pay_1", "status": "paid", "total": {"amount": "49.00"},
        "membership": {"id": "mem_new"}})
    owner_db.commit()


def test_names_and_purchases_are_whops_and_owner_only(client, world, alice, owner_db,
                                                       make_token):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    seed(owner_db, world, stu)
    m = owner_db.scalar(select(WhopMember).where(WhopMember.membership_id == "mem_new",
                                                 WhopMember.tenant_id == world.tenant_a))
    assert (m.name, m.username) == ("Dana Ruiz", "danabuilds")
    assert [p["payment_id"] for p in m.purchases] == ["pay_2", "pay_1"]
    assert m.purchases[0]["amount_cents"] == 9900 and m.last_paid_at is not None
    p = client.get(f"/tenants/{world.tenant_a}/money/week", headers=alice).json()
    assert p["names_shown"] is True
    new = next(c for c in p["days"][0]["contact"] if c["who"] == "new members")
    people = {x["membership_id"]: x for x in new["people"]}
    assert people["mem_new"]["label"] == "Dana Ruiz"
    assert people["mem_new"]["purchases_total"] == 2 and people["mem_new"]["spent_cents"] == 14800
    assert people["mem_anon"]["label"] == "member mem_anon (no name from Whop)"
    viewer = client.get(f"/tenants/{world.tenant_a}/money/week",
                        headers=auth(make_token, world.carol)).json()
    assert viewer["names_shown"] is False and "Dana" not in str(viewer)
    assert "owner only" in viewer["note"]


def test_contact_drafts_name_who_they_are_for(client, world, alice, maker, owner_db, drain):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    seed(owner_db, world, stu)
    r = client.post(f"/tenants/{world.tenant_a}/money/week/today", headers=alice, json={})
    assert r.status_code == 202
    w = Worker(maker, retry_base_seconds=0)
    for _ in range(3):
        w.run_once()
    ask = owner_db.scalar(select(Approval).where(Approval.tenant_id == world.tenant_a,
                                                 Approval.category == "outbound_campaign"))
    assert "To (real Whop members):" in ask.description
    assert "- Dana Ruiz (2 purchase(s), $148.00 total; last bought Trades Blueprint for " \
           "$99.00 on" in ask.description
    assert "- member mem_anon (no name from Whop) (0 purchase(s), $0.00 total; no paid " \
           "purchase on record)" in ask.description


def test_customers_are_ranked_from_real_history_owner_only(client, world, alice, owner_db,
                                                           make_token):
    """ADR-102: top spenders, recent buyers and lapsed-valuable, from real Whop history."""
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    seed(owner_db, world, stu)
    bind_tenant(owner_db, world.tenant_a)
    upsert_member(owner_db, world.tenant_a, {"id": "mem_gone", "status": "canceled",
                                             "user": {"name": "Lee Ward"}})
    owner_db.flush()
    gone = owner_db.scalar(select(WhopMember).where(WhopMember.membership_id == "mem_gone",
                                                    WhopMember.tenant_id == world.tenant_a))
    gone.business_id = stu
    record_payment(owner_db, world.tenant_a, {
        "id": "pay_9", "status": "paid", "total": {"amount": "199.00"},
        "membership": {"id": "mem_gone"}, "product": {"title": "Inner Circle"},
        "paid_at": "2026-10-01T10:00:00Z"})
    owner_db.commit()
    r = client.get(f"/tenants/{world.tenant_a}/money/customers", headers=alice).json()
    assert (r["members"], r["paying"]) == (3, 2)
    assert [p["label"] for p in r["top"]] == ["Lee Ward", "Dana Ruiz"]
    assert r["top"][0]["spent_cents"] == 19900
    assert r["recent"][0]["label"] == "Dana Ruiz"
    assert [p["label"] for p in r["lapsed_valuable"]] == ["Lee Ward"]
    no = client.get(f"/tenants/{world.tenant_a}/money/customers",
                    headers=auth(make_token, world.carol))
    assert no.status_code == 403

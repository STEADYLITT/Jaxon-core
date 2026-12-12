"""ADR-228: a member's purchase history is newest first, whatever order Whop lists payments in.

Whop lists payments newest first, so a backfill used to put each older payment in front of
the newer ones. The history ended up oldest first, and "last bought" in the week plan and
contact drafts named the member's FIRST purchase. With more than 50 payments, the newest
ones were the ones dropped. These tests feed payments the way the real sync does."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from test_whop import courses_biz

from jackson_api import whop_sync
from jackson_api.db import bind_tenant
from jackson_api.models import WhopMember
from jackson_api.week_plan import _who_line, people
from jackson_api.whop_sync import HISTORY_CAP, record_payment, upsert_member

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _pay(pid: str, days_ago: int, dollars: str, product: str = "Trades Blueprint") -> dict:
    return {"id": pid, "status": "paid", "total": {"amount": dollars},
            "membership": {"id": "mem_dana"}, "product": {"title": product},
            "user": {"id": "user_1", "name": "Dana Ruiz"},
            "paid_at": (NOW - timedelta(days=days_ago)).isoformat()}


def _member(owner_db, world):
    return owner_db.scalar(select(WhopMember).where(WhopMember.membership_id == "mem_dana",
                                                    WhopMember.tenant_id == world.tenant_a))


def _setup(owner_db, world):
    stu = courses_biz(owner_db, world, name="Steady Trades University")
    bind_tenant(owner_db, world.tenant_a)
    upsert_member(owner_db, world.tenant_a, {
        "id": "mem_dana", "status": "active", "user_id": "user_1",
        "user": {"id": "user_1", "name": "Dana Ruiz"}})
    owner_db.flush()
    _member(owner_db, world).business_id = stu


def test_backfill_in_whops_order_keeps_newest_first(owner_db, world):
    _setup(owner_db, world)
    # Whop's order: newest first, exactly as the backfill reads them.
    for p in (_pay("pay_new", 1, "99.00", "Inner Circle"), _pay("pay_mid", 40, "49.00"),
              _pay("pay_old", 300, "19.00", "Starter Guide")):
        record_payment(owner_db, world.tenant_a, p)
    owner_db.commit()
    m = _member(owner_db, world)
    assert [p["payment_id"] for p in m.purchases] == ["pay_new", "pay_mid", "pay_old"]
    who = people(owner_db, world.tenant_a, ["mem_dana"])[0]
    line = _who_line(who)
    assert "last bought Inner Circle for $99.00" in line
    assert "Starter Guide" not in line


def test_a_live_sale_after_the_backfill_goes_first(owner_db, world):
    _setup(owner_db, world)
    for p in (_pay("pay_b", 10, "49.00"), _pay("pay_a", 20, "29.00")):
        record_payment(owner_db, world.tenant_a, p)
    record_payment(owner_db, world.tenant_a, _pay("pay_today", 0, "99.00"))  # the webhook
    owner_db.commit()
    assert [p["payment_id"] for p in _member(owner_db, world).purchases] == [
        "pay_today", "pay_b", "pay_a"]


def test_the_cap_keeps_the_newest_payments(owner_db, world):
    _setup(owner_db, world)
    n = HISTORY_CAP + 5
    for i in range(n):  # newest first, like Whop
        record_payment(owner_db, world.tenant_a, _pay(f"pay_{i:03d}", i, "10.00"))
    owner_db.commit()
    kept = [p["payment_id"] for p in _member(owner_db, world).purchases]
    assert len(kept) == HISTORY_CAP
    assert kept[0] == "pay_000" and kept[-1] == f"pay_{HISTORY_CAP - 1:03d}"
    # The daily full sync reads them all again: nothing changes, nothing churns.
    for i in range(n):
        assert record_payment(owner_db, world.tenant_a,
                              _pay(f"pay_{i:03d}", i, "10.00"))["sale"] is False
    assert [p["payment_id"] for p in _member(owner_db, world).purchases] == kept


def test_a_history_saved_oldest_first_is_repaired_by_the_next_sync(owner_db, world):
    """Rows the old code saved in the wrong order heal on the next full sync, no migration."""
    _setup(owner_db, world)
    m = _member(owner_db, world)
    m.purchases = [  # what the old backfill left behind
        {"payment_id": "pay_old", "product": "Starter Guide", "amount_cents": 1900,
         "currency": "usd", "at": (NOW - timedelta(days=300)).isoformat()},
        {"payment_id": "pay_new", "product": "Inner Circle", "amount_cents": 9900,
         "currency": "usd", "at": (NOW - timedelta(days=1)).isoformat()}]
    owner_db.commit()
    record_payment(owner_db, world.tenant_a, _pay("pay_new", 1, "99.00", "Inner Circle"))
    owner_db.commit()
    assert [p["payment_id"] for p in _member(owner_db, world).purchases] == [
        "pay_new", "pay_old"]


def test_a_payment_with_no_date_goes_last():
    items = [{"payment_id": "a", "at": None},
             {"payment_id": "b", "at": "2026-11-01T00:00:00Z"},
             {"payment_id": "c", "at": "2026-12-01T00:00:00+00:00"},
             {"payment_id": "d", "at": "not a date"}]
    assert [p["payment_id"] for p in whop_sync.newest_first(items)] == ["c", "b", "a", "d"]


class _Whop:
    """MOCK Whop API for the sync: 25 past paid payments, newest first like Whop."""

    def __init__(self, n: int):
        self.n = n

    def products(self):
        return [{"id": "prod_STU", "title": "Steady Trades University"}]

    def memberships(self):
        return [{"id": "mem_dana", "status": "active", "user_id": "user_1",
                 "product_id": "prod_STU", "user": {"id": "user_1", "name": "Dana Ruiz"}}]

    def payments(self, max_pages=None):
        return [_pay(f"pay_{i:03d}", i + 3, "10.00") for i in range(self.n)]


def test_a_full_sync_with_many_past_sales_does_not_crash(owner_db, world):
    """ADR-228: the 11th sale in one sync used to fail ("no unique or exclusion constraint
    matching the ON CONFLICT"): after 10 runs Postgres plans the insert generically, and a
    `source = $1` condition can't be matched to the index's `source = 'whop'`."""
    courses_biz(owner_db, world, name="Steady Trades University")
    bind_tenant(owner_db, world.tenant_a)
    out = whop_sync.sync(owner_db, world.tenant_a, _Whop(25))
    owner_db.commit()
    assert (out["payments_seen"], out["new_sales"]) == (25, 25)
    again = whop_sync.sync(owner_db, world.tenant_a, _Whop(25))  # the next daily sync
    owner_db.commit()
    assert again["new_sales"] == 0
    kept = [p["payment_id"] for p in _member(owner_db, world).purchases]
    assert kept[:2] == ["pay_000", "pay_001"] and len(kept) == 25

"""Whop records (ADR-041): memberships and sales exactly as Whop reports them.

- A paid payment becomes one `revenue_entries` row (kind actual, source whop, reference
  whop:<payment id>), recorded once even if the webhook and a sync both see it.
- Refunds become refund rows for the newly refunded amount only.
- A sale lands on a business through the checkout's metadata (Jackson's own checkout links
  carry the business id) or an owner-made product/plan link. Otherwise it is kept with no
  business, so it shows in totals but never on the wrong business.
Nothing is estimated or invented: no key, no rows.
"""

import os
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .connectors import whop as W
from .models import Business, RevenueEntry, WhopLink, WhopMember


def _period(ts) -> str:
    s = str(ts or "")
    return s[:7] if len(s) >= 7 and s[4] == "-" else datetime.now(UTC).strftime("%Y-%m")


def _id(obj: dict, key: str) -> str | None:
    """`product_id` or a nested `product: {id}` (Whop sends both shapes)."""
    v = obj.get(f"{key}_id")
    if not v and isinstance(obj.get(key), dict):
        v = obj[key].get("id")
    return str(v) if v else None


def _norm(s: str) -> str:
    import re

    return " ".join(re.findall(r"[a-z0-9]+", str(s or "").lower()))


def product_map(db: Session, tenant_id, products: list[dict]) -> dict[str, uuid.UUID]:
    """ADR-127: Whop product -> the business with the same name (either name contains the
    other, ignoring case and punctuation). Unmatched products keep no business: their sales
    count in totals, never on the wrong business."""
    rows = db.execute(select(Business.id, Business.name).where(
        Business.tenant_id == tenant_id, Business.status == "active")).all()
    out = {}
    for p in products:
        pid, title = str(p.get("id") or ""), _norm(p.get("title") or p.get("name") or "")
        if not pid or not title:
            continue
        for bid, name in rows:
            n = _norm(name)
            if n and (n in title or title in n):
                out[pid] = bid
                break
    return out


def business_for(db: Session, tenant_id, obj: dict,
                 products: dict | None = None) -> uuid.UUID | None:
    meta = obj.get("metadata") or {}
    raw = meta.get("jackson_business_id") if isinstance(meta, dict) else None
    if raw:
        try:
            bid = uuid.UUID(str(raw))
        except ValueError:
            bid = None
        if bid and db.scalar(select(Business.id).where(Business.id == bid,
                                                       Business.tenant_id == tenant_id)):
            return bid
    for col, val in ((WhopLink.variant_id, obj.get("variant_id") or _id(obj, "plan")),
                     (WhopLink.product_id, _id(obj, "product"))):
        if val:
            bid = db.scalar(select(WhopLink.business_id).where(
                WhopLink.tenant_id == tenant_id, col == str(val))
                .order_by(WhopLink.created_at.desc()).limit(1))
            if bid:
                return bid
    pid = _id(obj, "product")
    return (products or {}).get(pid) if pid else None


def _external(m: dict, platform: str) -> str | None:
    for a in m.get("external_accounts") or []:  # null in webhooks: keep what the sync saw
        if isinstance(a, dict) and a.get("platform") == platform and a.get("external_id"):
            return str(a["external_id"])[:64]
    return None


def _person(obj: dict) -> tuple[str | None, str | None]:
    """(name, username) exactly as Whop sent them; None when Whop didn't say."""
    u = obj.get("user") if isinstance(obj.get("user"), dict) else {}
    name = str(u.get("name") or "").strip()[:120] or None
    username = str(u.get("username") or "").strip()[:120] or None
    return name, username


def upsert_member(db: Session, tenant_id, m: dict, products: dict | None = None) -> bool:
    mid = str(m.get("id") or "")
    if not mid.startswith("mem_"):
        return False
    row = {"tenant_id": tenant_id, "membership_id": mid[:64],
           "business_id": business_for(db, tenant_id, m, products),
           "product_id": _id(m, "product"),
           "variant_id": m.get("variant_id") or _id(m, "plan"),
           "user_id": _id(m, "user"),
           "status": str(m.get("status") or "unknown")[:24],
           "discord_id": _external(m, "discord"), "telegram_id": _external(m, "telegram"),
           "period_end": str(m.get("current_period_end") or "")[:40] or None,
           "name": _person(m)[0], "username": _person(m)[1]}
    stmt = insert(WhopMember).values(id=uuid.uuid4(), **row)
    ex = stmt.excluded
    db.execute(stmt.on_conflict_do_update(
        constraint="uq_whop_member",
        set_={"status": ex.status, "product_id": ex.product_id, "variant_id": ex.variant_id,
              "user_id": func.coalesce(ex.user_id, WhopMember.user_id),
              "business_id": func.coalesce(ex.business_id, WhopMember.business_id),
              "discord_id": func.coalesce(ex.discord_id, WhopMember.discord_id),
              "name": func.coalesce(ex.name, WhopMember.name),
              "username": func.coalesce(ex.username, WhopMember.username),
              "telegram_id": func.coalesce(ex.telegram_id, WhopMember.telegram_id),
              "period_end": ex.period_end, "updated_at": func.now()}))
    return True


def _add(db: Session, tenant_id, business_id, kind: str, cents: int, currency: str,
         period: str, reference: str) -> bool:
    stmt = insert(RevenueEntry).values(
        id=uuid.uuid4(), tenant_id=tenant_id, business_id=business_id, kind=kind,
        amount_cents=cents, currency=currency, period=period, source="whop",
        reference=reference[:300]).on_conflict_do_nothing(
        index_elements=["tenant_id", "reference"], index_where=RevenueEntry.source == "whop"
    ).returning(RevenueEntry.id)
    return db.execute(stmt).scalar() is not None


def remember_purchase(db: Session, tenant_id, p: dict, cents: int, cur: str) -> bool:
    """ADR-098: a paid payment joins its member's purchase history (once per payment)."""
    mem = p.get("membership") if isinstance(p.get("membership"), dict) else {}
    mid = str(mem.get("id") or p.get("membership_id") or "")
    u = p.get("user") if isinstance(p.get("user"), dict) else {}
    uid = str(u.get("id") or p.get("user_id") or "")
    q = select(WhopMember).where(WhopMember.tenant_id == tenant_id)
    if mid.startswith("mem_"):
        q = q.where(WhopMember.membership_id == mid)
    elif uid:
        q = q.where(WhopMember.user_id == uid).order_by(WhopMember.updated_at.desc())
    else:
        return False
    row = db.scalars(q.limit(1)).first()
    if row is None:
        return False
    pid = str(p.get("id") or "")
    if any(x.get("payment_id") == pid for x in row.purchases or []):
        return False
    from .sales_loop import _product

    at = str(p.get("paid_at") or p.get("created_at") or "")[:40] or None
    row.purchases = ([{"payment_id": pid, "product": _product(p) or None,
                       "amount_cents": cents, "currency": cur, "at": at}]
                     + list(row.purchases or []))[:50]
    name, username = _person(p)
    row.name, row.username = row.name or name, row.username or username
    try:
        paid = datetime.fromisoformat(at.replace("Z", "+00:00")) if at else None
    except ValueError:
        paid = None
    if paid and (row.last_paid_at is None or paid > row.last_paid_at):
        row.last_paid_at = paid
    return True


def record_payment(db: Session, tenant_id, p: dict, products: dict | None = None) -> dict:
    """Returns what was newly recorded: {"sale": bool, "refund_cents": int}."""
    pid = str(p.get("id") or "")
    out = {"sale": False, "refund_cents": 0}
    if not pid or p.get("status") != "paid":
        return out
    total = W.money_cents(p.get("total"))
    cur = W.money_currency(p.get("total"), p.get("currency"))
    biz = business_for(db, tenant_id, p, products)
    period = _period(p.get("paid_at") or p.get("created_at"))
    if total > 0:
        out["sale"] = _add(db, tenant_id, biz, "actual", total, cur, period, f"whop:{pid}")
        remember_purchase(db, tenant_id, p, total, cur)
    refunded = W.money_cents(p.get("refunded_amount"))
    if refunded > 0:
        before = int(db.scalar(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0))
                               .where(RevenueEntry.tenant_id == tenant_id,
                                      RevenueEntry.source == "whop",
                                      RevenueEntry.kind == "refund",
                                      RevenueEntry.reference.like(f"whop:{pid}:refund:%")))
                     or 0)
        if refunded > before and _add(db, tenant_id, biz, "refund", refunded - before, cur,
                                      _period(p.get("refunded_at") or p.get("updated_at")),
                                      f"whop:{pid}:refund:{refunded}"):
            out["refund_cents"] = refunded - before
    return out


def sync(db: Session, tenant_id, api: W.Whop) -> dict:
    """Every membership and payment Whop lists for the company (up to 5,000 each, newest
    first): a full backfill the first time, then only new rows are added."""
    members = sales = refunds = payments = 0
    products = list(api.products())
    pmap = product_map(db, tenant_id, products)
    for m in api.memberships():
        members += upsert_member(db, tenant_id, m, pmap)
    for p in api.payments():
        payments += 1
        r = record_payment(db, tenant_id, p, pmap)
        sales += r["sale"]
        refunds += r["refund_cents"]
    names = {str(p.get("id")): str(p.get("title") or p.get("name") or "") for p in products}
    return {"company_id": W.company_id(), "products": len(products),
            "matched": {names.get(k, k): str(v) for k, v in pmap.items()},
            "members_seen": members, "payments_seen": payments, "new_sales": sales,
            "new_refund_cents": refunds}


def sync_handler(ctx):
    """Worker task `whop_sync`: pull memberships and payments from Whop."""
    from .worker import TaskResult

    api = W.client()  # NonRetryableError with the variable name when not connected
    with ctx.db_session() as db:
        out = sync(db, ctx.tenant_id, api)
        db.commit()
    access = None
    with ctx.db_session() as db:
        access = int(db.scalar(select(func.count()).select_from(WhopMember).where(
            WhopMember.tenant_id == ctx.tenant_id, WhopMember.status.in_(W.ACCESS))) or 0)
        db.rollback()
    out["members_with_access"] = access
    out["summary"] = (f"Whop sync ({out['company_id']}): {out['members_seen']} memberships, "
                      f"{out['payments_seen']} payments read, {out['new_sales']} new sales, "
                      f"{access} members with access")
    from .connectors import community as K
    follow = ([("community_sync", "Sync Discord/Telegram access from Whop")]
              if K.discord_configured() or K.telegram_configured() else [])
    if (ctx.input or {}).get("daily"):  # ADR-127: keep it current every day
        from .ideas import next_morning

        follow.append(("whop_sync", "Daily Whop sync", {"daily": True},
                       {"next_attempt_at": next_morning(11)}))
    return TaskResult(output=out, follow_ups=follow)


def ensure(session, tenant_id, user_id, env=os.environ) -> list[str]:
    """ADR-127, on deploy: a full Whop sync now (the backfill of past members and payments)
    and the daily sync, when WHOP_API_KEY is set and none is already queued or running."""
    from .db import bind_tenant
    from .models import Task
    from .runs import create_run

    if not env.get("WHOP_API_KEY"):
        return []
    bind_tenant(session, tenant_id)
    open_ = session.scalar(select(Task.id).where(
        Task.tenant_id == tenant_id, Task.kind == "whop_sync",
        Task.status.in_(("queued", "running", "waiting_approval"))).limit(1))
    if open_ is not None:
        return []
    create_run(session, tenant_id, user_id, {
        "type": "REPORT", "objective": "Whop sync: backfill members and past sales, then daily",
        "idempotency_key": f"whop-sync-auto-{uuid.uuid4().hex}"},
        first_task={"kind": "whop_sync", "title": "Sync members and sales from Whop",
                    "tool_scope": [], "input": {"daily": True}})
    session.commit()
    return ["Whop: backfill sync queued (then daily)"]

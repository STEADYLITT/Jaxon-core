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
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select, text, update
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
        # ADR-229: the same fixed text as the index's own condition. A bound `source = $1`
        # stops matching the partial index once Postgres plans the insert generically
        # (after 10 runs on one connection), and the 11th sale of a sync crashed.
        index_elements=["tenant_id", "reference"], index_where=text("source = 'whop'")
    ).returning(RevenueEntry.id)
    return db.execute(stmt).scalar() is not None


HISTORY_CAP = 50  # payments kept per member, newest first


def _when(entry: dict) -> datetime | None:
    s = str(entry.get("at") or "")
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def newest_first(items: list[dict]) -> list[dict]:
    """ADR-229: a purchase history in date order, newest first; entries with no readable
    date go last, in the order they were in. Whop lists payments newest first, so adding
    each one to the front (the old way) left a backfilled history oldest first."""
    dated = [x for x in items if _when(x) is not None]
    undated = [x for x in items if _when(x) is None]
    return sorted(dated, key=_when, reverse=True) + undated


def remember_purchase(db: Session, tenant_id, p: dict, cents: int, cur: str) -> bool:
    """ADR-098: a paid payment joins its member's purchase history (once per payment).
    ADR-229: the history is kept newest first, capped at the newest HISTORY_CAP. A history
    an older version saved in the wrong order is put right the next time a sync touches it."""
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
    saved = list(row.purchases or [])
    if any(x.get("payment_id") == pid for x in saved):
        ordered = newest_first(saved)[:HISTORY_CAP]
        if ordered != saved:  # saved oldest first by an older version: repair it
            row.purchases = ordered
        return False
    from .sales_loop import _product

    at = str(p.get("paid_at") or p.get("created_at") or "")[:40] or None
    entry = {"payment_id": pid, "product": _product(p) or None,
             "amount_cents": cents, "currency": cur, "at": at}
    ordered = newest_first([entry, *saved])[:HISTORY_CAP]
    if not any(x.get("payment_id") == pid for x in ordered):
        if ordered != saved:  # older than all the kept ones: only the repair, if any
            row.purchases = ordered
        return False
    row.purchases = ordered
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


# ADR-155: with no webhook secret, Whop can't tell Jackson about a sale, so Jackson asks
# Whop itself every 15 minutes. With the secret set, the webhook is instant and the sync
# goes back to once a day (a safety net). Either way a sale is counted once (whop:<id>).
POLL_MINUTES = 15
FRESH = timedelta(hours=48)  # a sale newer than this lights up the City like the webhook


def mode(env=os.environ) -> str:
    """off: no WHOP_API_KEY. poll: key but no webhook secret. webhook: both set."""
    if not env.get("WHOP_API_KEY"):
        return "off"
    return "webhook" if env.get("WHOP_WEBHOOK_SECRET") else "poll"


def next_run(env=os.environ, now: datetime | None = None) -> datetime:
    from .ideas import next_morning

    now = now or datetime.now(UTC)
    return now + timedelta(minutes=POLL_MINUTES) if mode(env) == "poll" else next_morning(
        11, now)


def _paid_at(p: dict) -> datetime | None:
    s = str(p.get("paid_at") or p.get("created_at") or "")
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def announce(db: Session, tenant_id, p: dict, products: dict | None = None) -> list[tuple]:
    """A sale the sync found for the first time, if it is recent: the same live event as
    the webhook, so Home and the City light up either way. Returns the sales-loop jobs
    (receipt check, thank-you and welcome drafts) for the worker to queue as follow-ups."""
    from . import sales_loop
    from .city import sale

    at = _paid_at(p)
    if at is None or datetime.now(UTC) - at > FRESH:
        return []  # an old sale from the backfill: counted, but no fireworks
    biz = business_for(db, tenant_id, p, products)
    sale(db, tenant_id, from_=("ceo", "steady"), payload={
        "amount_cents": W.money_cents(p.get("total")), "source": "whop",
        "reference": f"whop:{p.get('id')}"[:300], "business_id": str(biz) if biz else None,
        "found_by": "sync"})
    return sales_loop.jobs("payment", p, biz)


def sync(db: Session, tenant_id, api: W.Whop, quick: bool = False) -> dict:
    """Every membership and payment Whop lists for the company (up to 5,000 each, newest
    first): a full backfill the first time, then only new rows are added. `quick` (the
    15-minute check) reads only the newest 100 payments and skips memberships."""
    members = sales = refunds = payments = 0
    follow: list[tuple] = []
    products = list(api.products())
    pmap = product_map(db, tenant_id, products)
    if not quick:
        for m in api.memberships():
            members += upsert_member(db, tenant_id, m, pmap)
    for p in api.payments(max_pages=1 if quick else None):
        payments += 1
        r = record_payment(db, tenant_id, p, pmap)
        sales += r["sale"]
        refunds += r["refund_cents"]
        if r["sale"]:
            follow += announce(db, tenant_id, p, pmap)
    names = {str(p.get("id")): str(p.get("title") or p.get("name") or "") for p in products}
    return {"company_id": W.company_id(), "products": len(products),
            "matched": {names.get(k, k): str(v) for k, v in pmap.items()},
            "members_seen": members, "payments_seen": payments, "new_sales": sales,
            "new_refund_cents": refunds, "quick": quick, "_follow": follow}


def sync_handler(ctx):
    """Worker task `whop_sync`: pull memberships and payments from Whop."""
    from .worker import TaskResult

    api = W.client()  # NonRetryableError with the variable name when not connected
    inp = ctx.input or {}
    now = datetime.now(UTC)
    try:
        full_at = datetime.fromisoformat(str(inp.get("full_at")))
    except ValueError:
        full_at = None
    quick = bool(inp.get("quick")) and full_at is not None and now - full_at < timedelta(
        hours=23)  # a full sync (members too) at least once a day
    try:
        with ctx.db_session() as db:
            out = sync(db, ctx.tenant_id, api, quick=quick)
            db.commit()
    except (httpx.TransportError, httpx.HTTPStatusError) as e:  # timeout, dropped link, 5xx
        if not inp.get("daily"):
            raise
        # The 15-minute (or daily) chain must outlive one slow answer from Whop: a failed
        # task used to end it, so sales stopped being checked until the next deploy.
        err = f"{type(e).__name__}: {e}"[:200]
        return TaskResult(output={"checked": False, "error": err,
                                  "summary": f"Whop didn't answer ({err}); next try queued"},
                          follow_ups=[_again(inp, now, quick, full_at)])
    loop = out.pop("_follow", [])
    access = None
    with ctx.db_session() as db:
        access = int(db.scalar(select(func.count()).select_from(WhopMember).where(
            WhopMember.tenant_id == ctx.tenant_id, WhopMember.status.in_(W.ACCESS))) or 0)
        db.rollback()
    out["members_with_access"] = access
    out["summary"] = (
        f"Whop sales check ({out['company_id']}): {out['payments_seen']} newest payments "
        f"read, {out['new_sales']} new sales" if quick else
        f"Whop sync ({out['company_id']}): {out['members_seen']} memberships, "
        f"{out['payments_seen']} payments read, {out['new_sales']} new sales, "
        f"{access} members with access")
    from .connectors import community as K
    follow = ([("community_sync", "Sync Discord/Telegram access from Whop")]
              if (K.discord_configured() or K.telegram_configured()) and not quick else [])
    follow += loop  # a fresh sale: receipt check + thank-you + welcome drafts (ADR-155)
    if inp.get("daily"):  # ADR-127 daily; ADR-155 every 15 min while the webhook is unset
        follow.append(_again(inp, now, quick, now if not quick else full_at))
    return TaskResult(output=out, follow_ups=follow)


def _again(inp: dict, now: datetime, quick: bool, full_at: datetime | None) -> tuple:
    """The next check in the chain (every 15 min while the webhook is unset, else daily).
    `full_at` None (no full sync yet) makes the next one a full sync."""
    poll = mode() == "poll"
    return ("whop_sync", "Whop sales check (every 15 min until the webhook is set)"
            if poll else "Daily Whop sync",
            {"daily": True, "quick": poll and full_at is not None,
             "full_at": full_at.isoformat() if full_at else None},
            {"next_attempt_at": next_run(now=now)})


def ensure(session, tenant_id, user_id, env=os.environ) -> list[str]:
    """ADR-127, on deploy: a full Whop sync now (the backfill of past members and payments)
    and the daily sync, when WHOP_API_KEY is set and none is already queued or running."""
    from .db import bind_tenant
    from .models import Task
    from .runs import create_run

    if not env.get("WHOP_API_KEY"):
        return []
    bind_tenant(session, tenant_id)
    if mode(env) == "poll":  # ADR-155: a daily sync queued for tomorrow moves up to now
        session.execute(update(Task).where(
            Task.tenant_id == tenant_id, Task.kind == "whop_sync", Task.status == "queued",
            Task.next_attempt_at > datetime.now(UTC) + timedelta(minutes=POLL_MINUTES))
            .values(next_attempt_at=datetime.now(UTC)))
        session.commit()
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


def _err(row) -> str | None:
    """A check that ran but couldn't reach Whop (kept the chain going) still reads failed."""
    return ((row.output or {}).get("error") or None) if row.status == "succeeded" else None


def status(db: Session, tenant_id, env=os.environ) -> dict:
    """ADR-155: how sales reach Jackson right now, in plain words, with the last check."""
    from .models import Task

    m = mode(env)
    last = db.execute(select(Task.finished_at, Task.status, Task.error, Task.output).where(
        Task.tenant_id == tenant_id, Task.kind == "whop_sync",
        Task.status.in_(("succeeded", "failed"))).order_by(
        Task.finished_at.desc().nulls_last()).limit(1)).first()
    nxt = db.scalar(select(Task.next_attempt_at).where(
        Task.tenant_id == tenant_id, Task.kind == "whop_sync", Task.status == "queued")
        .order_by(Task.next_attempt_at).limit(1))
    words = {"off": "Whop isn't connected (WHOP_API_KEY isn't set), so Jackson can't see "
                    "sales yet.",
             "poll": f"Sales are checked every {POLL_MINUTES} min until the webhook is set.",
             "webhook": "Sales arrive instantly through the Whop webhook (and a daily check)."}
    return {"mode": m, "words": words[m], "every_minutes": POLL_MINUTES if m == "poll" else None,
            "last_at": last.finished_at.isoformat() if last and last.finished_at else None,
            "last_ok": (last.status == "succeeded" and not _err(last)) if last else None,
            "last_error": ((last.error or "")[:200] if last.status == "failed" else _err(last))
            if last else None,
            "next_at": nxt.isoformat() if nxt else None}

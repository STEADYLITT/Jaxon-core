"""The weekly review (ADR-153): what Jackson tried, what sold, what to stop. The stop rule
is enforced, not just shown.

Each "try" is a Reality test: Steady Trades University on Whop (Track A) and every
Track B business Jackson picked. Each one's numbers are counted from real rows (posts
really posted, verified sales and $ in from Whop/Shopify/Stripe revenue rows, real $ out).
A TEST sale (ADR-152) is never a revenue row, so it never counts.

The stop rule (reality.STOP) for a Track B test: no real sale after 14 days, or real spend
reaching the $20 cap first. When it fires, Jackson enforces what he can on his own, and all
of it only stops things:
  - the test is marked stopped (Business.status = "stopped"),
  - its posts that haven't gone out are held (back to draft) and their queued posting
    jobs are canceled, and posting is refused for a stopped test from then on,
  - the next Reality test start picks the next idea, never a stopped one.
What only Steady can do (unpublish a Shopify product he published, take a page down) is
listed for him. Nothing is published, sent or charged by this module.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

STOPPED = "stopped"
WEEK = timedelta(days=7)
HOLD_STATUSES = ("in_review", "approved", "scheduled")


def stopped_reason(db, business_id) -> str | None:
    """Why posting is refused for this business (None when it isn't stopped)."""
    from .models import Business

    if business_id is None:
        return None
    b = db.get(Business, business_id)
    if b is None or b.status != STOPPED:
        return None
    return (f"'{b.name}' was stopped by its stop rule (no real sale in 14 days, or the $20 "
            "cap reached), so nothing more is posted for it")


def _verdict(sales: int, day: int, cents_out: int, status: str, track_b: bool) -> dict:
    from .reality import CAP_CENTS, DAYS

    if sales:
        return {"key": "keep", "words": f"It sold ({sales} real sale(s)): keep going."}
    if status == STOPPED:
        return {"key": "stopped", "words": "Stopped by the stop rule."}
    if not track_b:
        return {"key": "running", "words": "No real sale yet. STU keeps running (the stop "
                                           "rule is for new ideas)."}
    if day > DAYS:
        return {"key": "stop", "words": f"No real sale after {DAYS} days: stop."}
    if cents_out >= CAP_CENTS:
        return {"key": "stop", "words": f"Real spend reached the ${CAP_CENTS / 100:.0f} cap "
                                        "with no sale: stop."}
    return {"key": "running", "words": f"Day {day} of {DAYS}, ${cents_out / 100:.2f} of "
                                       f"${CAP_CENTS / 100:.0f} used, no sale yet."}


def tries(db, tenant_id, now: datetime | None = None) -> list[dict]:
    from .models import Business
    from .reality import _money_in, _money_out, _posts, stu

    now = now or datetime.now(UTC)
    out = []
    s = stu(db, tenant_id)
    rows = ([(s, False)] if s is not None else []) + [
        (b, True) for b in db.scalars(select(Business).where(
            Business.tenant_id == tenant_id, Business.source_system == "reality_test")
            .order_by(Business.created_at.desc()).limit(20))]
    from .models import WorkflowRun

    for b, track_b in rows:
        # the same window as Home's Reality card: sales since this test started
        since = b.created_at if track_b else db.scalar(select(WorkflowRun.created_at).where(
            WorkflowRun.tenant_id == tenant_id,
            WorkflowRun.idempotency_key == f"reality-a-{b.id}"))
        sales, cents_in = _money_in(db, tenant_id, b.id, since)
        week_sales, week_in = _money_in(db, tenant_id, b.id, now - WEEK)
        out_c = _money_out(db, tenant_id, b.id)
        day = (now - b.created_at).days + 1 if b.created_at else 1
        posted = _posts(db, tenant_id, b.id)["posted"]
        out.append({"business_id": str(b.id), "name": b.name,
                    "kind": "Track B test" if track_b else "STU on Whop",
                    "day": day, "status": b.status, "posted": posted,
                    "sales": sales, "cents_in": cents_in,
                    "week_sales": week_sales, "week_cents_in": week_in,
                    "cents_out": out_c,
                    "verdict": _verdict(sales, day, out_c, b.status, track_b)})
    return out


def sold(db, tenant_id, now: datetime | None = None) -> dict:
    """Real sales in the last 7 days, all businesses (verified sources only)."""
    from .models import Business, RevenueEntry

    now = now or datetime.now(UTC)
    rows = db.execute(select(Business.name, func.count(),
                             func.coalesce(func.sum(RevenueEntry.amount_cents), 0))
                      .join(Business, Business.id == RevenueEntry.business_id, isouter=True)
                      .where(RevenueEntry.tenant_id == tenant_id,
                             RevenueEntry.kind == "actual",
                             RevenueEntry.source.in_(("whop", "shopify", "stripe")),
                             RevenueEntry.reference != "",
                             RevenueEntry.created_at >= now - WEEK)
                      .group_by(Business.name).order_by(func.count().desc())).all()
    items = [{"name": n or "Not tied to a company", "sales": int(k), "cents": int(c)}
             for n, k, c in rows]
    return {"items": items, "sales": sum(i["sales"] for i in items),
            "cents": sum(i["cents"] for i in items)}


def enforce(db, tenant_id, user_id=None, now: datetime | None = None) -> list[dict]:
    """Apply the stop rule to every Track B test it fires for (idempotent). Only stops
    things. Returns what was stopped; the caller commits."""
    from .models import Business

    done = []
    for t in tries(db, tenant_id, now):
        if t["verdict"]["key"] != "stop":
            continue
        b = db.get(Business, t["business_id"])
        done.append(stop_test(db, tenant_id, b, t["verdict"]["words"], user_id))
    return done


def stop_test(db, tenant_id, b, why: str, user_id=None, held_by: str = "stop rule") -> dict:
    """Stop one Track B test: mark it stopped, hold its unposted posts, cancel their
    posting jobs, audit it and tell the City. Only stops things; the caller commits."""
    from .city import emit
    from .governance import audit
    from .models import ContentItem, Task

    b.status = STOPPED
    held = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
        ContentItem.status.in_(HOLD_STATUSES))).all()
    ids = [str(c.id) for c in held]
    for c in held:
        c.status = "draft"
        c.review = {**(c.review or {}), "held": held_by}
    canceled = 0
    if ids:
        for task in db.scalars(select(Task).where(
                Task.tenant_id == tenant_id, Task.kind == "content_publish",
                Task.status.in_(("queued", "waiting_approval")))).all():
            if str((task.input or {}).get("content_id")) in ids:
                task.status = "canceled"
                canceled += 1
    audit(db, tenant_id, user_id, "review.stop_rule", "Business", b.id,
          reason=why, posts_held=len(ids), jobs_canceled=canceled)
    emit(db, tenant_id, "test.stopped", from_=("ceo", "steady"), payload={
        "name": b.name, "business_id": str(b.id), "reason": why, "posts_held": len(ids)})
    return {"name": b.name, "reason": why, "posts_held": len(ids), "jobs_canceled": canceled}


def review(db, tenant_id, now: datetime | None = None) -> dict:
    """Read only: the week in three lists, plus what Steady can do."""
    now = now or datetime.now(UTC)
    ts = tries(db, tenant_id, now)
    s = sold(db, tenant_id, now)
    stop = [t for t in ts if t["verdict"]["key"] in ("stop", "stopped")]
    todo = []
    for t in stop:
        todo.append(f"{t['name']}: if you published its Shopify product, set it back to "
                    "draft in Shopify. Jackson has already held its posts.")
    if stop and not any(t["verdict"]["key"] == "running" and t["kind"] == "Track B test"
                        for t in ts):
        todo.append("Press \"Start the reality test\" on Home: Jackson picks the next idea "
                    "(never a stopped one).")
    return {"from": (now - WEEK).isoformat(), "to": now.isoformat(),
            "tried": ts, "sold": s, "stop": stop, "todo": todo,
            "headline": (f"This week: {len(ts)} test(s), {s['sales']} real sale(s) "
                         f"(${s['cents'] / 100:,.2f}), {len(stop)} stopped.") if ts else
            "No tests yet: press \"Start the reality test\" on Home."}

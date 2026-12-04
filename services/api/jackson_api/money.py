"""The daily Money page and the weekend post drafts (ADR-088).

Built only from real Whop rows (RevenueEntry source "whop", WhopMember): sales today and in
each of the last 7 days, revenue, members (active, lapsed, new this week), the codes Steady
is running and when they end, and what to do next (rules over those numbers, no guesses).
How often each code was used is "not read" (Jackson doesn't read Whop promo codes yet).

The post drafts: one per day for the next three days, written from the same facts, each
its own run so all three wait in Approvals side by side. Approving records the draft only;
nothing is posted from here.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from .models import Business, RevenueEntry, WhopMember
from .offer_push import ACTIVE, facts

STU_NAMES = ("steady trades university", "stu")


def default_business(db, tenant_id):
    """Steady Trades University when it exists, else the first courses business."""
    rows = db.execute(select(Business.id, Business.name, Business.line).where(
        Business.tenant_id == tenant_id, Business.status == "active")
        .order_by(Business.created_at)).all()
    for bid, name, _ in rows:
        if (name or "").strip().lower() in STU_NAMES:
            return bid
    for bid, _, line in rows:
        if line == "courses":
            return bid
    return rows[0][0] if rows else None


def page(db, tenant_id, business_id, codes: list[str], ends_at: datetime | None) -> dict:
    now = datetime.now(UTC)
    today = now.date()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    q = select(func.date(RevenueEntry.created_at), func.count(),
               func.coalesce(func.sum(RevenueEntry.amount_cents), 0)).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop",
        RevenueEntry.kind == "actual",
        RevenueEntry.created_at >= datetime.combine(days[0], datetime.min.time(), UTC))
    if business_id:
        q = q.where(RevenueEntry.business_id == business_id)
    by_day = {d: (int(n), int(c)) for d, n, c in db.execute(q.group_by(
        func.date(RevenueEntry.created_at))).all()}
    week = [{"date": d.isoformat(), "sales": by_day.get(d, (0, 0))[0],
             "revenue_cents": by_day.get(d, (0, 0))[1]} for d in days]
    mq = select(func.count()).select_from(WhopMember).where(
        WhopMember.tenant_id == tenant_id, WhopMember.status.in_(ACTIVE),
        WhopMember.created_at >= now - timedelta(days=7))
    if business_id:
        mq = mq.where(WhopMember.business_id == business_id)
    new_7d = int(db.scalar(mq) or 0)
    f = facts(db, tenant_id, business_id)
    name = db.scalar(select(Business.name).where(Business.id == business_id)) \
        if business_id else None
    left = (ends_at - now) if ends_at else None
    code_state = ("no codes set" if not codes else "ended" if left and left.total_seconds() <= 0
                  else _left(left)
                  if left else "no end date")
    return {"business": name, "business_id": str(business_id) if business_id else None,
            "date": today.isoformat(), "today": week[-1], "week": week,
            "sales_7d": sum(d["sales"] for d in week),
            "revenue_7d_cents": sum(d["revenue_cents"] for d in week),
            "members": {"active": f["members_active"], "lapsed": f["members_lapsed"],
                        "new_7d": new_7d},
            "codes": {"names": codes, "ends_at": ends_at.isoformat() if ends_at else None,
                      "state": code_state, "uses": None,
                      "uses_note": f["code_uses_note"]},
            "facts": f, "next": next_steps(f, week, codes, left)}


def _left(left: timedelta) -> str:
    d, h = max(0, left.days), int(left.seconds // 3600)
    days = f"{d} day{'s' if d != 1 else ''} " if d else ""
    return f"{days}{h} hour{'s' if h != 1 else ''} left"


def next_steps(f: dict, week: list[dict], codes: list[str], left) -> list[str]:
    """What to do next: plain rules over the real numbers (no forecasts)."""
    out = []
    live = bool(codes) and left is not None and left.total_seconds() > 0
    if live and left.total_seconds() <= 36 * 3600:
        out.append(f"{' + '.join(codes)} end within 36 hours: approve today's post draft")
    if live and f["members_lapsed"]:
        out.append(f"{f['members_lapsed']} lapsed members: approve the comeback email draft "
                   "(Draft offer push) so they hear about the codes")
    if week[-1]["sales"] == 0 and sum(d["sales"] for d in week[:-1]) > 0:
        out.append("No sales yet today (there were sales earlier this week): check the "
                   "checkout link still works")
    if not any(d["sales"] for d in week):
        out.append("No Whop sales in 7 days: check Whop is connected (WHOP_API_KEY) and the "
                   "sales loop secret (WHOP_WEBHOOK_SECRET)")
    if f["members_active"] and live:
        out.append(f"{f['members_active']} active members: approve the 'gift for a friend' "
                   "email draft")
    return out or ["Nothing urgent: numbers are steady"]


DAY_POSTS = ("countdown", "last_day", "after")


def post_text(kind: str, brand: str, codes: list[str], ends: date, f: dict) -> str:
    code = " / ".join(codes)
    if kind == "countdown":
        return (f"{code} ends {ends:%b %d}. If you've been thinking about joining {brand}, "
                "this is the week to do it. Questions? Ask here and a person will answer.")
    if kind == "last_day":
        return (f"Last day for {code}: it ends tonight ({ends:%b %d}). Join {brand} on "
                "Whop before it closes.")
    return (f"Thank you to everyone who joined {brand} this weekend. The codes have ended; "
            "new members, welcome! Your first step is pinned in the community.")


def start_posts(db, tenant_id, user_id, business_id, codes: list[str],
                ends_at: datetime) -> list[uuid.UUID]:
    from .runs import create_run

    start = datetime.now(UTC).date()
    ids = []
    for i, kind in enumerate(DAY_POSTS):
        day = start + timedelta(days=i)
        run, _ = create_run(db, tenant_id, user_id, {
            "type": "REPORT", "objective": f"Weekend post for {day:%a %b %d}",
            "idempotency_key": f"money-post-{business_id}-{day.isoformat()}-{kind}"},
            first_task={"kind": "day_post", "title": f"Draft the {day:%a %b %d} post"[:200],
                        "tool_scope": [], "input": {
                            "post": kind, "day": day.isoformat(), "codes": codes,
                            "ends_at": ends_at.isoformat(),
                            "business_id": str(business_id) if business_id else None}})
        ids.append(run.id)
    return ids


def post_handler(ctx):
    """CMO · Publisher (drafts): one dated post, asked of Steady; never posted from here."""
    from .policy import Action, Category
    from .worker import TaskResult

    inp = ctx.input or {}
    bid = uuid.UUID(inp["business_id"]) if inp.get("business_id") else None
    ends = datetime.fromisoformat(inp["ends_at"])
    with ctx.db_session() as db:
        f = facts(db, ctx.tenant_id, bid)
        brand = (db.scalar(select(Business.name).where(Business.id == bid)) if bid else None) \
            or "Steady's community"
        db.rollback()
    from . import house_rules as H
    from .drafting import label, write

    kind, day = inp["post"], date.fromisoformat(inp["day"])
    codes = list(inp["codes"])
    base = post_text(kind, brand, codes, ends.date(), f)
    d = write(ctx, f"day_post:{kind}", purpose=f"a {kind.replace('_', ' ')} social post for "
              f"{day:%a %b %d}", template=base, limit=500,
              facts={"brand": brand, "codes": codes, "codes_end": f"{ends.date():%b %d}",
                     "real_whop": {k: f[k] for k in ("sales_90d", "members_active",
                                                     "members_lapsed")}},
              must_keep=[brand] + ([] if kind == "after" else codes),
              voice=H.VOICE if H.is_trading(brand) else "",
              tail=H.DISCLAIMER if H.is_trading(brand) and kind != "after" else "")
    text = d["text"]
    from .drafting import ab_text

    ctx.authorize(Action(Category.PUBLIC_POST,
                         f"post for {day:%a %b %d} ({kind.replace('_', ' ')}) for {brand}\n\n"
                         f"{text}{ab_text(d)}\n\n---\nReal Whop numbers: {f['sales_90d']} "
                         f"sales in 90 days, "
                         f"{f['members_active']} active and {f['members_lapsed']} lapsed "
                         f"members. Code uses: {f['code_uses_note']}.\n{label(d)}",
                         channel="social", target="weekend_posts", always_ask=True))
    # ADR-125: the approved text becomes a real post item, so it can actually go out. It
    # waits "in review" until Steady presses Post (the worker can never approve or post).
    from .models import ContentItem

    channel = inp.get("channel") or "instagram"
    with ctx.db_session() as db:
        c = ContentItem(tenant_id=ctx.tenant_id, business_id=bid, run_id=ctx.run_id,
                        channel=channel, kind="post",
                        title=f"{brand}: {day:%a %b %d} ({kind.replace('_', ' ')})"[:300],
                        body=text, hashtags=[], assets=[], status="in_review",
                        review={"text_approved_in_approvals": True},
                        ab={"chosen": "A", "a": {"angle": d.get("angle") or "version A"},
                            "b": {"angle": d.get("angle_b"), "body": d["variant_b"]}}
                        if d.get("variant_b") else None)  # ADR-147
        db.add(c)
        db.commit()
        cid = str(c.id)
    return TaskResult({"approved": True, "posted": False, "day": day.isoformat(),
                       "post": kind, "text": text, "written_by": d["by"], "content_id": cid,
                       "channel": channel,
                       "reason": "approved as a draft: it is NOT posted until you press Post"})

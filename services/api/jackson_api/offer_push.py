"""Revenue push for limited-time Whop codes (ADR-080). Jackson drafts, never sends.

Steady names the codes and when they end (e.g. BLACKFRIDAY and REPLAY1, ending Dec 1).
Jackson builds the plan only from real rows Whop already gave us:
- payments: RevenueEntry rows with source "whop" (sales, refunds, last 30 / 90 days);
- past buyers: WhopMember rows, split into active members and lapsed ones (cancelled,
  expired or past their period), who are the people a comeback code is for.
How many times each code has been used is NOT read: Jackson doesn't read Whop promo codes
yet, so the plan says "not read" instead of guessing.

Three drafts, each its own small run so they wait in Approvals side by side:
- `lapsed_email`: a comeback email for lapsed buyers;
- `active_email`: a thank-you + offer email for active members;
- `community_post`: an announcement for the brand's own community.
Each asks Steady with the full text (always_ask). His yes records the decision only:
Whop doesn't give us members' emails, so nothing is sent from here (the task says so).
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from .models import Business, RevenueEntry, WhopMember

DRAFTS = ("lapsed_email", "active_email", "community_post")
ACTIVE = ("active", "trialing", "completed")


def facts(db, tenant_id, business_id=None) -> dict:
    """Every number in the plan, from real rows only."""
    now = datetime.now(UTC)

    def rev(kind: str, days: int) -> tuple[int, int]:
        q = select(func.count(), func.coalesce(func.sum(RevenueEntry.amount_cents), 0)).where(
            RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop",
            RevenueEntry.kind == kind, RevenueEntry.created_at >= now - timedelta(days=days))
        if business_id:
            q = q.where(RevenueEntry.business_id == business_id)
        n, c = db.execute(q).one()
        return int(n), int(c)

    mq = select(WhopMember.status, func.count()).where(WhopMember.tenant_id == tenant_id)
    if business_id:
        mq = mq.where(WhopMember.business_id == business_id)
    by_status = dict(db.execute(mq.group_by(WhopMember.status)).all())
    active = sum(n for s, n in by_status.items() if s in ACTIVE)
    lapsed = sum(n for s, n in by_status.items() if s not in ACTIVE)
    s30, s90, r90 = rev("actual", 30), rev("actual", 90), rev("refund", 90)
    return {"sales_30d": s30[0], "revenue_30d_cents": s30[1], "sales_90d": s90[0],
            "revenue_90d_cents": s90[1], "refunds_90d_cents": r90[1],
            "avg_sale_cents": (s90[1] // s90[0]) if s90[0] else None,
            "members_active": active, "members_lapsed": lapsed,
            "past_buyers": active + lapsed,
            "code_uses": None,
            "code_uses_note": "not read: Jackson doesn't read Whop promo codes yet"}


def _money(c) -> str:
    return "—" if c is None else f"${c / 100:,.2f}"


def _left(ends_at: datetime) -> str:
    d = ends_at - datetime.now(UTC)
    if d.total_seconds() <= 0:
        return "already ended"
    h = int(d.total_seconds() // 3600)
    return f"{h // 24} days {h % 24} hours left" if h >= 24 else f"{h} hours left"


def draft(kind: str, brand: str, codes: list[str], ends: str, f: dict) -> tuple[str, str, int]:
    """(subject, text, audience size). Text uses only the real facts above."""
    code = " / ".join(codes)
    plural, verb = ("the codes", "work") if len(codes) > 1 else ("the code", "works")
    if kind == "lapsed_email":
        return (f"Come back to {brand}: {code} ends {ends}",
                f"Hi,\n\nYou were part of {brand} before. Until {ends}, {plural} {code} "
                f"{verb} on Whop if you'd like to come back.\n\n"
                "If now isn't the right time, no problem: reply STOP and we won't email "
                "about it again.", f["members_lapsed"])
    if kind == "active_email":
        return (f"Thank you, and a gift for a friend: {code} until {ends}",
                f"Hi,\n\nThank you for being a member of {brand}. If a friend has been "
                f"thinking about joining, {code} works on Whop until {ends}.\n\n"
                "Reply STOP to stop these emails.", f["members_active"])
    return (f"{code} ends {ends}",
            f"{code} on Whop until {ends}. If you've been waiting to join {brand}, this is "
            "the week. Questions? Ask here and a person will answer.",
            f["members_active"])


def plan_text(brand: str, codes: list[str], ends_at: datetime, f: dict) -> str:
    return "\n".join([
        f"Offer push: {' + '.join(codes)} for {brand}, ending {ends_at:%b %d %H:%M} UTC "
        f"({_left(ends_at)}).",
        f"Real Whop numbers: {f['sales_30d']} sales / {_money(f['revenue_30d_cents'])} in 30 "
        f"days; {f['sales_90d']} sales / {_money(f['revenue_90d_cents'])} in 90 days "
        f"(refunds {_money(f['refunds_90d_cents'])}); average sale {_money(f['avg_sale_cents'])}.",
        f"Past buyers: {f['members_active']} active, {f['members_lapsed']} lapsed.",
        f"Code uses so far: {f['code_uses_note']}.",
        "Drafts (each waits for your OK; nothing is sent): comeback email to the lapsed, "
        "thank-you + gift email to the active, one community announcement.",
    ])


def start(db, tenant_id, user_id, codes: list[str], ends_at: datetime,
          business_id) -> list[uuid.UUID]:
    from .runs import create_run

    tag = f"{'-'.join(codes)}-{ends_at:%Y%m%d}-{business_id or 'all'}"
    ids = []
    for kind in DRAFTS:
        run, _ = create_run(db, tenant_id, user_id, {
            "type": "REPORT", "objective": f"Offer push {' + '.join(codes)}: {kind}",
            "idempotency_key": f"offer-{tag}-{kind}"[:200]},
            first_task={"kind": "offer_draft", "title": f"Draft {kind.replace('_', ' ')} for "
                        f"{' + '.join(codes)}"[:200], "tool_scope": [],
                        "input": {"draft": kind, "codes": codes, "ends_at": ends_at.isoformat(),
                                  "business_id": str(business_id) if business_id else None}})
        ids.append(run.id)
    return ids


def draft_handler(ctx):
    """CMO · Growth Manager / CRO · Win-Back: one draft, asked of Steady; never sent."""
    from .policy import Action, Category
    from .worker import TaskResult

    inp = ctx.input or {}
    kind, codes = inp["draft"], list(inp["codes"])
    ends_at = datetime.fromisoformat(inp["ends_at"])
    bid = uuid.UUID(inp["business_id"]) if inp.get("business_id") else None
    with ctx.db_session() as db:
        f = facts(db, ctx.tenant_id, bid)
        brand = (db.scalar(select(Business.name).where(Business.id == bid)) if bid else None) \
            or "Steady's community"
        db.rollback()
    if ends_at <= datetime.now(UTC):
        return TaskResult({"skipped": "the codes have already ended", "facts": f})
    ends = f"{ends_at:%b %d}"
    subject, text, audience = draft(kind, brand, codes, ends, f)
    if audience == 0:
        return TaskResult({"skipped": f"no {'lapsed' if kind == 'lapsed_email' else 'active'} "
                           "Whop members to write to (real count is 0)", "facts": f})
    from . import house_rules as H
    from .drafting import ab_text, label, write

    d = write(ctx, f"offer:{kind}", purpose=kind.replace("_", " ") + " (body only; the "
              "subject is fixed)", template=text, facts={"brand": brand, "codes": codes,
                                                       "ends": ends, "audience": audience},
              must_keep=[brand, ends] + codes + (["STOP"] if kind != "community_post" else []),
              voice=H.VOICE if H.is_trading(brand) else "",
              tail=H.DISCLAIMER if H.is_trading(brand) else "")
    text = d["text"]
    cat = Category.PUBLIC_POST if kind == "community_post" else Category.OUTBOUND_CAMPAIGN
    ctx.authorize(Action(cat, f"{kind.replace('_', ' ')} for {' + '.join(codes)} "
                         f"(audience: {audience} real Whop members)\nSubject: {subject}\n\n"
                         f"{text}{ab_text(d)}\n\n---\n{plan_text(brand, codes, ends_at, f)}"
                         f"\n{label(d)}",
                         channel="email" if cat == Category.OUTBOUND_CAMPAIGN else "social",
                         target="offer_push", always_ask=True))
    return TaskResult({"approved": True, "sent": False, "subject": subject,
                       "audience": audience, "facts": f, "written_by": d["by"],
                       "reason": "approved as a draft: Whop doesn't give Jackson members' "
                                 "emails, so it is not sent from here"})

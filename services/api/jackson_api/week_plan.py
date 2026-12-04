"""STU's week plan (ADR-096): from real Whop rows, for each of the next 7 days, who to
contact, what to post and what to offer, plus drafts of today's actions in Approvals.

Rules over real numbers only (no forecasts):
- Contact: members whose access renews or ends that day (WhopMember.period_end), members
  who joined in the last 7 days (onboarding check-in, days 1 and 3), lapsed members
  (a comeback note, once mid-week), and today's buyers (thank-you is already automatic).
- Post: a rotating plan anchored on real facts (members, sales this week, the codes and
  when they end), never invented results.
- Offer: the codes while they run; after they end, a renewal reminder for members due and
  a comeback for the lapsed.

Whop gives Jackson member ids, names and usernames (as the member set them), not emails,
so contact drafts are written for Steady to send from Whop or Discord. Names and purchase
history are shown to the owner only (ADR-098). "Draft today's actions" queues one run
per action; each waits in Approvals. Nothing is sent or posted from here.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from .models import Business, WhopMember
from .offer_push import ACTIVE, facts

POSTS = ("question of the week: ask members what they want to practise next",
         "behind the scenes: what members get inside, from the course outline",
         "one price-action or execution lesson from the course (education only)",
         "answer a common question from the community",
         "what's coming next week inside the community",
         "weekend recap: real numbers of the week (members, new joiners)",
         "Sunday planning: one task members can do this week")


def _when(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).date()
    except ValueError:
        return None


def people(db, tenant_id, ids: list[str]) -> list[dict]:
    """ADR-098: who these members are, exactly as Whop reported them, with their purchase
    history. For the owner only; nothing here is guessed (no name from Whop = no name)."""
    if not ids:
        return []
    rows = {r.membership_id: r for r in db.scalars(select(WhopMember).where(
        WhopMember.tenant_id == tenant_id, WhopMember.membership_id.in_(ids)))}
    out = []
    for i in ids:
        r = rows.get(i)
        if r is None:
            continue
        buys = list(r.purchases or [])
        out.append({"membership_id": i, "name": r.name, "username": r.username,
                    "label": r.name or (f"@{r.username}" if r.username else
                                        f"member {i} (no name from Whop)"),
                    "status": r.status, "purchases": buys[:5], "purchases_total": len(buys),
                    "spent_cents": sum(int(b.get("amount_cents") or 0) for b in buys),
                    "last_paid_at": r.last_paid_at.isoformat() if r.last_paid_at else None})
    return out


def customers(db, tenant_id, business_id=None) -> dict:
    """ADR-102: who STU's customers are, from real Whop purchase history: the top spenders,
    the most recent buyers, and lapsed members who spent the most (worth a personal note).
    Owner only (the route checks)."""
    from .offer_push import ACTIVE

    q = select(WhopMember).where(WhopMember.tenant_id == tenant_id)
    if business_id:
        q = q.where(WhopMember.business_id == business_id)
    rows = list(db.scalars(q))
    ppl = []
    for r in rows:
        buys = list(r.purchases or [])
        ppl.append({"membership_id": r.membership_id,
                    "label": r.name or (f"@{r.username}" if r.username else
                                        f"member {r.membership_id} (no name from Whop)"),
                    "status": r.status, "active": r.status in ACTIVE,
                    "purchases_total": len(buys),
                    "spent_cents": sum(int(b.get("amount_cents") or 0) for b in buys),
                    "last": buys[0] if buys else None,
                    "last_paid_at": r.last_paid_at.isoformat() if r.last_paid_at else None})
    paying = [p for p in ppl if p["spent_cents"] > 0]
    return {"members": len(ppl), "paying": len(paying),
            "with_history": sum(1 for p in ppl if p["purchases_total"]),
            "top": sorted(paying, key=lambda p: -p["spent_cents"])[:10],
            "recent": sorted([p for p in paying if p["last_paid_at"]],
                             key=lambda p: p["last_paid_at"], reverse=True)[:10],
            "lapsed_valuable": sorted([p for p in paying if not p["active"]],
                                      key=lambda p: -p["spent_cents"])[:10],
            "note": "Purchase history starts from the payments Jackson has recorded (Whop "
                    "sync and webhook); older payments appear after the next Whop sync."}


def _who_line(p: dict) -> str:
    last = (p["purchases"] or [None])[0]
    bought = (f"; last bought {last.get('product') or 'a product'} for "
              f"${int(last.get('amount_cents') or 0) / 100:.2f}"
              + (f" on {str(last.get('at'))[:10]}" if last.get("at") else "")) if last else \
        "; no paid purchase on record"
    return f"{p['label']} ({p['purchases_total']} purchase(s), " \
           f"${p['spent_cents'] / 100:.2f} total{bought})"


def plan(db, tenant_id, business_id, codes: list[str], ends_at: datetime | None,
         show_names: bool = False) -> dict:
    today = datetime.now(UTC).date()
    rows = db.execute(select(WhopMember.membership_id, WhopMember.status, WhopMember.period_end,
                             WhopMember.created_at, WhopMember.discord_id).where(
        WhopMember.tenant_id == tenant_id,
        *([WhopMember.business_id == business_id] if business_id else []))).all()
    f = facts(db, tenant_id, business_id)
    brand = (db.scalar(select(Business.name).where(Business.id == business_id))
             if business_id else None) or "Steady Trades University"
    active = [r for r in rows if r.status in ACTIVE]
    lapsed = [r for r in rows if r.status not in ACTIVE]
    days = []
    for i in range(7):
        d = today + timedelta(days=i)
        due = [r.membership_id for r in active if _when(r.period_end) == d]
        onboard = [r.membership_id for r in active
                   if (d - r.created_at.date()).days in (1, 3)]
        contact = []
        if due:
            contact.append({"who": "renewing", "count": len(due), "ids": due[:20],
                            "why": f"{len(due)} member(s) renew or end on {d:%a %b %d}",
                            "draft": "renewal"})
        if onboard:
            contact.append({"who": "new members", "count": len(onboard), "ids": onboard[:20],
                            "why": f"{len(onboard)} new member(s): the day-1 / day-3 "
                                   "check-in",
                            "draft": "checkin"})
        if lapsed and i == 2:
            contact.append({"who": "lapsed", "count": len(lapsed),
                            "ids": [r.membership_id for r in lapsed][:20],
                            "why": f"{len(lapsed)} lapsed member(s): one comeback note this "
                                   "week", "draft": "comeback"})
        live = bool(codes) and ends_at is not None and ends_at.date() >= d
        offer = (f"{' + '.join(codes)} (until {ends_at:%b %d})" if live else
                 "renewal reminder for members due" if due else
                 "comeback note for lapsed members" if lapsed and i == 2 else "none")
        if show_names:  # ADR-098: names and purchase history, for the owner only
            for c in contact:
                c["people"] = people(db, tenant_id, c["ids"])
        days.append({"date": d.isoformat(), "day": f"{d:%a %b %d}",
                     "contact": contact, "post": POSTS[d.weekday()], "offer": offer})
    return {"business": brand, "business_id": str(business_id) if business_id else None,
            "members": {"active": len(active), "lapsed": len(lapsed)},
            "facts": f, "days": days,
            "names_shown": show_names,
            "note": "Whop gives member names and ids, not emails: contact drafts are for you "
                    "to send from Whop or Discord"
                    + ("" if show_names else " (names are shown to the owner only)")}


def start_today(db, tenant_id, user_id, business_id, codes, ends_at) -> list[uuid.UUID]:
    from .runs import create_run

    p = plan(db, tenant_id, business_id, codes, ends_at)
    today = p["days"][0]
    actions = [{"type": "post", "what": today["post"]}]
    actions += [{"type": c["draft"], "count": c["count"], "who": c["who"],
                 "ids": c["ids"]} for c in today["contact"]]
    ids = []
    for a in actions:
        run, _ = create_run(db, tenant_id, user_id, {
            "type": "REPORT", "objective": f"Today's action: {a['type']} ({today['day']})",
            "idempotency_key": f"week-action-{business_id}-{today['date']}-{a['type']}"},
            first_task={"kind": "week_action", "title": f"Draft: {a['type']} for "
                        f"{today['day']}"[:200], "tool_scope": [], "input": {
                            "action": a, "day": today["date"], "codes": codes,
                            "ends_at": ends_at.isoformat() if ends_at else None,
                            "business_id": str(business_id) if business_id else None}})
        ids.append(run.id)
    return ids


TEMPLATES = {
    "post": "{brand}: {what}. Members, reply below.",
    "renewal": "Hi! Your {brand} access renews soon. If anything isn't working for you, "
               "reply and a person will help before then.",
    "checkin": "Hi, welcome to {brand}! How are your first days going? Reply with one "
               "question and we'll answer it.",
    "comeback": "Hi, it's been a while since you were in {brand}. Here's what's new inside; "
                "if you'd like to come back, reply and we'll help. Reply STOP to stop these.",
}


def action_handler(ctx):
    """CRO / CMO: one of today's actions, written from real facts, asked of Steady."""
    from . import house_rules as H
    from .drafting import label, write
    from .policy import Action, Category
    from .worker import TaskResult

    inp = ctx.input or {}
    a = inp["action"]
    bid = uuid.UUID(inp["business_id"]) if inp.get("business_id") else None
    with ctx.db_session() as db:
        f = facts(db, ctx.tenant_id, bid)
        brand = (db.scalar(select(Business.name).where(Business.id == bid)) if bid else None) \
            or "Steady Trades University"
        db.rollback()
    kind = a["type"]
    base = TEMPLATES[kind].format(brand=brand, what=a.get("what", ""))
    codes = list(inp.get("codes") or [])
    d = write(ctx, f"week:{kind}", purpose=(f"a social post: {a.get('what')}" if kind == "post"
                                            else f"a short {kind} message to "
                                                 f"{a.get('count')} {a.get('who')}"),
              template=base, limit=600,
              facts={"brand": brand, "members_active": f["members_active"],
                     "members_lapsed": f["members_lapsed"], "codes": codes,
                     "codes_end": inp.get("ends_at")},
              must_keep=[brand] + (["STOP"] if kind == "comeback" else []),
              voice=H.VOICE if H.is_trading(brand) else "",
              tail=H.DISCLAIMER if kind == "post" and H.is_trading(brand) else "")
    to = ""
    if kind != "post" and a.get("ids"):  # ADR-098: who exactly, as Whop reported them
        with ctx.db_session() as db:
            ppl = people(db, ctx.tenant_id, list(a["ids"]))
            db.rollback()
        to = "\nTo (real Whop members):\n" + "\n".join(f"- {_who_line(p)}" for p in ppl)
    cat = Category.PUBLIC_POST if kind == "post" else Category.OUTBOUND_CAMPAIGN
    who = "" if kind == "post" else f" to {a.get('count')} {a.get('who')} (real Whop members)"
    ctx.authorize(Action(cat, f"{kind} for {inp['day']}{who} for {brand}{to}\n\n{d['text']}\n\n"
                              f"---\n{label(d)} Nothing is sent or posted from here.",
                         channel="social" if kind == "post" else "email",
                         target="week_plan", always_ask=True))
    return TaskResult({"approved": True, "sent": False, "posted": False, "type": kind,
                       "text": d["text"], "written_by": d["by"]})

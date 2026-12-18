"""ADR-252: the Retention team (the Retention leg), every piece switched off.

Jackson's Retention leg as seven named agents over what already exists: Whop memberships
and purchases (whop_sync, ADR-041/098/229), Whop refunds (RevenueEntry), the signed Whop
webhook log (WebhookReceipt), the CRM (Contact), Preview drafts (ContentItem) and the
community bots (community.py, community_factory.py).

What it does, all from real rows, nothing sent:
- Follow-up Sender: check-in email DRAFTS on day 3, 7 and 30 after a member's first Whop
  purchase (the date Whop reported, never the day Jackson first saw the row).
- Churn Watcher: a read-only list of failed payments (Whop status past_due / unresolved,
  payment.failed webhooks), cancels (cancelled / expired memberships) and refunds.
- Upsell Picker: course buyers with access for 14+ days and no coaching purchase ->
  one-on-one coaching; won Make It Command clients -> monthly hosting. Hands them to Sales
  as CRM contacts marked "[Retention team] upsell ready". No outreach, no price.
- Review and Referral Asker: an email DRAFT asking buyers who paid more than once (and
  were never refunded, never angry) for a review in their own words or a referral. No
  testimonial is ever written for anyone.
- Win-back Writer: a personal note DRAFT per member whose membership ended in the last 60
  days. Press Improve in Preview to have Claude rewrite it.
- Community Helper: Discord welcome DRAFTS, held (can't be posted). There is no Discord
  bot key, so it can't read or post anything and can't be switched on.

Every email draft is a ContentItem on channel email, which the content routes refuse to
send (409 email_is_yours). Each carries a {postal_address} placeholder and a STOP opt-out
(CAN-SPAM). Whop doesn't give Jackson members' emails: Steady sends them himself.

Switches (MemoryRecord `retention_team:switch:<agent>`) are OFF until Steady turns one on.
The daily n8n run (`retention-run`, event `retention.run`) does nothing unless the
Retention Lead is on, and then only the pieces whose agents are on. "Run once now" runs
every piece once, on his press.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from .house_rules import DISCLAIMER
from .marketing_plans import S_CANSPAM, S_FTC_REVIEWS
from .models import (
    Business,
    Contact,
    ContentItem,
    MemoryRecord,
    RefundRequest,
    RevenueEntry,
    Ticket,
    WebhookReceipt,
    WhopMember,
)

TAG = "ADR-252"
PREFIX = "Retention team"
SWITCH = "retention_team:switch:"
MARK = "[Retention team]"
OPT_OUT = "Reply STOP and I won't email you again."

# Whop membership statuses (Whop docs). ACCESS matches connectors/whop.ACCESS.
ACCESS = ("active", "trialing", "completed")
FAILED = ("past_due", "unresolved")
GONE = ("canceled", "cancelled", "expired")

SU = "Steady Trades University"
MAKE_IT = "Steady Ventures"  # the LLC; Make It Command is its brand for client builds
LINKS = {SU: "https://steadytradesuniversity.com", MAKE_IT: "https://www.makeitcommand.com"}
BRANDS = {MAKE_IT: "Make It Command (Steady Ventures LLC)"}
COACHING_WORDS = ("one-on-one", "one on one", "1-on-1", "1 on 1", "1:1", "coaching",
                  "mentorship")

# Jackson's own rules (not a platform's): change them here.
MILESTONES = (3, 7, 30)  # check-in days after the first purchase
GRACE_DAYS = 3  # a missed daily run still catches a member up to 3 days late
READY_DAYS = 14  # course buyers with access this long are ready for coaching
WINBACK_DAYS = 60  # a membership that ended in the last 60 days gets a win-back note
CHURN_DAYS = 30  # cancels shown on the board
CAP = 25  # most people one piece handles per run

# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = it can't be switched on).

AGENTS = [
    {"key": "lead", "name": "Retention Lead", "brain": "AI",
     "job": "Each day picks who gets a check-in, a save, an upsell or a review ask, from "
            "real Whop and CRM rows, and runs the team.",
     "auto": "Every day (n8n workflow retention-run) runs the pieces whose agents are on.",
     "keys": [], "needs": ["the n8n workflow retention-run installed and turned on"]},
    {"key": "followup", "name": "Follow-up Sender", "brain": "Automation",
     "job": "Check-in email drafts on day 3, 7 and 30 after a member's first Whop purchase. "
            "Jackson never sends them.",
     "auto": "Drafts the day's check-ins into Preview.",
     "keys": ["RESEND_API_KEY", "RESEND_FROM", "WHOP_API_KEY"],
     "needs": ["your mailing address in each email",
               "you send them yourself (Whop doesn't give Jackson members' emails)"]},
    {"key": "churn", "name": "Churn Watcher", "brain": "Automation",
     "job": "Lists failed payments, cancels and refunds from real Whop rows. Read-only: it "
            "changes nothing and contacts no one.",
     "auto": "Shows the list on this board and logs the day's count.",
     "keys": ["WHOP_API_KEY", "WHOP_WEBHOOK_SECRET"], "needs": []},
    {"key": "upsell", "name": "Upsell Picker", "brain": "AI",
     "job": "Picks course buyers ready for one-on-one coaching and Make It clients ready for "
            "monthly hosting, and puts them on Sales' list in the CRM. No outreach.",
     "auto": "Adds the day's picks to the CRM for Sales.",
     "keys": ["WHOP_API_KEY"], "needs": []},
    {"key": "review", "name": "Review and Referral Asker", "brain": "Automation",
     "job": "An email draft asking repeat buyers for a review in their own words or a "
            "referral. It never writes a testimonial for anyone.",
     "auto": "Drafts the day's asks into Preview.",
     "keys": ["RESEND_API_KEY", "RESEND_FROM"],
     "needs": ["your mailing address in each email", "you send them yourself"]},
    {"key": "winback", "name": "Win-back Writer", "brain": "AI",
     "job": "A personal note draft to each member whose membership ended in the last 60 "
            "days. Press Improve in Preview to have Claude rewrite one.",
     "auto": "Drafts the day's notes into Preview.",
     "keys": ["ANTHROPIC_API_KEY"],
     "needs": ["your mailing address in each note", "you send them yourself"]},
    {"key": "community", "name": "Community Helper", "brain": "AI",
     "job": "Welcome message drafts for your Discord, held so they can't be posted. It can't "
            "read or answer the Discord by itself.",
     "auto": None, "keys": ["DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID"],
     "needs": ["a Discord bot key (DISCORD_BOT_TOKEN is missing)",
               "answering by itself isn't built: it drafts only"]},
]
BY_KEY = {a["key"]: a for a in AGENTS}
DRAFTERS = ("followup", "review", "winback", "community")
SOURCES = [S_CANSPAM, S_FTC_REVIEWS]


class Refused(ValueError):
    pass


# --- switches -----------------------------------------------------------------------------

def _switch_rows(db, tenant_id) -> dict[str, MemoryRecord]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{SWITCH}%"),
        MemoryRecord.status == "active")).all()
    return {r.key.removeprefix(SWITCH): r for r in rows}


def switches(db, tenant_id) -> dict[str, bool]:
    """Every agent's switch; no row = OFF."""
    rows = _switch_rows(db, tenant_id)
    out = {}
    for a in AGENTS:
        r = rows.get(a["key"])
        try:
            out[a["key"]] = bool(r is not None and json.loads(r.content).get("on") is True)
        except (ValueError, AttributeError):
            out[a["key"]] = False
    return out


def can_switch(agent: dict) -> bool:
    return agent["auto"] is not None


def set_switch(db, tenant_id, user_id, key: str, on: bool) -> bool:
    agent = BY_KEY.get(key)
    if agent is None:
        raise Refused(f"no agent '{key[:40]}' on the Retention team")
    if on and not can_switch(agent):
        raise Refused(f"{agent['name']} can't be switched on: " + "; ".join(agent["needs"]))
    old = _switch_rows(db, tenant_id).get(key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{SWITCH}{key}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps({"on": bool(on)}),
                        supersedes_id=old.id if old is not None else None))
    return bool(on)


def keys(agent: dict) -> list[dict]:
    """Which keys this agent would use: present or missing. Never the values."""
    return [{"name": k, "set": bool(os.environ.get(k, "").strip())} for k in agent["keys"]]


# --- reading real rows --------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(UTC)


def _date(v) -> datetime | None:
    """An ISO date or epoch seconds, exactly as Whop sent it; None when unreadable."""
    s = str(v or "").strip()
    if not s:
        return None
    try:
        if s.isdigit():
            return datetime.fromtimestamp(int(s), UTC)
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _first_paid(m: WhopMember) -> datetime | None:
    """The first purchase Whop reported for this member (not when Jackson saw the row)."""
    ds = [d for d in (_date(p.get("at")) for p in (m.purchases or []) if isinstance(p, dict))
          if d is not None]
    return min(ds) if ds else None


def _product(m: WhopMember) -> str:
    for p in m.purchases or []:
        if isinstance(p, dict) and p.get("product"):
            return str(p["product"])[:120]
    return ""


def _first_name(m) -> str:
    n = (getattr(m, "name", None) or "").strip()
    return n.split(" ")[0] if n else ""


def _who(m: WhopMember) -> dict:
    return {"membership_id": m.membership_id, "name": m.name or "",
            "username": m.username or "", "product": _product(m),
            "business_id": str(m.business_id) if m.business_id else None}


def _label(w: dict) -> str:
    name = w.get("name") or (f"@{w['username']}" if w.get("username")
                             else w.get("membership_id") or "someone")
    return f"{name} ({w['product']})" if w.get("product") else name


def _businesses(db, tenant_id) -> dict:
    return {b.id: b.name for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id)).all()}


def _biz_id(db, tenant_id, name: str):
    return db.scalar(select(Business.id).where(Business.tenant_id == tenant_id,
                                               func.lower(Business.name) == name.lower()))


def _members(db, tenant_id, statuses) -> list[WhopMember]:
    return list(db.scalars(select(WhopMember).where(
        WhopMember.tenant_id == tenant_id, WhopMember.status.in_(statuses))
        .order_by(WhopMember.membership_id)).all())


def _mine(db, tenant_id, agent: str) -> list[ContentItem]:
    return [c for c in db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"{PREFIX} %"))).all()
        if (c.review or {}).get("agent") == agent]


def _already(db, tenant_id, agent: str, step=None) -> set[str]:
    """Membership ids (or contact ids) this agent has already drafted for."""
    out = set()
    for c in _mine(db, tenant_id, agent):
        r = c.review or {}
        if step is None or r.get("step") == step:
            out.update(str(x.get("membership_id") or x.get("contact_id"))
                       for x in r.get("to") or [])
    return out


def _signoff(brand: str) -> str:
    return f"Steady\n{brand}\n{{postal_address}}"


def _tail(bname: str | None) -> str:
    return f"\n\n{DISCLAIMER}" if bname == SU else ""


def _draft(db, tenant_id, business_id, agent: str, title: str, body: str, to: list[dict],
           note: str, channel: str = "email", kind: str = "email", held: str | None = None,
           **extra) -> bool:
    if db.scalar(select(ContentItem.id).where(ContentItem.tenant_id == tenant_id,
                                              ContentItem.title == title[:300])):
        return False
    review = {"passed": held is None, "template": True, "team": "retention", "agent": agent,
              "to": to, "note": note, **extra}
    if held:
        review["held"] = held
    db.add(ContentItem(tenant_id=tenant_id, business_id=business_id, channel=channel,
                       kind=kind, title=title[:300], body=body, hashtags=[], assets=[],
                       status="in_review", review=review))
    return True


def _send_note(to: list[dict]) -> str:
    names = ", ".join(_label(w) for w in to[:10])
    more = f" and {len(to) - 10} more" if len(to) > 10 else ""
    return (f"Email draft for {names}{more}. Jackson never sends email and Whop doesn't give "
            "Jackson their addresses: fill in your mailing address, then send it yourself.")


# --- Follow-up Sender ---------------------------------------------------------------------

CHECKINS = {
    3: ("Getting into {product}",
        "Hi {first_name},\n\nYou joined {product} a few days ago. Quick check: can you get "
        "into everything from your Whop dashboard (whop.com/hub)? If something isn't working "
        "or you're not sure where to start, reply to this email and I'll help."),
    7: ("One week in",
        "Hi {first_name},\n\nYou've had {product} for a week. What's one thing that's still "
        "unclear? Reply and tell me: I read every reply."),
    30: ("A month in: how is it going?",
         "Hi {first_name},\n\nIt's been a month with {product}. Is it doing what you hoped? "
         "Reply with one thing that's working and one thing that isn't, and I'll take it "
         "from there."),
}
SU_LINE = {3: "Start with Class 1 and take its graded quiz; the Replay Trainer is there when "
              "you want reps on entries and exits.",
           7: "If you haven't yet, try a day on the Replay Trainer: it scores how you followed "
              "your plan, not profit.",
           30: "Keep going through Classes 1 to 5: each graded quiz counts toward your "
               "certificate."}


def _checkin_body(day: int, bname: str | None) -> str:
    subject, text = CHECKINS[day]
    brand = BRANDS.get(bname or "", bname or "Steady")
    extra = f"\n\n{SU_LINE[day]}" if bname == SU else ""
    return (f"Subject: {subject}\n\n{text}{extra}\n\n{_signoff(brand)}"
            f"{_tail(bname)}\n{OPT_OUT}")


def followups(db, tenant_id, today: datetime | None = None) -> dict:
    """Check-in drafts for members whose first purchase was 3, 7 or 30 days ago (up to
    GRACE_DAYS late), one draft per business per milestone per day."""
    today = today or _now()
    names = _businesses(db, tenant_id)
    groups: dict[tuple, list[dict]] = {}
    for day in MILESTONES:
        done = _already(db, tenant_id, "followup", step=day)
        for m in _members(db, tenant_id, ACCESS):
            first = _first_paid(m)
            if first is None or m.membership_id in done:
                continue
            age = (today - first).days
            # the latest milestone reached: a member 8 days in gets day 7, not day 3
            due = max((d for d in MILESTONES if d <= age < d + GRACE_DAYS), default=None)
            if due == day:
                groups.setdefault((m.business_id, day), []).append(_who(m))
    made = 0
    for (bid, day), to in sorted(groups.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        to = to[:CAP]
        bname = names.get(bid)
        t = f"{PREFIX} {today:%Y-%m-%d} · {bname or 'Whop'} · day {day} check-in"
        made += _draft(db, tenant_id, bid, "followup", t, _checkin_body(day, bname), to,
                       _send_note(to), step=day)
    return {"drafted": made, "people": sum(min(len(v), CAP) for v in groups.values())}


# --- Churn Watcher (read-only) ------------------------------------------------------------

def churn(db, tenant_id, today: datetime | None = None) -> dict:
    """Failed payments, cancels and refunds, from real rows only. Changes nothing."""
    today = today or _now()
    names = _businesses(db, tenant_id)

    def line(m: WhopMember, what: str, when: datetime | None) -> dict:
        w = _who(m)
        return {**w, "what": what, "status": m.status,
                "business": names.get(m.business_id) or "",
                "when": when.date().isoformat() if when else None,
                "line": f"{_label(w)}: {what}" + (f" ({when:%b %d})" if when else "")}

    failed = [line(m, "payment failed (Whop status " + m.status + ")", _date(m.period_end))
              for m in _members(db, tenant_id, FAILED)][:CAP]
    cancelled = []
    for m in _members(db, tenant_id, GONE):
        end = _date(m.period_end)
        if end is not None and end >= today - timedelta(days=CHURN_DAYS):
            cancelled.append(line(m, "cancelled" if m.status != "expired" else "expired",
                                  end))
    cancelled.sort(key=lambda x: x["when"] or "", reverse=True)
    week = today - timedelta(days=7)
    hooks = int(db.scalar(select(func.count()).select_from(WebhookReceipt).where(
        WebhookReceipt.tenant_id == tenant_id, WebhookReceipt.source == "whop",
        WebhookReceipt.event_type == "payment.failed", WebhookReceipt.test.is_(False),
        WebhookReceipt.received_at >= week)) or 0)
    n, cents = db.execute(select(func.count(), func.coalesce(func.sum(
        RevenueEntry.amount_cents), 0)).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop",
        RevenueEntry.kind == "refund", RevenueEntry.created_at >= week)).one()
    asked = int(db.scalar(select(func.count()).select_from(RefundRequest).where(
        RefundRequest.tenant_id == tenant_id, RefundRequest.status == "requested")) or 0)
    return {"failed": failed, "cancelled": cancelled[:CAP],
            "failed_payment_webhooks_7d": hooks,
            "refunds_7d": {"count": int(n), "cents": int(cents)},
            "refund_requests_open": asked,
            "note": "Read from Whop rows Jackson already has. Nothing here contacts anyone "
                    "or changes a membership."}


# --- Upsell Picker -> Sales ---------------------------------------------------------------

def _is_coaching(m: WhopMember) -> bool:
    text = " ".join(str(p.get("product") or "") for p in m.purchases or []
                    if isinstance(p, dict)).lower()
    return any(w in text for w in COACHING_WORDS)


def upsell_ready(db, tenant_id, today: datetime | None = None) -> list[dict]:
    """Who's ready for the next offer. Rules only, real rows only, no prices."""
    today = today or _now()
    out = []
    su = _biz_id(db, tenant_id, SU)
    if su is not None:
        for m in _members(db, tenant_id, ACCESS):
            first = _first_paid(m)
            if (m.business_id != su or first is None or _is_coaching(m)
                    or (today - first).days < READY_DAYS):
                continue
            w = _who(m)
            out.append({**w, "offer": "one-on-one coaching", "from": SU,
                        "why": f"bought {w['product'] or 'a course'} "
                               f"{(today - first).days} days ago, still has access, no "
                               "coaching yet"})
    mi = _biz_id(db, tenant_id, MAKE_IT)
    if mi is not None:
        for c in db.scalars(select(Contact).where(
                Contact.tenant_id == tenant_id, Contact.business_id == mi,
                Contact.stage == "won").order_by(Contact.created_at)).all():
            if "hosting" in (c.notes or "").lower():
                continue
            out.append({"contact_id": str(c.id), "name": c.name, "product": "Make It site",
                        "offer": "monthly hosting", "from": MAKE_IT,
                        "why": "a won Make It Command client with no hosting noted"})
    return out


def hand_to_sales(db, tenant_id, today: datetime | None = None) -> dict:
    """Puts the day's picks on Sales' list: a CRM contact (existing customer) with a
    "[Retention team] upsell ready" note. Never contacts anyone."""
    from .routes_crm import ContactIn, _build_contact

    today = today or _now()
    added = 0
    for p in upsell_ready(db, tenant_id, today):
        if added >= CAP:
            break
        line = (f"{MARK} upsell ready ({today:%Y-%m-%d}): {p['offer']}. {p['why']}. "
                "Sales decides if and how to reach out.")
        if p.get("contact_id"):
            c = db.get(Contact, uuid.UUID(p["contact_id"]))
        else:
            ref = f"whop:{p['membership_id']}"
            c = db.scalar(select(Contact).where(Contact.tenant_id == tenant_id,
                                                Contact.source_ref == ref))
            if c is None:
                bid = _biz_id(db, tenant_id, p["from"])
                c = _build_contact(tenant_id, ContactIn(
                    name=(p["name"] or p["username"] or p["membership_id"])[:200],
                    company=f"Whop {p['username'] or p['membership_id']}"[:200],
                    source_type="existing_customer", source_ref=ref,
                    lawful_basis="existing_relationship", business_id=bid), None)
                db.add(c)
                db.flush()
        if c is None or (MARK in (c.notes or "") and p["offer"] in (c.notes or "")):
            continue  # already on Sales' list for this offer
        c.notes = ((c.notes or "") + ("\n" if c.notes else "") + line)[:5000]
        c.score_detail = {**(c.score_detail or {}),
                          "upsell": {"offer": p["offer"], "at": today.date().isoformat(),
                                     "by": PREFIX}}
        added += 1
    if added:
        db.flush()
    return {"handed": added}


def sales_list(db, tenant_id) -> list[dict]:
    rows = db.scalars(select(Contact).where(
        Contact.tenant_id == tenant_id, Contact.notes.like(f"%{MARK} upsell ready%"))
        .order_by(Contact.updated_at.desc()).limit(CAP)).all()
    return [{"contact_id": str(c.id), "name": c.name, "stage": c.stage,
             "offer": ((c.score_detail or {}).get("upsell") or {}).get("offer")}
            for c in rows]


# --- Review and Referral Asker ------------------------------------------------------------

def _refunded_payments(db, tenant_id) -> set[str]:
    refs = db.scalars(select(RevenueEntry.reference).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop",
        RevenueEntry.kind == "refund")).all()
    return {r.split(":")[1] for r in refs if r.count(":") >= 2}


def _ask_body(bname: str | None) -> str:
    brand = BRANDS.get(bname or "", bname or "Steady")
    link = LINKS.get(bname or "", "{link}")
    return ("Subject: Would you tell me how it's going?\n\n"
            "Hi {first_name},\n\n"
            "You've stuck with {product}, and that means a lot. Would you write two or three "
            "sentences about what it's been like for you, in your own words? Good or bad, it "
            "helps me make it better. I'll only share it if you say yes, exactly as you "
            "wrote it, with your name the way you choose. No reward and no pressure: "
            "skipping this is fine.\n\n"
            f"And if you know someone who'd want it, forward this email or send them {link}."
            f"\n\n{_signoff(brand)}{_tail(bname)}\n{OPT_OUT}")


def review_asks(db, tenant_id, today: datetime | None = None) -> dict:
    """An ask draft for repeat buyers (2+ payments, none refunded) and won Make It clients
    with no upset ticket or refund request. Each person is asked once, ever."""
    today = today or _now()
    names = _businesses(db, tenant_id)
    done = _already(db, tenant_id, "review")
    refunded = _refunded_payments(db, tenant_id)
    groups: dict = {}
    for m in _members(db, tenant_id, ACCESS):
        paid = [p for p in m.purchases or [] if isinstance(p, dict)]
        if (m.membership_id in done or len(paid) < 2
                or any(str(p.get("payment_id")) in refunded for p in paid)):
            continue
        groups.setdefault(m.business_id, []).append(_who(m))
    mi = _biz_id(db, tenant_id, MAKE_IT)
    if mi is not None:
        unhappy = set(db.scalars(select(Ticket.contact_id).where(
            Ticket.tenant_id == tenant_id, Ticket.mood.in_(("upset", "angry")))).all())
        unhappy |= set(db.scalars(select(RefundRequest.contact_id).where(
            RefundRequest.tenant_id == tenant_id)).all())
        for c in db.scalars(select(Contact).where(
                Contact.tenant_id == tenant_id, Contact.business_id == mi,
                Contact.stage == "won")).all():
            if str(c.id) not in done and c.id not in unhappy:
                groups.setdefault(mi, []).append({"contact_id": str(c.id), "name": c.name,
                                                  "product": "your Make It site"})
    made = 0
    for bid, to in sorted(groups.items(), key=lambda kv: str(kv[0])):
        to = to[:CAP]
        bname = names.get(bid)
        t = f"{PREFIX} {today:%Y-%m-%d} · {bname or 'Whop'} · review and referral ask"
        made += _draft(db, tenant_id, bid, "review", t, _ask_body(bname), to,
                       _send_note(to) + " Never publish a reply without their written yes.")
    return {"drafted": made, "people": sum(min(len(v), CAP) for v in groups.values())}


# --- Win-back Writer ----------------------------------------------------------------------

def _winback_body(m: WhopMember, bname: str | None) -> str:
    brand = BRANDS.get(bname or "", bname or "Steady")
    first = _first_name(m) or "{first_name}"
    product = _product(m) or "your membership"
    su = ("\n\nClasses 1 to 5, the graded quizzes and the Replay Trainer are all still "
          "there if you come back.") if bname == SU else ""
    return (f"Subject: Can I ask why you left?\n\n"
            f"Hi {first},\n\n"
            f"I saw your {product} membership ended. No pitch: I'd like to know why. Was it "
            "the time, the money, or something I could have done better? One line back helps "
            "me fix it for the next person."
            f"{su}\n\nIf you ever want back in, it's in your Whop account (whop.com/hub)."
            f"\n\n{_signoff(brand)}{_tail(bname)}\n{OPT_OUT}")


def winbacks(db, tenant_id, today: datetime | None = None) -> dict:
    """One personal note draft per member whose membership ended in the last WINBACK_DAYS
    days. Each member gets one, ever."""
    today = today or _now()
    names = _businesses(db, tenant_id)
    done = _already(db, tenant_id, "winback")
    made = 0
    for m in _members(db, tenant_id, GONE):
        end = _date(m.period_end)
        if (made >= CAP or m.membership_id in done or end is None or end > today
                or end < today - timedelta(days=WINBACK_DAYS)):
            continue
        w = _who(m)
        t = f"{PREFIX} win-back · {_label(w)} · {m.membership_id}"
        made += _draft(db, tenant_id, m.business_id, "winback", t,
                       _winback_body(m, names.get(m.business_id)), [w],
                       _send_note([w]) + " Press Improve to have Claude make it more "
                       "personal.")
    return {"drafted": made}


# --- Community Helper (drafts only, held) -------------------------------------------------

HELD_COMMUNITY = ("a Discord draft: Jackson has no Discord bot key, so it can't post. Paste "
                  "it yourself if you like it")


def community_drafts(db, tenant_id, today: datetime | None = None) -> dict:
    """A standing welcome message once, and a welcome for members with a linked Discord
    whose first purchase was in the last 7 days. Held: never approved as a post."""
    today = today or _now()
    made = _draft(db, tenant_id, None, "community", f"{PREFIX} · Discord welcome message",
                  "Welcome in. Say hi and tell us what you're working on. Questions go in "
                  "here and a person answers them. Be kind, no spam, no selling.",
                  [], "Pinned-welcome draft for your Discord.", channel="discord",
                  kind="post", held=HELD_COMMUNITY)
    done = _already(db, tenant_id, "community")
    def fresh(m: WhopMember) -> bool:
        first = _first_paid(m)
        return first is not None and (today - first).days < 7

    new = [m for m in _members(db, tenant_id, ACCESS)
           if m.discord_id and m.membership_id not in done and fresh(m)][:CAP]
    if new:
        mentions = " ".join(f"<@{m.discord_id}>" for m in new)
        made += _draft(db, tenant_id, None, "community",
                       f"{PREFIX} {today:%Y-%m-%d} · Discord welcome for new members",
                       f"Welcome {mentions}! Glad you're here. Say hi and tell us what "
                       "you're working on.", [_who(m) for m in new],
                       "Welcome draft for this week's new members (their Discord ids "
                       "come from Whop).", channel="discord", kind="post",
                       held=HELD_COMMUNITY)
    return {"drafted": int(made)}


# --- runs ---------------------------------------------------------------------------------

def run_once(db, tenant_id, pieces: set[str] | None = None) -> dict:
    """Every piece once (or only `pieces`). Drafts and CRM notes only: nothing is sent."""
    want = set(BY_KEY) - {"lead"} if pieces is None else set(pieces)
    today = _now()
    out: dict = {"date": today.date().isoformat()}
    if "followup" in want:
        out["followup"] = followups(db, tenant_id, today)
    if "review" in want:
        out["review"] = review_asks(db, tenant_id, today)
    if "winback" in want:
        out["winback"] = winbacks(db, tenant_id, today)
    if "upsell" in want:
        out["upsell"] = hand_to_sales(db, tenant_id, today)
    if "community" in want:
        out["community"] = community_drafts(db, tenant_id, today)
    if "churn" in want:
        c = churn(db, tenant_id, today)
        out["churn"] = {"failed": len(c["failed"]), "cancelled": len(c["cancelled"]),
                        "refunds_7d": c["refunds_7d"]["count"]}
    db.flush()
    out["drafted"] = sum(out.get(k, {}).get("drafted", 0) for k in DRAFTERS)
    out["handed"] = out.get("upsell", {}).get("handed", 0)
    return out


def summary(out: dict) -> str:
    bits = [f"{out['drafted']} drafts in Preview", f"{out['handed']} handed to Sales"]
    if "churn" in out:
        c = out["churn"]
        bits.append(f"churn: {c['failed']} failed payments, {c['cancelled']} cancels, "
                    f"{c['refunds_7d']} refunds this week")
    return f"{out['date']}: " + ", ".join(bits)


def daily(db, tenant_id) -> dict:
    """The automatic run (n8n event retention.run): nothing unless the Lead is on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Retention Lead is switched off: nothing run"}
    pieces = {a for a in BY_KEY if a != "lead" and on.get(a) and can_switch(BY_KEY[a])}
    if not pieces:
        return {"ok": True, "recorded": "Retention Lead is on but no agent is: nothing run"}
    return {"ok": True, "recorded": summary(run_once(db, tenant_id, pieces))}


# --- the dashboard ------------------------------------------------------------------------

def board(db, tenant_id) -> dict:
    on = switches(db, tenant_id)
    items = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"{PREFIX} %"))).all()
    waiting, approved = {}, 0
    for c in items:
        agent = (c.review or {}).get("agent")
        if c.status in ("draft", "in_review"):
            waiting[agent] = waiting.get(agent, 0) + 1
        elif c.status in ("approved", "scheduled", "published"):
            approved += 1
    handed = sales_list(db, tenant_id)
    agents = []
    for a in AGENTS:
        ks = keys(a)
        state = ("on" if on[a["key"]] else "off") if can_switch(a) else "manual"
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]], "state": state,
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"],
            "waiting": waiting.get(a["key"], 0),
        })
    return {"date": _now().date().isoformat(), "agents": agents,
            "totals": {"waiting": sum(waiting.values()), "approved": approved,
                       "handed": len(handed), "on": sum(1 for v in on.values() if v)},
            "churn": churn(db, tenant_id) if on["churn"] else None,
            "sales_list": handed,
            "note": "Every switch starts off. A switch only decides what runs by itself each "
                    "day; nothing is sent, posted or charged, and nobody is contacted.",
            "sources": SOURCES}

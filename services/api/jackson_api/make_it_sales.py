"""ADR-244: the Make It Command sales team, first piece.

Two halves, both draft-only:
- The cold email: a three-email Make It Command sequence (websites, apps and AI systems for
  local businesses), same shape as ADR-181: plain text, one real detail about the business,
  a free 15-minute call, postal address and opt-out in every email (CAN-SPAM), no prices,
  results or clients claimed (FTC). Steady loads it into Instantly himself.
- The reply handler: n8n reads each Instantly reply (template `sales-instantly-poll`
  every 15 minutes on Growth, ADR-245, or Instantly posts it to `sales-instantly-replies`
  on Hypergrowth), n8n posts it to Jackson as `sales.reply`, and Jackson sorts it.
  A STOP, unsubscribe, "not interested" or bounce is opted out for good (hashed
  Suppression). An interested lead or a question gets a reply drafted in Preview with the
  booking link. Everything lands in the CRM and the City.

Jackson never sends any of it. A reply draft is an email ContentItem, which the content
route refuses to post (409 email_is_yours); Steady answers from Instantly's inbox.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

from sqlalchemy import func, select

from .marketing_plans import S_CANSPAM, S_FTC_REVIEWS, S_INSTANTLY
from .models import Business, Contact, ContentItem

TAG = "ADR-244"
BUSINESS = "Steady Ventures"  # the LLC; Make It Command is its brand for client builds
BRAND = "Make It Command"
OPT_OUT = "Reply STOP and I won't email you again."
SIGN = "Steady\nMake It Command (Steady Ventures LLC)\n{postal_address}"

SEQUENCE = {
    "offer": "make-it-command", "name": "Make It Command",
    "who": "local service businesses whose website or booking is out of date or missing "
           "(contractors, salons, shops, clinics)",
    "emails": [
        {"day": 1, "subject": "{business}'s website",
         "body": "Hi {first_name},\n\nI'm Steady. I build websites, apps and simple AI "
                 "tools for local businesses through Make It Command. I looked at "
                 "{business} and noticed {one real thing from their site or listing}.\n\n"
                 "If you want, I'll show you in 15 minutes what I'd change first and what "
                 "it would take. Free, no pitch deck: {booking_link}\n\n" + SIGN + "\n"
                 + OPT_OUT},
        {"day": 3, "subject": "Re: {business}'s website",
         "body": "Hi {first_name},\n\nHere's one I built: {real_build_or_demo_url} (if "
                 "it's a demo, it says DEMO on the page). You'd get a written scope and "
                 "price before any work starts.\n\n15 minutes: {booking_link}\n\n" + SIGN
                 + "\n" + OPT_OUT},
        {"day": 8, "subject": "Close the loop?",
         "body": "Hi {first_name},\n\nLast note from me. If the website or booking comes "
                 "up later, my calendar is here: {booking_link}\n\n" + SIGN + "\n"
                 + OPT_OUT},
    ],
}

SOURCES = [S_CANSPAM, S_INSTANTLY, S_FTC_REVIEWS]

# --- replies -------------------------------------------------------------------------------

KINDS = ("interested", "question", "booked", "not_now", "not_interested", "stop",
         "wrong_person", "out_of_office", "bounced", "other")
SUPPRESS = {"stop": "reply_stop", "not_interested": "not_interested", "bounced": "bounced"}
DRAFT = ("interested", "question")
STAGE = {"interested": "replied", "question": "replied", "not_now": "replied",
         "wrong_person": "replied", "booked": "meeting", "not_interested": "lost",
         "stop": "lost", "bounced": "lost"}
LABEL = {"interested": "interested", "question": "asked a question",
         "booked": "booked a call", "not_now": "said not now",
         "not_interested": "not interested (opted out)", "stop": "said STOP (opted out)",
         "wrong_person": "wrong person", "out_of_office": "out of office",
         "bounced": "bounced (opted out)", "other": "replied"}

# Instantly's own labels (developer.instantly.ai/guides/webhook-events) map straight across.
INSTANTLY = {"lead_unsubscribed": "stop", "lead_not_interested": "not_interested",
             "lead_interested": "interested", "lead_meeting_booked": "booked",
             "lead_out_of_office": "out_of_office", "auto_reply_received": "out_of_office",
             "lead_wrong_person": "wrong_person", "email_bounced": "bounced"}

RULES = [  # first match wins; order matters ("not interested" before "interested")
    ("stop", r"\b(stop|unsubscribe|remove me|take me off|opt(ed)? out|do not (e-?mail|"
             r"contact)|don'?t (e-?mail|contact)|stop (e-?mailing|contacting))\b"),
    ("out_of_office", r"out of (the )?office|on (vacation|holiday|leave)|away until|"
                      r"automatic reply|auto-?reply|limited access to (my )?e-?mail"),
    ("wrong_person", r"wrong person|not the right person|no longer (with|at|works)|"
                     r"doesn'?t work here|not my (area|department)"),
    ("not_interested", r"not interested|no,? thanks|no thank you|we'?re (all )?(set|good)|"
                       r"we are (all )?(set|good)|already have (a|someone|one)|not a fit|"
                       r"please don'?t"),
    ("not_now", r"not right now|maybe later|not now|next (month|quarter|year)|"
                r"circle back|after the holidays|bad time|too busy"),
    ("booked", r"\b(booked|scheduled) (a|the) (call|time|meeting)|just booked"),
    ("interested", r"\binterested\b|sounds good|let'?s (talk|chat|do it|set)|"
                   r"call me|give me a call|send (me )?(more|info|details)|tell me more|"
                   r"\bsure\b|\byes\b|open to"),
    ("question", r"\?|how much|pric(e|ing)|cost|what do you|how does|how long"),
]

QUOTE_START = re.compile(r"^(>|on .+wrote:\s*$|-{2,}\s*original message|from:\s|sent from my)",
                         re.I)

REPLY = {
    "interested": "Hi {first_name},\n\nThanks for getting back to me. Here's my calendar "
                  "for a free 15-minute call: {booking_link}\n\nIf none of those times "
                  "work, send me two that do and I'll make one of them work.\n\n" + SIGN,
    "question": "Hi {first_name},\n\nGood question. {your answer in one or two lines}\n\n"
                "Easiest is a free 15-minute call where I can show you: {booking_link}\n\n"
                + SIGN,
}


def own_words(text: str) -> str:
    """The lead's own reply: cut the quoted thread (our emails carry the word STOP) and
    any copy of our opt-out line."""
    keep = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if QUOTE_START.match(line.strip()):
            break
        keep.append(line)
    return " ".join(" ".join(keep).replace(OPT_OUT, " ").split())[:4000]


def classify(text: str, event_type: str = "") -> str:
    if event_type in INSTANTLY:
        return INSTANTLY[event_type]
    words = own_words(text).lower()
    if not words:
        return "other"
    for kind, rx in RULES:
        if re.search(rx, words):
            return kind
    return "other"


def _txt(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def _norm_email(v) -> str | None:
    from .crm import norm_email

    return norm_email(_txt(v, 320))


def _contact(db, tenant_id, business_id, email: str, data: dict) -> Contact:
    from .routes_crm import ContactIn, _build_contact

    c = db.scalar(select(Contact).where(Contact.tenant_id == tenant_id,
                                        Contact.dedupe_key == f"email:{email}"))
    if c is not None:
        return c
    name = _txt(" ".join(filter(None, [_txt(data.get("first_name"), 100),
                                       _txt(data.get("last_name"), 100)])), 200)
    body = ContactIn(name=name or email.split("@")[0], company=_txt(data.get("company"), 200),
                     email=email, source_type="public_business_listing",
                     source_ref=_txt(f"cold email list, Instantly campaign "
                                     f"{_txt(data.get('campaign_name'), 200) or 'unknown'}",
                                     500),
                     lawful_basis="legitimate_interest", business_id=business_id)
    c = _build_contact(tenant_id, body, None)
    db.add(c)
    db.flush()
    return c


def ref_for(email: str, data: dict) -> str:
    """A short stable id for one reply, so the same webhook twice drafts once."""
    raw = _txt(data.get("event_id"), 128) or "|".join(
        [email, _txt(data.get("timestamp"), 64), _txt(data.get("reply_subject"), 200),
         own_words(data.get("reply_text"))[:200]])
    return hashlib.sha256(raw.encode()).hexdigest()[:10]


def handle_reply(db, tenant_id, business: Business, data: dict, source: str) -> dict:
    """File one cold-email reply. Records, opts out and drafts; never sends."""
    from .city import emit
    from .governance import audit
    from .routes_crm import _suppress

    email = _norm_email(data.get("lead_email") or data.get("email"))
    if not email:
        raise ValueError("sales.reply needs the lead's email (lead_email)")
    kind = classify(data.get("reply_text") or "", _txt(data.get("event_type"), 64))
    words = own_words(data.get("reply_text"))
    bid, bname = business.id, business.name
    c = _contact(db, tenant_id, bid, email, data)
    who = c.company or c.name or email
    ref = ref_for(email, data)
    if f"[{ref}]" in (c.notes or ""):
        db.commit()
        return {"ok": True, "recorded": f"already filed: {who} ({LABEL[kind]})"[:300],
                "kind": kind}
    first = _txt(data.get("first_name"), 60).split(" ")[0] if data.get("first_name") else ""
    if kind in STAGE and c.stage not in ("won",):
        if not (kind in ("not_now", "wrong_person") and c.stage in ("meeting", "proposal")):
            c.stage = STAGE[kind]
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    line = f"{day} cold email reply ({LABEL[kind]}) [{ref}]"
    if words:
        line += f": {words[:300]}"
    c.notes = ((c.notes + "\n") if c.notes else "") + line
    if kind in SUPPRESS:
        _suppress(db, tenant_id, "email", email, SUPPRESS[kind])
    drafted = None
    if kind in DRAFT:
        title = f"{BRAND} reply to {_txt(who, 120)} [{ref}] ({TAG})"
        if db.scalar(select(ContentItem.id).where(ContentItem.tenant_id == tenant_id,
                                                  ContentItem.title == title)) is None:
            subj = _txt(data.get("reply_subject"), 200) or SEQUENCE["emails"][0]["subject"]
            if not subj.lower().startswith("re:"):
                subj = f"Re: {subj}"
            db.add(ContentItem(
                tenant_id=tenant_id, business_id=bid, channel="email", kind="email",
                title=title,
                body=f"Subject: {subj}\n\n" + REPLY[kind].replace(
                    "{first_name}", first or "there"),
                hashtags=[], assets=[], status="in_review",
                review={"passed": True, "template": True, "to": email, "reply_kind": kind,
                        "their_words": words[:1000],
                        "instantly_thread": _txt(data.get("unibox_url"), 500),
                        "note": "Reply from Instantly's inbox yourself; fill the booking "
                                "link and postal address. Jackson never sends it."}))
            drafted = title
    emit(db, tenant_id, "sales.reply", from_=("system", "n8n"), payload={
        "business": bname, "kind": kind, "contact_id": str(c.id),
        "drafted": bool(drafted), "opted_out": kind in SUPPRESS,
        "label": f"{BRAND} cold email: {_txt(who, 80)} {LABEL[kind]}"})
    audit(db, tenant_id, None, "sales.reply", "Contact", c.id, kind=kind,
          opted_out=kind in SUPPRESS, drafted=bool(drafted), source=_txt(source, 80))
    db.commit()
    out = f"{who}: {LABEL[kind]}"
    if drafted:
        out += "; reply drafted in Preview"
    return {"ok": True, "recorded": out[:300], "kind": kind}


# --- sequence drafts -----------------------------------------------------------------------

def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def title(i: int, e: dict) -> str:
    return f"{SEQUENCE['name']} email {i} (day {e['day']}) ({TAG})"


def ensure_drafts(db, tenant_id) -> int:
    """The Make It Command sequence as email drafts in Preview, once. Never sent."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all())
    made = 0
    for i, e in enumerate(SEQUENCE["emails"], 1):
        t = title(i, e)
        if t in have:
            continue
        db.add(ContentItem(
            tenant_id=tenant_id, business_id=b.id, channel="email", kind="email", title=t,
            body=f"Subject: {e['subject']}\n\n{e['body']}", hashtags=[], assets=[],
            status="in_review",
            review={"passed": True, "template": True,
                    "note": "Instantly draft: you load it into Instantly yourself, business "
                            "addresses only, about 30 a day per warmed inbox; Jackson never "
                            "sends it"}))
        made += 1
    if made:
        db.flush()
    return made

"""ADR-164: the Steady Ventures founder-led pilot (re-scope of ADR-162).

For the first 14 days Steady (or his buddy) cold calls by hand and closes the first deals
himself: ONE offer, ONE niche, 20 to 30 calls a day, demo-first. Jackson gives him:
- a scored lead list from public business listings (Google Maps via Apify, after his yes
  on the cost);
- a one-page call script with objection answers;
- a demo builder checklist and a free branded demo draft per prospect (Preview only);
- a call tracker with real numbers (zeros are zeros);
- the warm lead record Steady named (status only, no research on the person).

Jackson never calls, texts, emails or charges anyone. Reps (onboarding, commissions,
training) wait until the pilot closes one paid deal.
"""

import json
from datetime import UTC, datetime

from sqlalchemy import func, select

from .marketing_plans import S_MCTB_PRICE, S_TCPA
from .models import Business, Contact, ContentItem, MemoryRecord, RevenueEntry

BUSINESS = "Steady Ventures"
STATE_KEY = "pilot:steady-ventures"
LOG_KEY = "pilot:log:steady-ventures"
TAG = "ADR-164"

OFFER = {
    "name": "AI missed-call follow-up bundle",
    "parts": [
        "Missed-call text-back: a caller who gets no answer gets a text right away (only "
        "people who just called the business)",
        "Booking: the text links to a simple booking page that fills the owner's calendar",
        "Review requests: after a finished job, the customer gets one polite ask for a "
        "Google review",
    ],
    "price": "Setup $300 to $800 plus $150 to $400 a month (ESTIMATE: you set the real "
             "price; standalone text-back tools run about $17 to $100 a month)",
    "source": S_MCTB_PRICE,
}

NICHE = {
    "name": "Home services: HVAC and plumbing contractors",
    "terms": ["HVAC contractor", "plumber"],
    "why": "They live on the phone: a missed call is a lost job, owners are on job sites "
           "all day, and every finished job is a review to ask for. Change it if you know "
           "another niche better.",
}

TARGETS = {"days": 14, "calls_per_day": [20, 30], "stop_calls": 200}
STOP_RULE = ("14 days or 200 calls with no booked consult: change the offer (Jackson "
             "proposes the new one).")
SUCCESS = "One booked consult proves the pitch; one paid deal ends the pilot and opens reps."

FIELDS = [("calls", "calls"), ("answered", "answered"), ("interested", "interested"),
          ("booked", "consults booked"), ("demos", "demos sent"), ("closed", "closed")]

SCRIPT = {
    "title": "Steady Ventures call script (one page)",
    "rules": [
        "Dial by hand. No autodialer, no recorded voice, no texts to people who didn't "
        "text or call first.",
        "If anyone says don't call, mark them Do not call right away and never call again.",
        "Say who you are and why you're calling in the first 10 seconds.",
        "No promises of results or numbers you can't show. The demo does the talking.",
    ],
    "opener": "Hi, is this the owner? This is Steady with Steady Ventures here in town. "
              "Quick one, I'll be 30 seconds: when you're on a job and the phone rings, "
              "what happens to that call?",
    "problem": "Most owners tell me it goes to voicemail and half those people call the "
               "next company on Google. Does that ever happen to you?",
    "pitch": "I set up a simple thing: when you miss a call, the caller gets a text from "
             "your business in a few seconds with a link to book. After the job, your "
             "customer gets one polite ask for a review. You don't have to do anything.",
    "demo": "I'd rather show you than tell you. Can I build you a free demo with your "
            "business name on it and send it to you? Takes me a day. Where should I send "
            "it: text or email?",
    "close": "Great. If you like the demo, we set it up in about a week. Setup is a "
             "one-time fee and then a monthly fee; I'll give you the exact number with the "
             "demo. Can we do a 15-minute look together on [day]?",
    "voicemail": "Hi, this is Steady with Steady Ventures. I build a missed-call text-back "
                 "for local contractors so calls you miss on a job don't go to the next "
                 "company. I'd like to send you a free demo with your name on it. Call me "
                 "back at [your number]. Thanks.",
    "objections": [
        {"they": "We answer every call.",
         "you": "That's great, most can't. When you're under a sink or on a roof, who picks "
                "up? The demo shows what a caller sees then. No cost to look."},
        {"they": "How much is it?",
         "you": "Setup plus a monthly fee, less than one job a month. I'll put the exact "
                "number on the demo so you see it next to what you'd get."},
        {"they": "Just send me some info.",
         "you": "Happy to. Info is boring though: can I send the demo with your business "
                "name on it instead? Text or email?"},
        {"they": "I'm busy right now.",
         "you": "Understood, that's exactly when calls get missed. When's a better 2 "
                "minutes, today after 5 or tomorrow morning?"},
        {"they": "We already have something for that.",
         "you": "Good. Does it text back the missed calls and ask for reviews after the "
                "job? If it does, you're set. If not, the demo is free to compare."},
        {"they": "Is this a robot / AI?",
         "you": "No, it's me, Steady. The text-back uses software, and every message it "
                "sends is one you approve first."},
        {"they": "Don't call me again.",
         "you": "Understood, I'll take you off my list now. Sorry to bother you. (Mark Do "
                "not call.)"},
    ],
    "source": S_TCPA,
}

DEMO_CHECKLIST = [
    "On the call, they said yes to a demo and told you where to send it (text or email).",
    "Check their public listing: business name, hours, main services, city. Nothing "
    "private.",
    "Press Draft demo on their row: Jackson writes the missed-call text, the booking "
    "page text and the review request with their name. Free (no AI cost; a template).",
    "Look at it in Preview: fix anything wrong, approve the words.",
    "Send it yourself from your phone or email. Jackson never sends it.",
    "Press Demo sent on their row, then follow up in 2 days.",
]

WARM = [{"name": "Britney Worthington", "status": "interested",
         "note": "Interested. Steady already sent a DM. Track status only: no research on "
                 "her."}]

STAGES = {  # lead button -> (contact stage, tracker fields it adds)
    "called": ("contacted", ["calls"]),
    "answered": ("contacted", ["calls", "answered"]),
    "interested": ("replied", ["interested"]),
    "booked": ("meeting", ["booked"]),
    "demo_sent": ("proposal", ["demos"]),
    "closed": ("won", ["closed"]),
    "not_now": ("lost", []),
    "do_not_call": ("lost", []),
}


def biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def _rows(db, tenant_id, key):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _note(db, tenant_id, key, content, user_id, business_id):
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=business_id, kind="project_state",
                        epistemic="fact", key=key, content=content, impact="low",
                        source_type="owner", created_by_user=user_id))


def settings(db, tenant_id) -> dict:
    rows = _rows(db, tenant_id, STATE_KEY)
    s = json.loads(rows[-1].content) if rows else {}
    return {"niche": s.get("niche") or NICHE["name"], "city": s.get("city") or "",
            "started": s.get("started")}


def save(db, tenant_id, user_id, **changes) -> dict:
    s = {**settings(db, tenant_id), **{k: v for k, v in changes.items() if v is not None}}
    for r in _rows(db, tenant_id, STATE_KEY):
        r.status = "superseded"
    b = biz(db, tenant_id)
    _note(db, tenant_id, STATE_KEY, json.dumps(s), user_id, b.id if b else None)
    db.flush()
    return s


def start(db, tenant_id, user_id) -> dict:
    s = settings(db, tenant_id)
    if not s["started"]:
        save(db, tenant_id, user_id, started=datetime.now(UTC).isoformat())
    return status(db, tenant_id)


def log(db, tenant_id, user_id, field: str, n: int = 1) -> None:
    if field not in dict(FIELDS) or n not in (1, -1):
        raise KeyError(field)
    b = biz(db, tenant_id)
    _note(db, tenant_id, LOG_KEY, json.dumps({"field": field, "n": n,
                                              "day": datetime.now(UTC).date().isoformat()}),
          user_id, b.id if b else None)
    db.flush()


def numbers(db, tenant_id) -> dict:
    """Totals and today, from Steady's own taps. Revenue from real revenue rows only."""
    total = dict.fromkeys(dict(FIELDS), 0)
    today = dict.fromkeys(dict(FIELDS), 0)
    now = datetime.now(UTC).date().isoformat()
    for r in _rows(db, tenant_id, LOG_KEY):
        d = json.loads(r.content)
        total[d["field"]] = max(0, total[d["field"]] + d["n"])
        if d["day"] == now:
            today[d["field"]] = max(0, today[d["field"]] + d["n"])
    b = biz(db, tenant_id)
    cents = 0
    if b is not None:
        cents = int(db.scalar(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0))
                              .where(RevenueEntry.tenant_id == tenant_id,
                                     RevenueEntry.business_id == b.id,
                                     RevenueEntry.kind == "actual",
                                     RevenueEntry.amount_cents > 0,
                                     RevenueEntry.source != "test")) or 0)
    return {"total": total, "today": today, "revenue_cents": cents,
            "revenue": f"${cents / 100:,.2f}"}


def status(db, tenant_id) -> dict:
    s = settings(db, tenant_id)
    n = numbers(db, tenant_id)
    t = n["total"]
    day = None
    if s["started"]:
        day = (datetime.now(UTC) - datetime.fromisoformat(s["started"])).days + 1
    paid = t["closed"] > 0 or n["revenue_cents"] > 0
    stop_hit = bool(s["started"]) and t["booked"] == 0 and (
        (day or 0) > TARGETS["days"] or t["calls"] >= TARGETS["stop_calls"])
    if not s["started"]:
        state, line = "not started", ("Not started. Pick the city, find leads, then press "
                                      "Start on the day you make the first call.")
    elif paid:
        state, line = "paid", "First paid deal closed. Reps can be switched on now."
    elif stop_hit:
        state, line = "stop rule", ("Stop rule hit: no booked consult after "
                                    f"{t['calls']} calls in {day} days. Change the offer.")
    else:
        state = f"day {min(day, TARGETS['days'])} of {TARGETS['days']}"
        line = (f"{state}: {t['calls']} of {TARGETS['stop_calls']} calls, {t['booked']} "
                f"consult(s) booked, {t['closed']} closed.")
    return {"business": BUSINESS, "exists": biz(db, tenant_id) is not None, **s,
            "day": day, "state": state, "line": line, "paid_deal": paid,
            "numbers": n, "fields": [{"key": k, "label": v} for k, v in FIELDS],
            "targets": TARGETS, "stop": STOP_RULE, "success": SUCCESS, "offer": OFFER,
            "niche_why": NICHE["why"] if s["niche"] == NICHE["name"] else "",
            "warm": warm(db, tenant_id)}


def ensure_warm(db, tenant_id) -> int:
    """The warm lead(s) Steady named, once. Status only: nothing is looked up about them."""
    from .crm import dedupe_key

    b = biz(db, tenant_id)
    if b is None:
        return 0
    made = 0
    for w in WARM:
        key = dedupe_key(w["name"], "", None, None)
        if db.scalar(select(Contact.id).where(Contact.tenant_id == tenant_id,
                                              Contact.dedupe_key == key)):
            continue
        db.add(Contact(tenant_id=tenant_id, business_id=b.id, name=w["name"], company="",
                       source_type="inbound", source_ref="Steady's own DM (he named this "
                       "warm lead)", lawful_basis="legitimate_interest", stage="replied",
                       score=0, score_detail={"warm": True, "status": w["status"],
                                              "dm_sent": True},
                       dedupe_key=key, notes=w["note"]))
        made += 1
    if made:
        db.flush()
    return made


def warm(db, tenant_id) -> list[dict]:
    b = biz(db, tenant_id)
    if b is None:
        return []
    rows = db.scalars(select(Contact).where(
        Contact.tenant_id == tenant_id, Contact.business_id == b.id,
        Contact.source_type != "public_business_listing")).all()
    return [{"id": str(c.id), "name": c.name, "stage": c.stage,
             "status": (c.score_detail or {}).get("status") or c.stage, "note": c.notes}
            for c in rows if (c.score_detail or {}).get("warm")]


def score(c: Contact, niche_terms: list[str]) -> tuple[int, list[str]]:
    """Fit for the missed-call bundle, from the public listing only."""
    d = c.score_detail or {}
    pts, why = 0, []
    if c.phone:
        pts += 30
        why.append("has a phone number to call")
    cat = (c.industry or d.get("category") or "").lower()
    if any(w.lower().split()[0] in cat for w in niche_terms):
        pts += 20
        why.append("in the niche")
    reviews = d.get("reviews")
    if isinstance(reviews, int):
        if 10 <= reviews <= 150:
            pts += 20
            why.append(f"{reviews} reviews: small but established")
        elif reviews < 10:
            pts += 10
            why.append(f"only {reviews} reviews: review requests help")
    rating = d.get("rating")
    if rating is None or (isinstance(rating, (int, float)) and rating < 4.6):
        pts += 15
        why.append("rating has room to grow" if rating is not None else "no rating yet")
    if not d.get("website") and "·" not in (c.notes or ""):
        pts += 15
        why.append("no website listed: the booking page is a clear win")
    return pts, why


def leads(db, tenant_id, limit: int = 300) -> list[dict]:
    b = biz(db, tenant_id)
    if b is None:
        return []
    s = settings(db, tenant_id)
    terms = NICHE["terms"] if s["niche"] == NICHE["name"] else [s["niche"]]
    rows = db.scalars(select(Contact).where(
        Contact.tenant_id == tenant_id, Contact.business_id == b.id,
        Contact.source_type == "public_business_listing").limit(2000)).all()
    out = []
    for c in rows:
        pts, why = score(c, terms)
        d = c.score_detail or {}
        out.append({"id": str(c.id), "name": c.name, "phone": c.phone,
                    "category": c.industry, "address": d.get("address") or "",
                    "website": d.get("website") or "", "rating": d.get("rating"),
                    "reviews": d.get("reviews"), "stage": c.stage,
                    "do_not_call": bool(d.get("do_not_call")), "score": pts, "why": why,
                    "source": c.source_ref})
    out.sort(key=lambda x: (x["do_not_call"], x["stage"] != "new", -x["score"], x["name"]))
    return out[:limit]


def mark(db, tenant_id, user_id, cid, what: str) -> dict:
    if what not in STAGES:
        raise KeyError(what)
    b = biz(db, tenant_id)
    c = db.get(Contact, cid)
    if c is None or c.tenant_id != tenant_id or b is None or c.business_id != b.id:
        raise LookupError(cid)
    stage, fields = STAGES[what]
    c.stage = stage
    d = dict(c.score_detail or {})
    if what == "do_not_call":
        d["do_not_call"] = True
    if d.get("warm"):
        d["status"] = what.replace("_", " ")
    c.score_detail = d
    for f in fields:
        log(db, tenant_id, user_id, f)
    db.flush()
    return {"id": str(c.id), "stage": c.stage, "do_not_call": bool(d.get("do_not_call"))}


def demo(db, tenant_id, cid) -> ContentItem:
    """A free branded demo draft for one prospect: a template (no AI cost), in Preview. Never
    sent by Jackson."""
    b = biz(db, tenant_id)
    c = db.get(Contact, cid)
    if c is None or c.tenant_id != tenant_id or b is None or c.business_id != b.id:
        raise LookupError(cid)
    title = f"Demo for {c.name} ({TAG})"[:200]
    have = db.scalar(select(ContentItem).where(ContentItem.tenant_id == tenant_id,
                                               ContentItem.title == title))
    if have is not None:
        return have
    name = c.name
    body = (f"Subject: Your free missed-call demo, {name}\n\n"
            f"Hi, it's Steady from Steady Ventures. Here's the demo I promised, built for "
            f"{name}.\n\n"
            f"1) A caller you miss gets this text in a few seconds:\n"
            f"\"Hi, this is {name}. Sorry we missed your call, we're on a job. You can book "
            f"a time here and we'll call you right back: [BOOKING LINK: PLACEHOLDER demo "
            f"page]\"\n\n"
            f"2) Your booking page says:\n\"Book with {name}. Pick a time that works and "
            f"tell us what you need. We confirm by text.\"\n\n"
            f"3) After a finished job, your customer gets:\n\"Thanks for choosing {name}! "
            f"If we did a good job, would you leave us a quick Google review? [REVIEW LINK: "
            f"PLACEHOLDER]\"\n\n"
            f"Setup is a one-time fee plus a monthly fee: [PRICE: you fill in before "
            f"sending]. Want to see it live for 15 minutes?\n\nSteady")
    item = ContentItem(tenant_id=tenant_id, business_id=b.id, channel="email", kind="demo",
                       title=title, body=body, hashtags=[], assets=[], status="in_review",
                       review={"passed": True, "template": True,
                               "note": "Free demo draft. You send it yourself, only to a "
                                       "prospect who said yes on the call; Jackson never "
                                       "sends it."})
    db.add(item)
    db.flush()
    return item


def script_md() -> str:
    s = SCRIPT
    out = [f"# {s['title']}", "", f"Offer: **{OFFER['name']}**. {OFFER['price']}", "",
           "## Rules", *[f"- {r}" for r in s["rules"]], "",
           "## The call", f"**Open:** {s['opener']}", "", f"**Problem:** {s['problem']}", "",
           f"**Pitch:** {s['pitch']}", "", f"**Demo:** {s['demo']}", "",
           f"**Close:** {s['close']}", "", f"**Voicemail:** {s['voicemail']}", "",
           "## Objections"]
    out += [f"- **\"{o['they']}\"** {o['you']}" for o in s["objections"]]
    out += ["", "## Demo builder checklist", *[f"{i}. {x}" for i, x in
                                                enumerate(DEMO_CHECKLIST, 1)], "",
            f"Stop rule: {STOP_RULE}", f"Success: {SUCCESS}", ""]
    return "\n".join(out)

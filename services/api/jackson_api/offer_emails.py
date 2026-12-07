"""ADR-181: cold-email sequences for the two Steady Ventures offers that had none.

The missed-call bundle already has a 3-email Instantly sequence (ADR-162). Custom builds and
the AI sales coach now get one each, in the same shape: plain text, one real detail about
the business, a free 15-minute consult, a postal address and an opt-out in every email
(CAN-SPAM), business addresses only, about 30 a day per warmed inbox (Instantly).

They are Preview drafts. Jackson never sends email; Steady loads them into Instantly
himself. No prices, results or clients are claimed; examples are real builds or DEMOs.
"""

from sqlalchemy import func, select

from .marketing_plans import S_CANSPAM, S_FTC_REVIEWS, S_INSTANTLY
from .models import Business, ContentItem

TAG = "ADR-181"
BUSINESS = "Steady Ventures"
OPT_OUT = "Reply STOP and I won't email you again."
SIGN = "Steady\nSteady Ventures\n{postal_address}"

SEQUENCES = [
    {"offer": "custom-builds", "name": "Custom builds", "who": "local businesses with one "
     "manual job that eats hours (booking, intake, quotes)", "emails": [
         {"day": 1, "subject": "The {one manual task} at {business}",
          "body": "Hi {first_name},\n\nI build small custom tools for local businesses: "
                  "booking, intake forms, quotes. I noticed {one real thing from their site "
                  "or listing}.\n\nIf there's one task you or your team repeat every day, "
                  "I'll tell you in 15 minutes whether it can be built, and what it would "
                  "take. Free: {booking_link}\n\n" + SIGN + "\n" + OPT_OUT},
         {"day": 3, "subject": "Re: the {one manual task} at {business}",
          "body": "Hi {first_name},\n\nHere's one I built: {real_build_or_demo_url} "
                  "(if it's a demo, it says DEMO on the page). You get a written scope and "
                  "price before any work starts.\n\n15 minutes: {booking_link}\n\n" + SIGN
                  + "\n" + OPT_OUT},
         {"day": 8, "subject": "Close the loop?",
          "body": "Hi {first_name},\n\nLast note from me. If a manual task ever gets "
                  "in the way, my calendar is here: {booking_link}\n\n" + SIGN + "\n"
                  + OPT_OUT},
     ]},
    {"offer": "sales-coach", "name": "AI sales coach", "who": "owners of small sales "
     "teams (2 to 20 reps) with a script", "emails": [
         {"day": 1, "subject": "Do your reps practise the script?",
          "body": "Hi {first_name},\n\nI built an AI sales coach: reps practise calls "
                  "with a roleplay and get a score on the steps of your own script they "
                  "followed. I saw {one real thing about their team or offer}.\n\nWorth a "
                  "15-minute look? {booking_link}\n\n" + SIGN + "\n" + OPT_OUT},
         {"day": 3, "subject": "Re: your reps and the script",
          "body": "Hi {first_name},\n\nHere's a short recording of a practice call and "
                  "its score (a DEMO rep): {demo_url}. Ten minutes a day per rep; you see "
                  "which steps get skipped.\n\n{booking_link}\n\n" + SIGN + "\n" + OPT_OUT},
         {"day": 8, "subject": "Close the loop?",
          "body": "Hi {first_name},\n\nLast note from me. If the team's practice comes up "
                  "later, my calendar is here: {booking_link}\n\n" + SIGN + "\n" + OPT_OUT},
     ]},
]

SOURCES = [S_CANSPAM, S_INSTANTLY, S_FTC_REVIEWS]


def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def title(seq: dict, i: int, e: dict) -> str:
    return f"{seq['name']} email {i} (day {e['day']}) ({TAG})"


def ensure_drafts(db, tenant_id) -> int:
    """Both sequences as email drafts in Preview, once. Never sent by Jackson."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all())
    made = 0
    for seq in SEQUENCES:
        for i, e in enumerate(seq["emails"], 1):
            t = title(seq, i, e)
            if t in have:
                continue
            db.add(ContentItem(
                tenant_id=tenant_id, business_id=b.id, channel="email", kind="email",
                title=t, body=f"Subject: {e['subject']}\n\n{e['body']}", hashtags=[],
                assets=[], status="in_review",
                review={"passed": True, "template": True,
                        "note": "Instantly draft: you load it into Instantly yourself, "
                                "business addresses only; Jackson never sends it"}))
            made += 1
    if made:
        db.flush()
    return made

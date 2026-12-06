"""ADR-178: the consult kit for Steady Ventures. Turns a booked consult into a proposal.

1. A one-page question sheet for the free 15-minute consult. Each answer maps to a section
   of the custom-build proposal (ADR-176), so the proposal writes itself from the notes.
2. Three follow-up emails after the consult (same day, day 3, day 8) as drafts in Preview.
   Jackson never sends email: Steady copies them into his own inbox. Prices stay [PRICE].
"""

from sqlalchemy import func, select

from .models import Business, ContentItem

TAG = "ADR-178"
BUSINESS = "Steady Ventures"

QUESTIONS = [
    ("The job today", "Proposal 1: what you told us", [
        "Walk me through the last time this went wrong. What happened?",
        "Who does it now, and how often?",
        "What happens when it's missed: a lost booking, a late reply, double entry?",
    ]),
    ("What done looks like", "Proposal 2 and 4: in scope, how we'll know it's done", [
        "If this worked perfectly, what would you stop doing?",
        "Which one part matters most if we start small?",
        "How would you check it works? (On your phone, from a customer's side, both?)",
    ]),
    ("What's not in it", "Proposal 3: out of scope", [
        "Is there anything you've heard about that you don't want right now?",
        "Do you already pay for tools we must keep (calendar, phone, website host)?",
    ]),
    ("Timing and people", "Proposal 5 and 8: timeline, what we need from you", [
        "Is there a date this needs to be live by? Why that date?",
        "Who else decides, and who will answer our questions?",
        "Can you share logins or add us to the accounts we'd need?",
    ]),
    ("Money", "Proposal 6: price (you write it; Jackson never does)", [
        "Have you set aside a budget for this, or would you like a few options?",
        "Would you rather pay once, or a smaller start plus a monthly plan?",
    ]),
]

FOLLOWUPS = [
    {"name": "Consult follow-up 1 (same day)", "subject": "Your {project}: the proposal",
     "body": "Hi {first_name},\n\nThanks for the time today. Here's what I heard: "
             "{one line in their words}.\n\nThe proposal is attached: the scope, what's not "
             "included, the dates and the price ([PRICE]). If anything reads wrong, reply "
             "and I'll fix it.\n\nSteady\nSteady Ventures\n{postal_address}"},
    {"name": "Consult follow-up 2 (day 3)", "subject": "Re: your {project}",
     "body": "Hi {first_name},\n\nChecking you got the proposal. Happy to walk through it "
             "in 10 minutes if that's easier: {booking_link}\n\nSteady\n{postal_address}"},
    {"name": "Consult follow-up 3 (day 8)", "subject": "Close the loop?",
     "body": "Hi {first_name},\n\nLast note from me on this. If the timing's wrong, no "
             "problem: reply 'later' and I'll check back when you say.\n\nSteady\n"
             "{postal_address}"},
]


def consult_md() -> str:
    out = ["# Steady Ventures: 15-minute consult sheet", "",
           "Ask, listen, write their words. Each block feeds a section of the custom-build "
           "proposal. Don't promise a price or a result on the call.", "",
           "Business: ____________  Contact: ____________  Date: ____________", ""]
    for title, feeds, qs in QUESTIONS:
        out += [f"## {title}", "", f"_Feeds: {feeds}_", ""]
        for q in qs:
            out += [f"- {q}", "  - ________________________________________"]
        out.append("")
    out += ["## Before you hang up", "",
            "- Say when the proposal will arrive (same day if you can).",
            "- Book the 10-minute walk-through now if they want one.", ""]
    return "\n".join(out)


def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def ensure_drafts(db, tenant_id) -> int:
    """The three follow-ups as email drafts in Preview, once. Never sent by Jackson."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all())
    made = 0
    for e in FOLLOWUPS:
        title = f"{e['name']} ({TAG})"
        if title in have:
            continue
        db.add(ContentItem(tenant_id=tenant_id, business_id=b.id, channel="email",
                           kind="email", title=title,
                           body=f"Subject: {e['subject']}\n\n{e['body']}", hashtags=[],
                           assets=[], status="in_review",
                           review={"passed": True, "template": True,
                                   "note": "Your email to send yourself after a consult; "
                                           "Jackson never sends it"}))
        made += 1
    if made:
        db.flush()
    return made

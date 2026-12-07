"""ADR-175: Wojo-style ad test plans, one per Steady Ventures offer.

Three offers: the AI missed-call and lead follow-up bundle, custom builds and the AI sales
coach. Each plan follows Wojo Media's public method (cited, not copied): many creatives,
small tests, kill losers fast, scale winners, judged on booked consults, not likes.

Every plan is a draft for Steady's approval. Round 1 creatives go to Preview as held drafts:
they are never posted as organic posts, and launching a paused ad test is its own yes. No
clients, results or testimonials are invented. The thresholds are starting rules for Steady
to confirm, not facts about the market. Run one offer at a time, the pilot offer first.
"""

from sqlalchemy import func, select

from .marketing_plans import S_COACH_PRICE, S_FTC_REVIEWS, S_MCTB_PRICE, S_TCPA, S_WOJO
from .models import Business, ContentItem

TAG = "ADR-175"
BUSINESS = "Steady Ventures"
LINK = "[BOOKING LINK: PLACEHOLDER until Steady pastes the Atom Labs Studio link]"
HELD = ("held: ad test creative. It is never posted as a post; launching the paused test "
        "is its own yes")

FORMATS = [
    {"key": "screen", "name": "15-second screen recording",
     "how": "Record the real thing on a test number or a demo page. No stock footage."},
    {"key": "static", "name": "Static image, one line",
     "how": "One sentence on a plain background, the offer and the button. Nothing else."},
    {"key": "selfie", "name": "Talking-head selfie (Steady, 20 to 30 seconds)",
     "how": "Steady to camera, phone in hand, one point, then the consult ask."},
]

# Starting rules (Steady confirms them). Money: $10 a day for 7 days, $70 per offer.
TEST = {
    "budget_usd": 70, "daily_usd": 10, "days": 7,
    "round_1": "Days 1 to 3: four creatives, one per angle, $2.50 a day each ($30). "
               "Same audience, same landing page, same offer: only the creative changes.",
    "kill": "Kill a creative after $10 spent with no consult request, or 1,000 "
            "impressions with no link click. Kill fast; don't wait for the week.",
    "round_2": "Days 4 to 7 ($40): 70% to the best angle, 20% to new formats of that "
               "angle, 10% to one new wild-card angle (Wojo's 70/20/10 split).",
    "scale": "A creative that books a consult at or under the target cost ([TARGET COST "
             "PER BOOKED CONSULT: Steady sets it]) for 3 days running gets 20% more budget "
             "every 3 days while the cost holds. Each raise is its own yes.",
    "stop": "$70 spent with zero booked consults: stop the test and change the offer or "
            "the landing page. Jackson proposes the change.",
    "metric": "Cost per booked consult, then paid projects. Not likes, views or clicks.",
    "refresh": "Draft four new creatives a week from the winning angle; a winner gets "
               "tired, so the next ones are always being tested.",
}

OFFERS = [
    {"key": "missed-call", "order": 1, "pilot": True,
     "offer": "AI missed-call and lead follow-up bundle",
     "audience": "Owner-run local service businesses that live on the phone: HVAC, "
                 "plumbing, salons, tattoo shops, auto repair.",
     "promise": "Every missed call and web inquiry gets a reply right away, and the "
                "customer can book a time without phoning back.",
     "price": "$300 to $800 setup plus $150 to $400 a month (ESTIMATE for Steady to "
              "confirm)",
     "angles": [
         {"key": "pain", "name": "The missed call",
          "hook": "How many calls did your shop miss last week? Most owners don't know.",
          "brief": "A phone ringing out on a busy job; then the instant text-back arriving."},
         {"key": "demo", "name": "Watch it work",
          "hook": "Call this number, hang up, and watch what happens.",
          "brief": "Screen recording of a missed call on a test number getting a text "
                   "with a booking link within seconds."},
         {"key": "objection", "name": "\"My customers don't text\"",
          "hook": "Your customers already text. The question is who texts them back first.",
          "brief": "Answer the objection plainly; the text comes only after they called "
                   "you first (no cold texts)."},
         {"key": "after-hours", "name": "After hours",
          "hook": "Your best leads text at 10pm. Who answers them?",
          "brief": "Late-night inquiry answered with a booking link; the owner sees it "
                   "booked in the morning."},
     ],
     "landing": "The one-page offer site, follow-up section, with the free 15-minute "
                "consult button.",
     "compliance": "The text-back only goes to people who called or wrote first. No cold "
                   "texts or autodialed calls (TCPA).",
     "sources": [S_MCTB_PRICE, S_TCPA]},
    {"key": "custom-builds", "order": 2, "pilot": False,
     "offer": "Custom builds (sites, booking and simple internal tools)",
     "audience": "Local businesses and small teams with one manual job that eats hours: "
                 "booking, intake forms, quotes, a simple customer portal.",
     "promise": "A fixed scope, a written price before any work, and a working build "
                "you approve step by step.",
     "price": "[PRICE] per project, quoted in writing after the free consult",
     "angles": [
         {"key": "pain", "name": "The manual job",
          "hook": "If you copy the same details into three places every day, that's a "
                  "build, not a job.",
          "brief": "Show a messy manual process next to a one-screen form doing it."},
         {"key": "demo", "name": "Real builds",
          "hook": "Here's a booking site we built for a tattoo shop.",
          "brief": "Screen recording of one of Steady's real builds (only with the "
                   "owner's OK) or a clearly labelled DEMO."},
         {"key": "objection", "name": "\"Custom means expensive and slow\"",
          "hook": "Fixed scope, written price, and you see it working before you pay the "
                  "rest.",
          "brief": "Walk through the one-page scope and proposal: what's in, what's out."},
         {"key": "curiosity", "name": "15-minute look",
          "hook": "Tell us the one task you hate doing. We'll tell you if it can be built.",
          "brief": "Steady to camera inviting a free 15-minute consult; no promises."},
     ],
     "landing": "The one-page offer site with the free 15-minute consult button; the "
                "written proposal follows the consult.",
     "compliance": "Only real builds or clearly labelled DEMOs are shown. No invented "
                   "clients, results or testimonials (FTC).",
     "sources": [S_FTC_REVIEWS]},
    {"key": "sales-coach", "order": 3, "pilot": False,
     "offer": "AI sales coach",
     "audience": "Owners of small sales teams (2 to 20 reps) who wrote a script and "
                 "can't tell who follows it.",
     "promise": "Reps practise calls with an AI roleplay and get a score on the steps "
                "of your script they followed.",
     "price": "$30 to $60 per rep a month (ESTIMATE for Steady to confirm)",
     "angles": [
         {"key": "pain", "name": "The unused script",
          "hook": "A sales script only works if the team practises it.",
          "brief": "A script in a drawer next to a rep practising it with the coach."},
         {"key": "demo", "name": "Watch a practice call",
          "hook": "Here's a rep practising an objection with the AI coach.",
          "brief": "Screen recording of a roleplay and the step-by-step score (a demo "
                   "rep, labelled DEMO)."},
         {"key": "objection", "name": "\"My reps won't use it\"",
          "hook": "Ten minutes a day, scored on your own script. That's the whole ask.",
          "brief": "Show how short a session is and what the owner sees."},
         {"key": "owner", "name": "The owner's view",
          "hook": "Know which steps your reps skip before the call goes wrong.",
          "brief": "The owner's weekly view: steps followed per rep. No revenue claims."},
     ],
     "landing": "The one-page offer site, sales coach section, with the free 15-minute "
                "consult button.",
     "compliance": "No revenue or close-rate claims. The pilot is Steady himself first; "
                   "its results stay private until they are real and typical (FTC).",
     "sources": [S_COACH_PRICE, S_FTC_REVIEWS]},
]

SOURCES = S_WOJO


def creatives(o: dict) -> list[dict]:
    """The full matrix: every angle in every format (12 per offer)."""
    return [{"id": f"{o['key']}:{a['key']}:{f['key']}", "angle": a["name"], "format": f["name"],
             "hook": a["hook"], "brief": f"{a['brief']} {f['how']}",
             "round": 1 if f["key"] == FORMATS[0]["key"] else 2}
            for a in o["angles"] for f in FORMATS]


def plans() -> list[dict]:
    out = []
    for o in sorted(OFFERS, key=lambda x: x["order"]):
        out.append({**{k: o[k] for k in ("key", "order", "pilot", "offer", "audience",
                                         "promise", "price", "landing", "compliance")},
                    "creatives": creatives(o), "test": TEST, "status": "draft",
                    "needs": "your yes to launch the paused test; nothing runs before",
                    "sources": SOURCES + o["sources"]})
    return out


def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def _title(o, a):
    return f"Ad test: {o['offer']}, {a['name']} ({TAG})"


def ensure_drafts(db, tenant_id) -> int:
    """Round 1 (one creative per angle, 4 per offer) as held drafts in Preview, once.
    Never posted, sent or launched by Jackson."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all())
    made = 0
    for o in OFFERS:
        for a in o["angles"]:
            title = _title(o, a)
            if title in have:
                continue
            body = (f"{a['hook']}\n\n{o['promise']} Free 15-minute consult:\n\n{LINK}\n\n"
                    f"Creative: {FORMATS[0]['name']}. {a['brief']}")
            db.add(ContentItem(
                tenant_id=tenant_id, business_id=b.id, channel="facebook", kind="post",
                title=title, body=body, hashtags=[], assets=[], status="in_review",
                review={"passed": True, "template": True, "held": HELD,
                        "ad_test": {"offer": o["key"], "angle": a["key"], "round": 1,
                                    "budget_usd": TEST["budget_usd"]}}))
            made += 1
    if made:
        db.flush()
    return made


def counts(db, tenant_id) -> dict:
    b = _biz(db, tenant_id)
    n = 0
    if b is not None:
        n = db.scalar(select(func.count(ContentItem.id)).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
            ContentItem.title.like(f"Ad test:%({TAG})"))) or 0
    return {"exists": b is not None, "drafts_in_preview": n, "launched": 0,
            "spent_usd": 0}


def plan_md() -> str:
    """The three test plans as one Markdown file for Steady to read or print."""
    t = TEST
    lines = ["# Steady Ventures: ad test plans (DRAFT for your yes)", "",
             "Wojo Media's public method: many creatives, small tests, kill losers fast, "
             "scale winners, judged on booked consults. Nothing runs until you say yes; "
             "run one offer at a time, the pilot offer first.", "",
             "## The rules for every offer", "",
             f"- Budget: ${t['daily_usd']} a day for {t['days']} days, ${t['budget_usd']} "
             "per offer, paused until your yes.",
             f"- Round 1: {t['round_1']}", f"- Kill: {t['kill']}",
             f"- Round 2: {t['round_2']}", f"- Scale: {t['scale']}",
             f"- Stop: {t['stop']}", f"- Judge on: {t['metric']}",
             f"- Refresh: {t['refresh']}", ""]
    for p in plans():
        lines += [f"## {p['order']}. {p['offer']}" + (" (pilot offer: test first)"
                                                       if p["pilot"] else ""), "",
                  f"- Who: {p['audience']}", f"- Promise: {p['promise']}",
                  f"- Price: {p['price']}", f"- Landing: {p['landing']}",
                  f"- Rule: {p['compliance']}", "",
                  "| # | Angle | Format | Round | Hook |", "|---|---|---|---|---|"]
        for i, c in enumerate(p["creatives"], 1):
            lines.append(f"| {i} | {c['angle']} | {c['format']} | {c['round']} | "
                         f"{c['hook'].replace('|', '/')} |")
        lines.append("")
    lines += ["## Sources", ""] + [f"- {s['title']}: {s['url']}" for s in
                                   SOURCES + [S_MCTB_PRICE, S_TCPA, S_COACH_PRICE,
                                              S_FTC_REVIEWS]]
    return "\n".join(lines) + "\n"


POST_TAG = "ADR-183"
POST_OFFERS = ("custom-builds", "sales-coach")  # the missed-call bundle has posts (ADR-162)


def ensure_posts(db, tenant_id) -> int:
    """ADR-183: organic Facebook post drafts for custom builds and the AI sales coach, one
    per angle (4 each), in Preview. Not held: they are ordinary posts. They carry the
    booking-link placeholder, so they can't go out until Steady pastes the real link and
    approves each one."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all())
    made = 0
    for o in OFFERS:
        if o["key"] not in POST_OFFERS:
            continue
        for i, a in enumerate(o["angles"], 1):
            title = f"{o['offer']} post {i}: {a['name']} ({POST_TAG})"
            if title in have:
                continue
            body = (f"{a['hook']}\n\n{o['promise']}\n\nFree 15-minute consult:\n\n{LINK}")
            db.add(ContentItem(
                tenant_id=tenant_id, business_id=b.id, channel="facebook", kind="post",
                title=title, body=body, hashtags=[], assets=[], status="in_review",
                review={"passed": True, "template": True,
                        "note": "Organic post draft; goes out only after your yes"}))
            made += 1
    if made:
        db.flush()
    return made

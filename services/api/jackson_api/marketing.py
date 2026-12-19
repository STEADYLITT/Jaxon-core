"""ADR-162: Marketing mode. The plans (marketing_plans.PLANS) become pending ideas with
their cost to execute. Home shows "What Jackson would do this week", the Steady Ventures
14-day plan card (success metric, stop rule, real counts) and the "Switch on Steady Sales
Team" checklist. Every count comes from real records; zeros show as zeros.

Nothing here posts, sends, calls or charges. The plan's drafts (posts and the Instantly
sequence) go to Preview, where Steady approves them. Email drafts can never be posted by
Jackson; Steady loads them into Instantly himself.
"""

import json
from datetime import UTC, datetime

from sqlalchemy import func, select

from .marketing_plans import PLANS, SALES_TEAM, STEADY_VENTURES
from .models import Business, ContentItem, MemoryRecord, Opportunity, RevenueEntry

SPRINT_KEY = "marketing:sprint:steady-ventures"
BOOKED_KEY = "marketing:booked:steady-ventures"
TEAM_KEY = "sales_team:"
DRAFT_TAG = "ADR-162"


def _biz(db, tenant_id, name):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == name.lower()))


def _steps(plan):
    out = []
    for s in plan["steps"]:
        p = dict(s.get("params") or {})
        if s["kind"] == "human":
            p["ask"] = s["title"]
        out.append({"kind": s["kind"], "title": s["title"], "params": p})
    return out


def brief(plan) -> str:
    """The plain-words summary shown on the idea."""
    return (f"{plan['goal']} Audience: {plan['audience']} Funnel: {plan['funnel']} "
            f"Cost to execute: ${plan['cost']['usd']} ({plan['cost']['what']}).")


def _fields(plan) -> dict:
    return {"title": plan["title"], "category": plan["line"], "summary": brief(plan),
            "scores": {"kind": "marketing_plan", "probability": None, "order": plan["order"],
                       "reason": "no data yet: this plan makes the first numbers",
                       "next_step": plan["steps"][0]["title"],
                       "plan": {"steps": _steps(plan), "budget_usd": plan["cost"]["usd"],
                                "days": (plan.get("sprint") or {}).get("days") or 14},
                       "marketing": {k: plan[k] for k in (
                           "goal", "audience", "offers", "ladder", "funnel", "channels",
                           "calendar", "hooks", "funnels", "ads", "lead_magnets", "outreach",
                           "partners", "scale", "compliance", "sprint", "cost")}},
            "brief": brief(plan),
            "sources": [{"fact": s["title"], "url": s["url"], "kind": "source"}
                        for s in plan["sources"]]}


def ensure(db, tenant_id) -> int:
    """Each plan as a pending idea (once). A plan idea Steady hasn't executed yet follows
    the plan as it is now (Dec 18: the webinar came out of the class plan). Returns how many
    were added."""
    added = 0
    for plan in PLANS:
        key = f"idea:marketing:{plan['key']}"
        f = _fields(plan)
        have = db.scalar(select(Opportunity).where(Opportunity.tenant_id == tenant_id,
                                                   Opportunity.dedupe_key == key))
        if have is not None:
            if have.status == "new" and (have.title != f["title"]
                                         or have.summary != f["summary"]):
                for k, v in f.items():
                    setattr(have, k, v)
            continue
        b = _biz(db, tenant_id, plan["business"])
        if b is None:  # a plan belongs to a real business of Steady's; none here, no plan
            continue
        db.add(Opportunity(
            tenant_id=tenant_id, business_id=b.id, dedupe_key=key, **f,
            score=100 - plan["order"], uncertainty=1.0, economics=None, status="new",
            created_by="run", source_ref=DRAFT_TAG))
        added += 1
    if added:
        db.flush()
    return added


def ensure_drafts(db, tenant_id, user_id=None) -> int:
    """Steady Ventures' first drafts in Preview: the week's posts and the Instantly
    sequence. Template drafts from the plan (placeholders marked); never posted or sent by
    Jackson."""
    b = _biz(db, tenant_id, STEADY_VENTURES["business"])
    if b is None:
        return 0
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all())
    made = 0
    posts = [h for h in STEADY_VENTURES["hooks"][:3]]
    for i, hook in enumerate(posts):
        title = f"Steady Ventures post {i + 1} ({DRAFT_TAG})"
        if title in have:
            continue
        body = (f"{hook}\n\nSteady Ventures builds booking sites and missed-call follow-up "
                "for local businesses. Free 15-minute look at how you book customers today:"
                "\n\n[BOOKING LINK: PLACEHOLDER until Steady pastes the Atom Labs Studio "
                "link]")
        db.add(ContentItem(tenant_id=tenant_id, business_id=b.id, channel="facebook",
                           kind="post", title=title, body=body, hashtags=[], assets=[],
                           status="in_review", review={"passed": True, "template": True}))
        made += 1
    for e in STEADY_VENTURES["outreach"]:
        title = f"{e['name']} ({DRAFT_TAG})"
        if title in have:
            continue
        body = f"Subject: {e['subject']}\n\n{e['body']}"
        db.add(ContentItem(tenant_id=tenant_id, business_id=b.id, channel="email",
                           kind="email", title=title, body=body, hashtags=[], assets=[],
                           status="in_review",
                           review={"passed": True, "template": True,
                                   "note": "Instantly draft: you load it into Instantly "
                                           "yourself; Jackson never sends it"}))
        made += 1
    if made:
        db.flush()
    return made


def _mem(db, tenant_id, key):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())).all()


def _note(db, tenant_id, key, content, user_id, business_id=None):
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=business_id, kind="project_state",
                        epistemic="fact", key=key, content=content, impact="low",
                        source_type="owner", created_by_user=user_id))


def start_sprint(db, tenant_id, user_id) -> dict:
    if _mem(db, tenant_id, SPRINT_KEY):
        return sprint(db, tenant_id)
    b = _biz(db, tenant_id, STEADY_VENTURES["business"])
    _note(db, tenant_id, SPRINT_KEY, json.dumps({"started": datetime.now(UTC).isoformat()}),
          user_id, b.id if b else None)
    db.flush()
    return sprint(db, tenant_id)


def log_booked(db, tenant_id, user_id, who: str) -> dict:
    """Steady records a booked consult (the calendar is Atom Labs Studio's, not ours)."""
    b = _biz(db, tenant_id, STEADY_VENTURES["business"])
    _note(db, tenant_id, BOOKED_KEY, (who or "a booked consult")[:200], user_id,
          b.id if b else None)
    db.flush()
    return sprint(db, tenant_id)


def sprint(db, tenant_id) -> dict:
    """The Steady Ventures 14-day card. Real counts only."""
    sv = STEADY_VENTURES
    b = _biz(db, tenant_id, sv["business"])
    rows = _mem(db, tenant_id, SPRINT_KEY)
    started = json.loads(rows[-1].content)["started"] if rows else None
    day = None
    if started:
        day = (datetime.now(UTC) - datetime.fromisoformat(started)).days + 1
    booked = len(_mem(db, tenant_id, BOOKED_KEY))
    paid = 0
    if b is not None:
        paid = db.scalar(select(func.count(RevenueEntry.id)).where(
            RevenueEntry.tenant_id == tenant_id, RevenueEntry.business_id == b.id,
            RevenueEntry.kind == "actual", RevenueEntry.amount_cents > 0,
            RevenueEntry.source != "test")) or 0
    drafts = waiting = 0
    if b is not None:
        from .preview import approved

        items = db.scalars(select(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id)).all()
        drafts = len(items)
        waiting = sum(1 for c in items if c.status in ("draft", "in_review", "approved")
                      and not approved(c))
    posted = 0
    if b is not None:
        posted = db.scalar(select(func.count(ContentItem.id)).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
            ContentItem.status == "published")) or 0
    state = ("not started" if not started else
             "success" if booked and paid else
             "stop rule" if day and day > sv["sprint"]["days"] and not booked else
             f"day {min(day, sv['sprint']['days'])} of {sv['sprint']['days']}")
    return {"business": sv["business"], "exists": b is not None, "started": started,
            "day": day, "days": sv["sprint"]["days"], "state": state,
            "metric": sv["sprint"]["metric"], "stop": sv["sprint"]["stop"],
            "numbers": {"posts_out": posted, "drafts": drafts, "drafts_waiting": waiting,
                        "booked_calls": booked, "paid_projects": paid},
            "line": ("Not started. Press Start when you've pasted the booking link." if not
                     started else f"{state}: {booked} booked call(s), {paid} paid "
                     "project(s) so far.")}


def team(db, tenant_id) -> dict:
    """The Switch on Steady Sales Team checklist. It has not been used: zeros are zeros."""
    done = {r.key.removeprefix(TEAM_KEY) for r in db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{TEAM_KEY}%"),
        MemoryRecord.status == "active")).all()}
    steps = [{**s, "done": s["key"] in done} for s in SALES_TEAM]
    from .pilot import status as pilot_status

    deferred = not pilot_status(db, tenant_id)["paid_deal"]  # ADR-164: reps after a paid deal
    return {"steps": steps, "done": sum(s["done"] for s in steps), "total": len(steps),
            "deferred": deferred,
            "deferred_why": "Rep onboarding, commissions and training wait until the "
                            "founder-led pilot closes one paid deal." if deferred else "",
            "numbers": {"reps": 0, "callers": 0, "leads": 0, "booked_by_reps": 0,
                        "deals": 0, "pilot_sessions": 0},
            "note": "Steady Sales Team hasn't been used yet. These are real zeros. Nothing "
                    "here calls, texts or emails anyone."}


def tick(db, tenant_id, user_id, key: str, on: bool) -> dict:
    if key not in {s["key"] for s in SALES_TEAM}:
        raise KeyError(key)
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{TEAM_KEY}{key}",
        MemoryRecord.status == "active")).all()
    if on and not rows:
        _note(db, tenant_id, f"{TEAM_KEY}{key}", "done", user_id)
    if not on:
        for r in rows:
            r.status = "superseded"
    db.flush()
    return team(db, tenant_id)


def this_week(db, tenant_id) -> dict:
    """What Jackson would do this week (Steady Ventures first), from the plan and the
    real state. Each item says whether it waits on Steady."""
    from .pilot import status as pilot_status

    s = sprint(db, tenant_id)
    p = pilot_status(db, tenant_id)
    t = p["numbers"]["total"]
    items = []
    if not p["city"]:  # ADR-164: the founder-led pilot comes first
        items.append({"who": "you", "what": "Pick the pilot city on the Steady Ventures "
                      "pilot card"})
    if not p["started"]:
        items.append({"who": "you", "what": "Approve the lead search cost, then press Start "
                      "on the day you make the first call"})
    items.append({"who": "you", "what": f"Call 20 to 30 businesses a day with the one-page "
                  f"script ({t['calls']} calls logged so far)"})
    for w in p["warm"]:
        items.append({"who": "you", "what": f"Follow up with {w['name']} (warm lead: "
                      f"{w['status']})"})
    items += [{"who": "jackson", "what": x} for x in (
        "Keep the lead list scored (public listings only) and mark Do not call right away",
        "Draft a free branded demo for each prospect who says yes on a call (you send it)",
        "Track calls, answers, interest, consults, demos and closes: real numbers only",
        f"Watch the stop rule: {p['stop']}")]
    from .booking import link as booking_link  # ADR-184: one link fills every draft
    from .booking import waiting as booking_waiting

    if booking_link(db, tenant_id) is None:
        items.append({"who": "you", "what": "Paste your booking link on the sales kit card "
                      f"({booking_waiting(db, tenant_id)} draft(s) wait for it)"})
    from .booking import ADDRESS, address  # ADR-185

    if address(db, tenant_id) is None and booking_waiting(db, tenant_id, ADDRESS):
        items.append({"who": "you", "what": "Type your mailing address on the sales kit card "
                      f"({booking_waiting(db, tenant_id, ADDRESS)} email draft(s) need it; "
                      "the law asks for one in every sales email)"})
    from .portfolio import slots as demo_slots  # ADR-180: the demos only Steady can name

    demos = demo_slots(db, tenant_id)
    filled = sum(d["filled"] for d in demos)
    if filled < len(demos):
        items.append({"who": "you", "what": f"Fill in your Base44 demos on the sales kit card "
                      f"({filled} of {len(demos)} done): name and link; each is shown as a "
                      "DEMO"})
    if s["numbers"]["drafts_waiting"]:
        items.append({"who": "you", "what": f"Later: {s['numbers']['drafts_waiting']} "
                      "Steady Ventures draft(s) wait in Preview (posts and Instantly emails)"})
    return {"title": "What Jackson would do this week", "focus": STEADY_VENTURES["business"],
            "items": items, "order": [p["title"] for p in PLANS]}


def site_html(booking_link: str | None = None, examples: list[str] | None = None,
              demos: list[dict] | None = None) -> str:
    """The one-page Steady Ventures offer site, as an unpublished draft. Only Steady's real
    builds as examples; placeholders are marked until he sends the links. ADR-179: the demos
    Steady filled in (ADR-177) are listed separately, each labelled DEMO."""
    from html import escape

    from .portfolio import DEMO_LINE

    sv = STEADY_VENTURES
    link = booking_link or "#booking-link-placeholder"
    ex = examples or ["[EXAMPLE: tattoo shop site, URL from Steady]",
                      "[EXAMPLE: Lana McKenna site, URL from Steady]"]
    offers = "".join(
        f"<section class=o><h2>{escape(o['name'])}</h2><p>{escape(o['what'])}</p>"
        f"<p class=p>{escape(o['price'])}</p></section>" for o in sv["offers"])
    exs = "".join(f"<li>{escape(e)}</li>" for e in ex)
    shown = [d for d in (demos or []) if d.get("filled")]
    demo_html = ""
    if shown:
        demo_html = ("<h2>Demos</h2><p class=p>" + escape(DEMO_LINE) + "</p><ul>" + "".join(
            f"<li><b>DEMO</b>: <a href=\"{escape(d['url'])}\" rel=\"nofollow noopener\">"
            f"{escape(d['name'])}</a>" + (f". {escape(d['what'])}" if d["what"] else "")
            + "</li>" for d in shown) + "</ul>")
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta name=robots content="noindex,nofollow"><title>Steady Ventures</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;margin:0;color:#14171c;background:#fafbfc}}
main{{max-width:760px;margin:auto;padding:24px 16px}}h1{{font-size:2rem;line-height:1.2}}
.o{{background:#fff;border:1px solid #e3e7ee;border-radius:12px;padding:14px 16px;margin:12px 0}}
.p{{color:#5b6573;font-size:.9rem}}a.b{{display:inline-block;background:#0b5cff;color:#fff;
padding:12px 18px;border-radius:10px;text-decoration:none;font-weight:600}}
.draft{{background:#fff3cd;padding:8px 12px;border-radius:8px;font-size:.9rem}}</style></head>
<body><main><p class=draft>DRAFT preview, not published. Prices are ESTIMATES for Steady to
confirm.</p>
<h1>Booking sites and AI follow-up for local businesses</h1>
<p>Steady Ventures builds a fast website that books the appointment, answers missed calls
and new inquiries right away, and keeps your social posts going, with you approving every
post.</p>
<p><a class=b href="{escape(link)}">Book a free 15-minute consult</a></p>
{offers}
<h2>Real builds</h2><ul>{exs}</ul>
{demo_html}
<p class=p>No contracts to start. We only show work we really did.</p>
<p><a class=b href="{escape(link)}">Book a free 15-minute consult</a></p>
</main></body></html>"""

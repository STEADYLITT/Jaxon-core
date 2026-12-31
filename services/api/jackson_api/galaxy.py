"""ADR-254: Jackson's Galaxy, one view of the CEO brain and all seven legs.

Steady (Dec 18): "this needs to be like top of the line so I can promote this", and each leg
should be a leg agent with three sub-legs under it ("Research = one managing ideas,
competitors and trends"). This module reads the seven leg boards that already exist
(ADR-247 to ADR-253) and arranges their 47 agents as Jackson (the core), seven legs (each
led by its Lead agent) and three sub-legs per leg (his whiteboard, Dec 17), with the agents
that do each sub-leg's work under it.

Nothing here is invented: every name, switch, key state and draft count comes from the leg's
own `board()`, and a "fire" is a real row an agent wrote (a draft in Preview or a saved
report) with its own timestamp. It reads only; it switches, runs, sends or spends nothing.
The console's Galaxy tab draws it in 3D (galaxyscene.js) with the same data as a plain list.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from .models import ContentItem, MemoryRecord

log = logging.getLogger(__name__)

TAG = "ADR-254"
FIRE_DAYS = 7  # fires shown: what the agents wrote in the last week
FIRE_CAP = 60  # fires listed and replayed
FIRE_COUNT_CAP = 500  # rows read per leg to count the week (the chart and the KPI)

# The seven legs in the order money moves (his whiteboard): find it, package it, get
# attention, close it, deliver it, keep them, count it. Each leg: its Lead (the leg agent)
# and three sub-legs, each with the agents that do that sub-leg's work. Every agent of the
# leg's module appears exactly once (tests check it).
LEGS = [
    {"key": "research", "name": "Research", "module": "research_team", "adr": "ADR-249",
     "color": "#ff5e7e", "lead": "lead", "mission": "Finds what people want and scores ideas "
     "before money goes in.",
     "subs": [
         {"key": "trends", "name": "Trends", "agents": ["trend_scout"]},
         {"key": "competitors", "name": "Competitors", "agents": ["competitor_watcher"]},
         {"key": "ideas", "name": "Ideas", "agents": ["pain_miner", "idea_scorer"]},
     ]},
    {"key": "offers", "name": "Offers", "module": "offers_team", "adr": "ADR-250",
     "color": "#ff8a3d", "lead": "lead", "mission": "Turns what sells into an offer, a page "
     "and a checkout.",
     "subs": [
         {"key": "offer_sheets", "name": "Offer sheets", "agents": ["offer_writer"]},
         {"key": "pages", "name": "Pages", "agents": ["page_builder"]},
         {"key": "checkout", "name": "Checkout", "agents": ["checkout_builder"]},
     ]},
    {"key": "marketing", "name": "Marketing", "module": "marketing_team", "adr": "ADR-247",
     "color": "#ff4fd8", "lead": "lead", "mission": "Gets attention: ads, emails and "
     "content for every offer.",
     "subs": [  # ADR-258: research comes first for every offer
         {"key": "research", "name": "Research", "agents": ["offer_researcher"]},
         {"key": "ads", "name": "Ads & landing page", "agents": ["ad_launcher",
                                                                 "ad_optimizer",
                                                                 "page_writer"]},
         {"key": "emails", "name": "Emails & DMs", "agents": ["newsletter", "dm_setter"]},
         {"key": "content", "name": "Content", "agents": ["copywriter", "video_maker",
                                                          "veo_video", "motion_maker",
                                                          "clip_cutter", "social_poster"]},
     ]},
    {"key": "sales", "name": "Sales", "module": "sales_team", "adr": "ADR-248",
     "color": "#ffc85c", "lead": "lead", "mission": "Turns interest into booked calls and "
     "paid orders.",
     "subs": [
         {"key": "cold_email", "name": "Cold email", "agents": [
             "lead_list_builder", "lead_cleaner", "cold_emailer", "reply_sorter",
             "reply_writer"]},
         {"key": "booking", "name": "Booking calls", "agents": [
             "call_booker", "call_prep", "callback_caller"]},
         {"key": "checkout", "name": "Checkout", "agents": ["checkout_sender"]},
     ]},
    {"key": "delivery", "name": "Delivery", "module": "delivery_team", "adr": "ADR-251",
     "color": "#4dffa6", "lead": "lead", "mission": "Gets every buyer in, set up and "
     "answered.",
     "subs": [
         {"key": "onboarding", "name": "Onboarding", "agents": ["welcome", "intake"]},
         {"key": "access", "name": "Access", "agents": ["access"]},
         {"key": "support", "name": "Support", "agents": ["support", "status"]},
     ]},
    {"key": "retention", "name": "Retention", "module": "retention_team", "adr": "ADR-252",
     "color": "#a47bff", "lead": "lead", "mission": "Keeps members, brings them back and "
     "offers the next step.",
     "subs": [
         {"key": "upsell", "name": "Upsell", "agents": ["upsell"]},
         {"key": "followup", "name": "Follow-up", "agents": ["followup", "churn", "winback"]},
         {"key": "community", "name": "Community", "agents": ["community", "review"]},
     ]},
    {"key": "data", "name": "Data", "module": "data_team", "adr": "ADR-253",
     "color": "#4d8dff", "lead": "lead", "mission": "Counts the money, the ad spend and "
     "what converts, from real rows only.",
     "subs": [
         {"key": "revenue", "name": "Revenue", "agents": ["revenue", "report_writer"]},
         {"key": "ad_spend", "name": "Ad spend", "agents": ["ad_spend", "alarm"]},
         {"key": "converting", "name": "Converting", "agents": ["funnel"]},
     ]},
]
BY_LEG = {leg["key"]: leg for leg in LEGS}

# Which agent wrote a draft, from the draft's own review tag (each leg tags its drafts its
# own way; these mirror the legs' boards).
MARKETING_PIECE = {"facebook post": "copywriter", "x post": "copywriter",
                   "video brief": "video_maker", "DM script": "dm_setter",
                   "ad idea": "ad_launcher", "newsletter": "newsletter",
                   # ADR-258: the offer pipeline's pieces
                   "email": "newsletter", "landing page": "page_writer",
                   "instagram post": "copywriter", "linkedin post": "copywriter",
                   "ugc script": "video_maker", "veo video": "veo_video",
                   "motion video": "motion_maker"}  # ADR-261
SALES_PIECE = {"lead_list": "lead_list_builder", "nudge": "call_booker",
               "brief": "call_prep", "checkout": "checkout_sender"}
OFFERS_PIECE = {"sheet": "offer_writer", "page": "page_builder",
                "checkout": "checkout_builder"}


def _module(name: str):
    import importlib

    return importlib.import_module(f".{name}", __package__)


def _board(db, tenant_id, leg: dict, owner: bool) -> dict:
    mod = _module(leg["module"])
    if leg["key"] == "delivery":
        return mod.board(db, tenant_id, owner=owner)
    return mod.board(db, tenant_id)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat()


def _draft_agent(leg: str, review: dict) -> str | None:
    tag = (review or {}).get("agent")
    if not tag:
        return None
    if leg == "marketing":
        return MARKETING_PIECE.get(tag)
    if leg == "sales":
        return SALES_PIECE.get(tag)
    if leg == "offers":
        return OFFERS_PIECE.get(tag)
    return tag  # delivery and retention tag drafts with the agent's own key


def fires(db, tenant_id, now: datetime | None = None, cap: int | None = FIRE_CAP) -> list[dict]:
    """What the agents actually wrote in the last week, newest first: drafts they put in
    Preview (Marketing, Sales, Offers, Delivery, Retention) and the reports Research and
    Data saved. Each fire names its leg, its agent and when."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=FIRE_DAYS)
    out: list[dict] = []
    from .mode import parked_leg

    for leg in LEGS:
        if parked_leg(leg["key"]):  # ADR-258
            continue
        mod = _module(leg["module"])
        first = getattr(mod, "PREFIX", None)
        try:
            for prefix in ([first] if first else []) + list(getattr(mod, "EXTRA_PREFIXES",
                                                                     ())):
                rows = db.execute(select(ContentItem.title, ContentItem.review,
                                         ContentItem.created_at).where(
                    ContentItem.tenant_id == tenant_id,
                    ContentItem.title.like(f"{prefix} %"),
                    ContentItem.created_at >= since)
                    .order_by(ContentItem.created_at.desc()).limit(FIRE_COUNT_CAP)).all()
                for title, review, at in rows:
                    agent = _draft_agent(leg["key"], review)
                    if agent:
                        out.append({"leg": leg["key"], "agent": agent, "at": _iso(at),
                                    "what": "draft",
                                    "title": _plain(title, prefix)})
            report = getattr(mod, "REPORT", None)
            if report:
                rows = db.execute(select(MemoryRecord.created_at).where(
                    MemoryRecord.tenant_id == tenant_id,
                    MemoryRecord.key.like(f"{report}%"),
                    MemoryRecord.created_at >= since)
                    .order_by(MemoryRecord.created_at.desc()).limit(FIRE_COUNT_CAP)).all()
                who = "lead" if leg["key"] == "research" else "report_writer"
                out.extend({"leg": leg["key"], "agent": who, "at": _iso(at),
                            "what": "report", "title": f"{leg['name']} report"}
                           for (at,) in rows)
        except Exception:  # noqa: BLE001 - one leg's history never hides the galaxy
            log.exception("galaxy: couldn't read %s fires", leg["key"])
    out.sort(key=lambda f: f["at"] or "", reverse=True)
    return out[:cap] if cap else out


def _plain(title: str | None, prefix: str) -> str:
    """A draft's title without the leg's tag, cut to fit one line."""
    t = (title or "")[len(prefix):].strip(" -:·")
    return t[:90] or "draft"


def _key_names(keys) -> list[str]:
    """Key NAMES only: boards give {"name", "set"} pairs or plain names, never values."""
    return [str(k.get("name", "")) if isinstance(k, dict) else str(k) for k in keys or []]


def _agent(a: dict, last: str | None) -> dict:
    keys = a.get("keys") or []
    missing = _key_names(a.get("keys_missing"))
    missing += [k["name"] for k in keys if isinstance(k, dict) and not k.get("set")
                and k.get("name") not in missing]
    return {"key": a["key"], "name": a["name"], "brain": a.get("brain", ""),
            "job": a.get("job", ""), "auto": a.get("auto"), "on": bool(a.get("on")),
            "state": a.get("state", "off"), "can_switch": bool(a.get("can_switch")),
            "keys": _key_names(keys), "keys_missing": missing,
            "needs": [str(n) for n in a.get("needs") or []],
            "waiting": int(a.get("waiting") or 0), "last_fired": last}


def galaxy(db, tenant_id, owner: bool = True, now: datetime | None = None) -> dict:
    """Jackson at the core, seven legs, each a Lead and three sub-legs with their agents."""
    now = now or datetime.now(UTC)
    week = fires(db, tenant_id, now, cap=None)
    fired = week[:FIRE_CAP]
    last: dict[tuple[str, str], str] = {}
    for f in week:
        last.setdefault((f["leg"], f["agent"]), f["at"])
    from .mode import marketing_only, parked_leg

    legs = []
    for leg in LEGS:
        if parked_leg(leg["key"]):  # ADR-258: marketing-only; parked legs stay in code
            continue
        row = {"key": leg["key"], "name": leg["name"], "adr": leg["adr"],
               "color": leg["color"], "mission": leg["mission"], "lead": None, "subs": [],
               "totals": {"agents": 0, "on": 0, "waiting": 0}, "error": None}
        try:
            b = _board(db, tenant_id, leg, owner)
        except Exception as e:  # noqa: BLE001 - one broken leg never hides the others
            log.exception("galaxy: couldn't read the %s board", leg["key"])
            db.rollback()
            row["error"] = f"couldn't read this leg ({type(e).__name__})"
            legs.append(row)
            continue
        agents = {a["key"]: a for a in b.get("agents", [])}

        def one(k, leg_key=leg["key"], agents=agents):
            a = agents.get(k)
            return _agent(a, last.get((leg_key, k))) if a else None

        row["lead"] = one(leg["lead"])
        for s in leg["subs"]:
            row["subs"].append({"key": s["key"], "name": s["name"],
                                "agents": [x for x in (one(k) for k in s["agents"]) if x]})
        every = [row["lead"], *[x for s in row["subs"] for x in s["agents"]]]
        every = [x for x in every if x]
        row["totals"] = {"agents": len(every), "on": sum(1 for x in every if x["on"]),
                         "waiting": sum(x["waiting"] for x in every)}
        legs.append(row)
    total_agents = sum(r["totals"]["agents"] for r in legs)
    return {
        "tag": TAG, "now": _iso(now),
        "jackson": ({"name": "Jackson", "role": "Marketing agency",
                     "line": "Put an offer in and his Marketing team works it: research, "
                             "ads, emails, a landing page and content."}
                    if marketing_only() else
                    {"name": "Jackson", "role": "CEO brain",
                     "line": "Comes up with business ideas and creates business "
                             "opportunities. Every leg reports to him."}),
        "mode": "marketing" if marketing_only() else "full",
        "legs": legs,
        "fires": fired,
        "week_at": [f["at"] for f in week if f["at"]],
        "totals": {"legs": len(legs), "subs": sum(len(r["subs"]) for r in legs),
                   "agents": total_agents,
                   "on": sum(r["totals"]["on"] for r in legs),
                   "waiting": sum(r["totals"]["waiting"] for r in legs),
                   "fires_week": len(week),
                   "last_fire": fired[0]["at"] if fired else None},
        "note": "Every agent here is a real Jackson agent with its real switch. A light beam "
                "means that agent wrote something (a draft or a report). Nothing posts, "
                "sends or spends without your yes.",
    }

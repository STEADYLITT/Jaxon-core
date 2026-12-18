"""Jackson's CEO board (ADR-240): one screen for Steady's "AI CEO and CFO" ask (Dec 15).

What it shows, all read from real rows (nothing estimated, nothing invented):
1. Pitches: Jackson's ranked ideas, said the Jarvis way ("Hey Steady, ..."), each with a
   verdict: BEST (the top idea with odds of 60% or more), GOOD (40% or more), SKIP (under
   40%), or UNSCORED. The odds and the reason are the scan's own, saved on the idea.
   Real-estate BUY deals from the daily run are pitched too, in their own words.
2. Hands: every connection, LIVE / MOCK / ERROR, with what stops working without it.
   Names only, never values.
3. One list of what Jackson still needs from Steady, across every launch, deduplicated.
   Rows Jackson can check himself say so (the kit sweep checks them every 10 minutes).
4. Businesses as workflows: Idea -> Hands -> Approved -> Running -> Results, with the
   company agents (ADR-067) that did the work in the last 7 days, the latest jobs, and
   the real posts (platform and post id: no link is made up).
5. How many things wait on Steady's yes, and whether the daily ideas scan is on.

Reading this changes nothing. Approving, connecting and posting stay where they were.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from . import connections as C
from . import idea_launch as K
from .models import ContentItem, Launch, LaunchStep, MemoryRecord, Opportunity, Task, WorkflowRun

BEST_AT, GOOD_AT = 60.0, 40.0
PITCHES = 8
STAGES = ("idea", "hands", "approved", "running", "results")


def _first_sentence(text: str | None, limit: int = 220) -> str:
    t = (text or "").strip().replace("\n", " ")
    if not t:
        return ""
    cut = t.split(". ")[0].rstrip(".")
    return (cut[:limit - 1] + "…") if len(cut) > limit else cut


def verdict(score: float | None, top: bool) -> tuple[str, str]:
    if score is None:
        return "UNSCORED", "the scan hasn't put odds on this one yet"
    if score >= BEST_AT and top:
        return "BEST", f"highest odds on the board ({score:.0f}%)"
    if score >= GOOD_AT:
        return "GOOD", f"worth a test ({score:.0f}% odds)"
    return "SKIP", f"odds under {GOOD_AT:.0f}% ({score:.0f}%)"


def pitches(db, tenant_id, kits: dict) -> list[dict]:
    rows = db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.status != "rejected")
        .order_by(Opportunity.score.desc().nulls_last(), Opportunity.created_at.desc())
        .limit(PITCHES)).all()
    out, best_given = [], False
    for o in rows:
        s = o.scores or {}
        score = float(o.score) if o.score is not None else None
        call, why = verdict(score, top=not best_given)
        best_given = best_given or call == "BEST"
        kit = kits.get(str(o.id))
        if kit is not None:
            call, why = "IN PROGRESS", f"launch kit is {kit['status']}"
        words = [f"Hey Steady, {o.title.rstrip('.')}."]
        if _first_sentence(o.summary):
            words.append(_first_sentence(o.summary) + ".")
        if score is not None:
            words.append(f"I put the odds at {score:.0f}%"
                         + (f": {_first_sentence(s.get('reason'), 160)}." if s.get("reason")
                            else "."))
        if s.get("next_step"):
            words.append(f"Next step: {_first_sentence(s['next_step'], 160)}.")
        out.append({"id": str(o.id), "title": o.title, "line": o.category, "score": score,
                    "verdict": call, "why": why, "say": " ".join(words),
                    "status": o.status, "sources": (o.sources or [])[:3],
                    "found_at": o.created_at.isoformat() if o.created_at else None,
                    "kit": kit["status"] if kit else None})
    return out


def deal_pitches(db, tenant_id) -> list[dict]:
    """Real-estate BUYs from the daily run (ADR-228/234), in the verdict's own line."""
    try:
        from . import simple

        cards = simple.board(db, tenant_id).get("best") or []
    except Exception:  # noqa: BLE001 - the RE board has its own tab; never break this one
        return []
    out = []
    for c in cards:
        if c.get("call") != "BUY":
            continue
        out.append({"id": c["id"], "address": c["address"], "county": c.get("county"),
                    "verdict": "BUY", "say": f"Hey Steady, deal at {c['address']}. "
                    f"{c.get('line') or ''}".strip(), "max_offer": c.get("max_offer"),
                    "est_profit": c.get("est_profit"), "sale_in": c.get("sale_in"),
                    "confidence": c.get("confidence")})
    return out


def hands(db, tenant_id) -> list[dict]:
    from .routes_connections import _last_tests

    last = _last_tests(db, tenant_id)
    out = []
    for c in C.CONNECTORS:
        s = C.status(c, last.get(c.id))
        if not s["built"]:
            continue
        out.append({"id": c.id, "name": c.name, "mode": s["mode"], "missing": s["missing"],
                    "without": c.without or "",
                    "last_test": (s["last_test"] or {}).get("at")})
    order = {"ERROR": 0, "MOCK": 1, "LIVE": 2}
    return sorted(out, key=lambda h: (order[h["mode"]], h["name"]))


def needs_from_steady(kits: list[dict]) -> list[dict]:
    """Every open required row across open kits, one line each (deduplicated by row)."""
    seen: dict[str, dict] = {}
    for k in kits:
        if k.get("status") not in ("needs", "ready", "setup", "running"):
            continue
        for r in k["needs"]:
            if not r["required"] or r["status"] == "verified":
                continue
            item = seen.get(r["key"])
            if item is None:
                names = r.get("railway") or []
                item = seen[r["key"]] = {
                    "key": r["key"], "title": r["title"], "kind": r["kind"],
                    "why": r.get("why") or "", "steps": r.get("steps") or [],
                    "railway": [{"name": n, "set": bool(K.os.environ.get(n))} for n in names],
                    "jackson_checks_it": bool(K._auto_vars(r)),
                    "last_check": (r.get("last_check") or {}).get("message"),
                    "status": r["status"], "for": []}
            item["for"].append({"kit": k["id"], "title": k["title"]})
    return list(seen.values())


def _jobs_for(db, tenant_id, launch_id, since) -> dict:
    lid = uuid.UUID(launch_id)
    runs = db.scalars(select(WorkflowRun.id).where(
        WorkflowRun.tenant_id == tenant_id, WorkflowRun.launch_id == lid)).all()
    if not runs:
        return {"done": 0, "failed": 0, "running": 0, "queued": 0, "waiting": 0,
                "agents": [], "latest": []}
    counts = dict(db.execute(select(Task.status, func.count()).where(
        Task.run_id.in_(runs), Task.updated_at >= since).group_by(Task.status)).all())
    kinds = db.execute(select(Task.kind, func.count()).where(
        Task.run_id.in_(runs), Task.updated_at >= since - timedelta(days=6))
        .group_by(Task.kind)).all()
    return {"done": counts.get("succeeded", 0), "failed": counts.get("failed", 0),
            "running": counts.get("running", 0), "queued": counts.get("queued", 0),
            "waiting": counts.get("waiting_approval", 0),
            "agents": _agents(kinds), "latest": _latest(db, tenant_id, runs)}


def _agents(kinds) -> list[dict]:
    from .company import agent_for_kind

    by: dict[str, dict] = {}
    for kind, n in kinds:
        a = agent_for_kind(kind)
        name, chief = (a.name, a.chief.upper()) if a else (kind.replace("_", " "), "")
        x = by.setdefault(name, {"name": name, "chief": chief, "tasks": 0})
        x["tasks"] += int(n)
    return sorted(by.values(), key=lambda x: -x["tasks"])


def _latest(db, tenant_id, runs, n=5) -> list[dict]:
    from .jobs import view

    ids = db.scalars(select(WorkflowRun.id).where(WorkflowRun.id.in_(runs))
                     .order_by(WorkflowRun.created_at.desc()).limit(n)).all()
    return [v for v in (view(db, tenant_id, r) for r in ids) if v]


def _posts(db, tenant_id, launch_id) -> list[dict]:
    rows = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.launch_id == uuid.UUID(launch_id),
        ContentItem.status == "published").order_by(ContentItem.updated_at.desc())
        .limit(10)).all()
    return [{"channel": c.channel, "title": c.title, "post_id": c.external_post_id,
             "at": c.updated_at.isoformat() if c.updated_at else None} for c in rows]


def _links(kit: dict) -> list[dict]:
    """Public pages Steady gave on setup rows (a link in bio, a store URL). Real only."""
    return [{"title": r["title"], "url": r["value"]} for r in kit["needs"]
            if isinstance(r.get("value"), str) and r["value"].startswith("https://")]


def workflow(db, tenant_id, kit: dict, now: datetime) -> dict:
    req = [r for r in kit["needs"] if r["required"]]
    ok = sum(r["status"] == "verified" for r in req)
    st = kit.get("standing")
    jobs = (_jobs_for(db, tenant_id, kit["launch_id"], now - timedelta(hours=24))
            if kit.get("launch_id") else None)
    rep = K.report(db, tenant_id, kit) if kit.get("launch_id") else None
    stages = [
        {"key": "idea", "label": "Idea", "state": "done", "detail": kit["title"]},
        {"key": "hands", "label": f"Hands {ok}/{len(req)}",
         "state": "done" if ok == len(req) else "waiting",
         "detail": "all connected" if ok == len(req) else
         f"{len(req) - ok} still open: see What I need from you"},
        {"key": "approved", "label": "Approved", "state": "done" if st else "waiting",
         "detail": (f"standing yes, caps ${st['daily_cap_usd']:g}/day "
                    f"${st['monthly_cap_usd']:g}/month") if st else "waits for your one yes"},
        {"key": "running", "label": "Running",
         "state": ("live" if jobs and (jobs["running"] or jobs["queued"]) else
                   "done" if jobs and jobs["done"] else
                   "waiting" if not kit.get("building") else "idle"),
         "detail": (f"last 24h: {jobs['done']} done, {jobs['running']} running, "
                    f"{jobs['queued']} queued, {jobs['failed']} failed")
         if jobs else "starts when hands and approval are green"},
        {"key": "results", "label": "Results", "state": "done" if rep and (
            rep["sales"] or rep["posts"]["published"]) else "waiting",
         "detail": (f"{rep['sales']} sales, ${rep['revenue_usd']:g} revenue, "
                    f"${rep['spend_usd']:g} spent, {rep['posts']['published']} posts live")
         if rep else "no launch ledger yet"},
    ]
    return {"id": kit["id"], "title": kit["title"], "status": kit["status"],
            "playbook": kit.get("playbook"), "stages": stages,
            "agents": (jobs or {}).get("agents", []), "jobs": (jobs or {}).get("latest", []),
            "posts": _posts(db, tenant_id, kit["launch_id"]) if kit.get("launch_id") else [],
            "links": _links(kit), "report": rep}


def daily_scan(db, tenant_id) -> dict:
    from .ideas import last_scans

    on = db.scalar(select(WorkflowRun.id).where(
        WorkflowRun.tenant_id == tenant_id, WorkflowRun.idempotency_key.like("daily-ideas-%"),
        WorkflowRun.status.not_in(("succeeded", "failed", "canceled"))).limit(1))
    scans = last_scans(db, tenant_id, 1)
    return {"on": on is not None, "last": scans[0] if scans else None}



# --- the Jarvis board (Dec 16): one screen, nothing starts by itself -------------------------

NOBODY = ("Nobody on its own. Every email, DM or reply to a real person waits for your yes.")


def _usd(v) -> str | None:
    return None if v is None else f"${float(v):,.0f}"


def plan_card(db, tenant_id, kit: dict) -> dict:
    """What a launch would actually do, said plainly, before Steady taps Run it: its caps,
    its steps, who it contacts, where it posts and how it is meant to make money. Thin plans
    say they are thin (the general playbook starts with research only)."""
    plan = kit.get("plan") or {}
    st = kit.get("standing") or {}
    req = [r for r in kit["needs"] if r["required"]]
    steps: list[str] = []
    if kit.get("launch_id"):
        steps = [f"{s.title} ({s.status.replace('_', ' ')})" for s in db.scalars(
            select(LaunchStep).where(LaunchStep.tenant_id == tenant_id,
                                     LaunchStep.launch_id == uuid.UUID(kit["launch_id"]))
            .order_by(LaunchStep.seq)).all()]
    if not steps:
        steps = [s.get("title") for s in plan.get("steps") or [] if s.get("title")]
    channels = plan.get("channels") or []
    products = [p.get("name") for p in plan.get("products") or [] if p.get("name")]
    thin = plan.get("kind") == "general"
    if products:
        money = "Sells: " + "; ".join(products[:3]) + "."
    elif thin:
        money = ("No money plan yet. Step 1 is research, and the plan is filled in from "
                 "what it finds. Treat this one as a test, not a business.")
    else:
        money = " ".join(plan.get("builds") or [])[:300] or "Not written down in the plan."
    return {
        "id": kit["id"], "title": kit["title"], "status": kit.get("status"),
        "launch_id": kit.get("launch_id"),  # GO links its plan's live steps
        "department": plan.get("department"), "thin": thin,
        "caps": {"daily_usd": st.get("daily_cap_usd"), "monthly_usd": st.get("monthly_cap_usd"),
                 "set_at": st.get("at"),
                 "words": (f"{_usd(st.get('daily_cap_usd'))} a day, "
                           f"{_usd(st.get('monthly_cap_usd'))} a month, set when you "
                           "approved it") if st else "No caps yet: it isn't approved."},
        "does": steps[:6],
        "every_day": list(plan.get("daily_loop") or [])[:5],
        "contacts": NOBODY,
        "posts": (("Posts on " + ", ".join(channels) + ", only after your weekly Preview tap.")
                  if channels else "Posts nowhere yet: no channel is set."),
        "money": money,
        "stop_rule": (plan.get("kill_rule") or {}).get("words"),
        "waiting_on": [r["title"] for r in req if r["status"] != "verified"],
        "can_run": bool(st and K.ready(kit) and not kit.get("building")
                        and kit.get("status") in ("needs", "ready", "setup", "running")),
        "running": bool(kit.get("building")),
    }


def agents_live(db, tenant_id, now: datetime) -> list[dict]:
    """The company agents with real tasks in the last 24 hours: what each is doing now and
    what it last finished. Read from the task table; nothing is animated without a row."""
    from .company import agent_for_kind

    since = now - timedelta(hours=24)
    rows = db.execute(select(Task.kind, Task.status, Task.updated_at).where(
        Task.tenant_id == tenant_id, Task.updated_at >= since)).all()
    by: dict[str, dict] = {}
    for kind, status, at in rows:
        a = agent_for_kind(kind)
        name, chief = (a.name, a.chief.upper()) if a else (kind.replace("_", " "), "")
        x = by.setdefault(name, {"name": name, "chief": chief, "working": 0, "done": 0,
                                 "failed": 0, "waiting": 0, "last": None})
        key = {"running": "working", "queued": "working", "succeeded": "done",
               "failed": "failed", "waiting_approval": "waiting"}.get(status)
        if key:
            x[key] += 1
        if at and (x["last"] is None or at.isoformat() > x["last"]):
            x["last"] = at.isoformat()
    return sorted(by.values(), key=lambda x: (-x["working"], -x["done"], x["name"]))[:12]


def brain(db, tenant_id) -> dict:
    """Jackson's memory, the way Steady asked to see it (Dec 16): how much he remembers,
    of which kind, and the latest things he learned. Owner-only notes are counted, never
    shown here. Launch kits are kept in memory too; they are counted apart."""
    base = (MemoryRecord.tenant_id == tenant_id, MemoryRecord.status == "active")
    kits = MemoryRecord.key.like("launchkit:%")
    counts = dict(db.execute(select(MemoryRecord.kind, func.count()).where(
        *base, ~kits).group_by(MemoryRecord.kind)).all())
    latest = db.scalars(select(MemoryRecord).where(
        *base, ~kits, MemoryRecord.access_scope == "tenant",
        MemoryRecord.kind.in_(("preference", "business_fact", "decision", "lesson",
                               "playbook")))
        .order_by(MemoryRecord.created_at.desc()).limit(5)).all()
    return {"total": int(sum(counts.values())), "by_kind": counts,
            "latest": [{"kind": m.kind, "text": _first_sentence(m.content, 140),
                        "epistemic": m.epistemic,
                        "at": m.created_at.isoformat() if m.created_at else None}
                       for m in latest],
            "how": "Agents read up to 8 of these before planning each job, matched by words."}


def top_card(launches: list[dict], ideas: list[dict], deals: list[dict]) -> dict | None:
    """The one thing the board leads with: a launch waiting on Run it, else the best idea,
    else the best real-estate deal."""
    for c in launches:
        if c["can_run"]:
            return {"kind": "launch", **c}
    for p in ideas:
        if p["verdict"] in ("BEST", "GOOD"):
            return {"kind": "idea", **p}
    if deals:
        return {"kind": "deal", **deals[0]}
    for p in ideas:
        if p["verdict"] != "IN PROGRESS":
            return {"kind": "idea", **p}
    return None

def _iso(t) -> str | None:
    """The kit sweep keeps its last check as an ISO string (idea_launch._now); older code
    kept a datetime. Either reads; a string is passed through, never called .isoformat()
    (that 500'd the whole board once the sweep had run, Dec 16)."""
    if not t:
        return None
    return t.isoformat() if hasattr(t, "isoformat") else str(t)


def board(db, tenant_id, now: datetime | None = None) -> dict:
    from .company import waiting_on_yes

    now = now or datetime.now(UTC)
    kits = K.all_kits(db, tenant_id)
    by_id = {k["id"]: k for k in kits}
    live = [k for k in kits if k.get("status") in ("needs", "ready", "setup", "running")]
    need = needs_from_steady(kits)
    active = db.scalar(select(func.count()).select_from(Launch).where(
        Launch.tenant_id == tenant_id, Launch.status == "active")) or 0
    ideas = pitches(db, tenant_id, by_id)
    deals = deal_pitches(db, tenant_id)
    launches = [plan_card(db, tenant_id, k) for k in live]
    out = {
        "top": top_card(launches, ideas, deals),
        "launches": launches,
        "agents": agents_live(db, tenant_id, now),
        "brain": brain(db, tenant_id),
        "pitches": ideas,
        "deals": deals,
        "hands": hands(db, tenant_id),
        "needs": need,
        "businesses": [workflow(db, tenant_id, k, now) for k in live],
        "waiting_on_yes": waiting_on_yes(db, tenant_id),
        "active_launches": int(active),
        "daily_scan": daily_scan(db, tenant_id),
        "sweep": {"on": K.SWEEP_STATE["on"], "every_min": int(K.SWEEP_SECONDS // 60),
                  "last_check": _iso(K.SWEEP_STATE["last_check"])},
        "rule": "Every number here is a real row. Nothing starts by itself: a launch runs "
                "when you tap Run it, and posting and spending still need your tap.",
    }
    from . import command_center

    out.update(command_center.build(db, tenant_id, now, out))
    return out

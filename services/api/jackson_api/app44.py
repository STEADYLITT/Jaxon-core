"""The Jackson app (ADR-104): the console's mobile-first tabs (Home, Ideas, Ops, Spend),
built only from real rows. Estimates say ESTIMATE and list their assumptions; MOCK says
MOCK. Nothing here sends, spends or publishes; Execute goes through the Launch approval.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from .models import (
    Agent,
    Approval,
    Opportunity,
    RevenueEntry,
    Task,
)


def _money_month(db, tenant_id) -> int | None:
    month = datetime.now(UTC).strftime("%Y-%m")
    has = db.scalar(select(func.count()).select_from(RevenueEntry).where(
        RevenueEntry.tenant_id == tenant_id)) or 0
    if not has:
        return None
    return int(db.scalar(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0)).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.kind == "actual",
        RevenueEntry.period == month)) or 0)


def home(db, tenant_id) -> dict:
    """Jackson's top message (what he found, what he recommends), KPI tiles, activity."""
    from .activity import timeline
    from .ideas import last_scans, missing_keys

    now = datetime.now(UTC)
    ideas = db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"),
        Opportunity.status.not_in(("rejected",)),
        Opportunity.updated_at >= now - timedelta(days=30))
        .order_by(Opportunity.score.desc()).limit(50)).all()
    waiting = int(db.scalar(select(func.count()).select_from(Approval).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending")) or 0)
    agents_on = int(db.scalar(select(func.count()).select_from(Agent).where(
        Agent.tenant_id == tenant_id, Agent.status.in_(("working", "waiting")))) or 0)
    agents_all = int(db.scalar(select(func.count()).select_from(Agent).where(
        Agent.tenant_id == tenant_id)) or 0)
    scan = (last_scans(db, tenant_id, 1) or [None])[0]
    top = ideas[0] if ideas else None
    found = (f"{scan['summary']} ({scan['at'][:10]})" if scan else
             "No scan has run yet.")
    if top is not None:
        s = top.scores or {}
        recommend = (f"Look at \"{top.title}\" first: {s.get('reason') or 'the strongest '
                     'sourced idea'} ({len(top.sources or [])} source(s)). Next: "
                     f"{s.get('next_step') or 'simulate it'}.")
    elif waiting:
        recommend = f"Clear the {waiting} approval(s) waiting on you so work can continue."
    else:
        recommend = "Run a scan: there are no sourced ideas yet."
    rev = _money_month(db, tenant_id)
    work = timeline(db, tenant_id, 12)
    return {
        "message": {"found": found, "recommend": recommend,
                    "mock": missing_keys(), "top_idea_id": str(top.id) if top else None},
        "kpis": [
            {"key": "revenue", "label": "Revenue this month", "value": rev, "unit": "cents",
             "note": None if rev is not None else "no revenue source connected yet"},
            {"key": "agents", "label": "Agents working", "value": agents_on,
             "note": f"of {agents_all}"},
            {"key": "ideas", "label": "Sourced ideas (30 days)", "value": len(ideas)},
            {"key": "yes", "label": "Waiting on your yes", "value": waiting},
        ],
        "activity": [{"at": r["updated_at"], "agent": r["agent"], "title": r["title"],
                      "status": r["status"], "outcome": r["outcome"],
                      "cost_usd": r["cost_usd"]} for r in work["rows"]],
    }


def _task_secs(db, tenant_id) -> dict:
    """Seconds each kind of task really took (finished tasks only), for ETAs."""
    out: dict[str, list[float]] = {}
    for kind, s, f in db.execute(select(Task.kind, Task.started_at, Task.finished_at).where(
            Task.tenant_id == tenant_id, Task.status == "succeeded",
            Task.started_at.is_not(None), Task.finished_at.is_not(None))
            .order_by(Task.finished_at.desc()).limit(2000)).all():
        out.setdefault(kind, []).append((f - s).total_seconds())
    return out


# --- Ideas ------------------------------------------------------------------------------

DEPARTMENT = {  # which department does each plan step
    "research": "R&D", "social_post": "Marketing", "announce": "Community",
    "community_setup": "Community", "community_bot": "Community",
    "community_post": "Marketing", "ad_draft": "Ads", "store_build": "E-commerce",
    "site_build": "Web", "course_build": "Courses", "human": "You",
}


def _launches_by_opp(db, tenant_id) -> dict:
    from .models import Launch

    out: dict = {}
    for la in db.scalars(select(Launch).where(Launch.tenant_id == tenant_id,
                                              Launch.opportunity_id.is_not(None))
                         .order_by(Launch.created_at)):
        out[la.opportunity_id] = la  # the newest wins
    return out


def bucket(o, la) -> str:
    """Pending / Executing / Completed / Rejected, from the idea and its Launch."""
    if o.status == "rejected" or (la is not None and la.status in ("rejected", "revoked",
                                                                   "killed")):
        return "rejected"
    if la is None or la.status == "proposed":
        return "pending"
    if la.status == "completed":
        return "completed"
    return "executing"


def profit_range(e: dict | None) -> dict | None:
    """ESTIMATE: monthly profit as a range. Inputs that cite a source stay fixed; each
    input that is an assumption moves 50% down and 50% up. Never one made-up number."""
    if not e or not e.get("inputs"):
        return None
    ins = e["inputs"] if isinstance(e["inputs"], list) else []
    vals = {"price": e.get("price_usd"), "unit_cost": e.get("unit_cost_usd"),
            "units": e.get("units_per_month")}
    if any(v is None for v in vals.values()):
        return None
    assumed = [i for i in ins if str(i.get("source") or "").lower() == "assumption"]
    k = 0.5 if assumed else 0.0
    lo = (vals["price"] * (1 - k) - vals["unit_cost"] * (1 + k)) * vals["units"] * (1 - k)
    hi = (vals["price"] * (1 + k) - vals["unit_cost"] * (1 - k)) * vals["units"] * (1 + k)
    return {"low_usd": round(min(lo, hi)), "high_usd": round(max(lo, hi)),
            "label": "ESTIMATE",
            "assumptions": [f"{i.get('name')}: {i.get('value')} (assumption)" for i in assumed],
            "sourced": [f"{i.get('name')}: {i.get('value')} ({i.get('source')})"
                        for i in ins if i not in assumed],
            "method": "inputs Jackson could not source move ±50%; sourced inputs stay fixed"}


def ideas(db, tenant_id) -> dict:
    from .routes_jackson import _idea

    las = _launches_by_opp(db, tenant_id)
    out: dict[str, list] = {"pending": [], "executing": [], "completed": [], "rejected": []}
    for o in db.scalars(select(Opportunity).where(
            Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"))
            .order_by(Opportunity.score.desc()).limit(200)):
        la = las.get(o.id)
        i = _idea(o)
        b = bucket(o, la)
        out[b].append({"id": i["id"], "title": i["title"], "line": i["line"],
                       "probability": i["probability"], "sources": len(i["evidence"]),
                       "range": profit_range(i["economics"]),
                       "launch": {"id": str(la.id), "status": la.status} if la else None,
                       "found_at": i["found_at"]})
    return {k: v for k, v in out.items()} | {"counts": {k: len(v) for k, v in out.items()}}


def idea_detail(db, tenant_id, opp_id) -> dict | None:
    from . import readiness as RD
    from .routes_jackson import _idea
    from .ventures import clean_steps

    o = db.get(Opportunity, opp_id)
    if o is None or o.tenant_id != tenant_id:
        return None
    i = _idea(o)
    la = _launches_by_opp(db, tenant_id).get(o.id)
    plan = i.get("plan") or {}
    steps = clean_steps(plan.get("steps") or [])
    ready = {s["kind"]: s for s in RD.steps(db, tenant_id)}
    depts: dict[str, list] = {}
    for s in steps:
        depts.setdefault(DEPARTMENT.get(s["kind"], "Ops"), []).append(s["title"])
    risks = []
    p = i["probability"] or 0
    risks.append(f"Model estimate: {round(p * 100)}% chance it works in 90 days"
                 + (f" ({i['probability_reason']})" if i.get("probability_reason") else ""))
    e = i["economics"] or {}
    if e.get("assumptions"):
        risks.append(f"{e['assumptions']} economic input(s) are assumptions, not sourced")
    blocked = [s for s in steps if ready.get(s["kind"], {}).get("state") == "BLOCKED"]
    if blocked:
        risks.append(f"{len(blocked)} step(s) wait on a connection: "
                     + ", ".join(sorted({s['kind'] for s in blocked})))
    yours = [s for s in steps if s["kind"] == "human"]
    if yours:
        risks.append(f"{len(yours)} step(s) only you can do (Jackson asks once)")
    if o.category == "realestate":
        risks.append("Real estate is research only: it can't be executed")
    budget = plan.get("budget_usd")
    return {**i, "bucket": bucket(o, la), "range": profit_range(e or None),
            "cost": {"plan_budget_usd": budget, "days": plan.get("days"),
                     "label": "ESTIMATE" if budget is not None else None,
                     "note": "Jackson's proposed cap; you confirm or change it on Execute. "
                             "Spending stops at the cap and at the monthly AI budget."},
            "risks": risks, "departments": [{"name": k, "steps": v} for k, v in depts.items()],
            "steps": [{"kind": s["kind"], "title": s["title"],
                       "department": DEPARTMENT.get(s["kind"], "Ops"),
                       "state": ready.get(s["kind"], {}).get("state", "READY")} for s in steps],
            "launch": {"id": str(la.id), "status": la.status} if la else None,
            "executable": bool(steps) and o.category != "realestate"}

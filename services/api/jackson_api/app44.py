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


# --- The pipeline after EXECUTE (ADR-106) ---------------------------------------------

STATE = {"pending": "queued", "running": "working", "waiting_human": "waiting on you",
         "failed": "failed", "done": "done", "skipped": "skipped"}


def _step_history(db, tenant_id) -> dict[str, list[float]]:
    """How long each kind of step really took: from the step (or launch approval) before
    it to its done time, in finished launches' history. No history = no ETA."""
    from .models import Launch, LaunchStep

    out: dict[str, list[float]] = {}
    rows = db.execute(select(LaunchStep.launch_id, LaunchStep.seq, LaunchStep.kind,
                             LaunchStep.done_at, LaunchStep.status, Launch.approved_at)
                      .join(Launch, Launch.id == LaunchStep.launch_id)
                      .where(LaunchStep.tenant_id == tenant_id,
                             Launch.approved_at.is_not(None))
                      .order_by(LaunchStep.launch_id, LaunchStep.seq).limit(5000)).all()
    prev: dict = {}
    for lid, _seq, kind, done, status, approved in rows:
        start = prev.get(lid, approved)
        if status == "done" and done is not None and start is not None and done >= start:
            out.setdefault(kind, []).append((done - start).total_seconds())
        if done is not None:
            prev[lid] = done
    return out


def _eta(hist: dict, kind: str, state: str) -> dict:
    xs = hist.get(kind) or []
    if state in ("done", "skipped", "failed", "waiting on you"):
        return {"text": None}
    if not xs:
        return {"text": "estimating", "seconds": None}
    xs = sorted(xs)
    med = xs[len(xs) // 2]
    return {"text": f"~{_dur(med)} (median of {len(xs)} past run(s))", "seconds": round(med)}


def _dur(s: float) -> str:
    s = int(s)
    return f"{s}s" if s < 90 else f"{round(s / 60)} min" if s < 5400 else f"{round(s / 3600, 1)} h"


def pipeline(db, tenant_id, lid) -> dict | None:
    from .models import Agent, Event, Launch, LaunchStep, SiteProject, Task

    la = db.get(Launch, lid)
    if la is None or la.tenant_id != tenant_id:
        return None
    steps = list(db.scalars(select(LaunchStep).where(LaunchStep.launch_id == lid)
                            .order_by(LaunchStep.seq)))
    hist = _step_history(db, tenant_id)
    runner = db.scalar(select(Task).where(
        Task.tenant_id == tenant_id, Task.kind == "venture_step",
        Task.input["launch_id"].as_string() == str(lid))
        .order_by(Task.created_at.desc()).limit(1)) if steps else None
    who = None
    if runner is not None:
        aid = db.scalar(select(Event.agent_id).where(Event.task_id == runner.id,
                                                     Event.agent_id.is_not(None)).limit(1))
        who = db.scalar(select(Agent.name).where(Agent.id == aid)) if aid else None
    prev_done = la.approved_at
    depts: dict[str, dict] = {}
    rows = []
    for s in steps:
        state = STATE.get(s.status, s.status)
        err = None
        if s.status == "failed":
            r = s.result or {}
            err = str(r.get("error") or r.get("reason") or s.ask or "the step failed")[:300]
        started = prev_done if s.status in ("running", "done", "failed", "waiting_human") \
            else None
        row = {"id": str(s.id), "seq": s.seq, "kind": s.kind, "title": s.title,
               "department": DEPARTMENT.get(s.kind, "Ops"), "state": state,
               "ask": s.ask if s.status == "waiting_human" else None, "error": err,
               "who": who or DEPARTMENT.get(s.kind, "Ops"),
               "started_at": started.isoformat() if started else None,
               "done_at": s.done_at.isoformat() if s.done_at else None,
               "eta": _eta(hist, s.kind, state), "retry": s.status == "failed"}
        if s.done_at:
            prev_done = s.done_at
        rows.append(row)
        d = depts.setdefault(row["department"], {"name": row["department"], "steps": [],
                                                 "done": 0, "total": 0})
        d["steps"].append(row)
        d["total"] += 1
        d["done"] += state in ("done", "skipped")
    for d in depts.values():
        d["progress"] = round(100 * d["done"] / d["total"]) if d["total"] else 0
        states = {x["state"] for x in d["steps"]}
        d["state"] = ("failed" if "failed" in states else "waiting on you"
                      if "waiting on you" in states else "working" if "working" in states
                      else "done" if states <= {"done", "skipped"} else "queued")
    total = len(rows)
    done = sum(1 for r in rows if r["state"] in ("done", "skipped"))
    live = None
    if la.status == "completed" or (total and done == total):
        url = db.scalar(select(SiteProject.live_url).where(
            SiteProject.tenant_id == tenant_id, SiteProject.live_url.is_not(None),
            SiteProject.requirements["launch_step_id"].as_string().in_(
                [str(s.id) for s in steps])).limit(1))
        for r in steps:
            u = (r.result or {}).get("url") or (r.result or {}).get("admin_url")
            if not url and u:
                url = u
        cents = int(db.scalar(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0))
                              .where(RevenueEntry.tenant_id == tenant_id,
                                     RevenueEntry.business_id == la.business_id,
                                     RevenueEntry.kind == "actual",
                                     RevenueEntry.created_at >= la.approved_at)) or 0) \
            if la.approved_at else 0
        live = {"url": url, "sales_cents": cents if cents else None,
                "sales_note": None if cents else "no sales recorded since it went live yet"}
    return {"id": str(la.id), "title": la.title, "status": la.status,
            "approved_at": la.approved_at.isoformat() if la.approved_at else None,
            "budget_cents": la.total_budget_cents, "progress": round(100 * done / total)
            if total else 0, "done": done, "total": total,
            "departments": list(depts.values()), "steps": rows, "live": live,
            "waiting_on_you": [r for r in rows if r["state"] == "waiting on you"]}


# --- Ops (ADR-107) -----------------------------------------------------------------------

OPS_FILTERS = {"working": ("queued", "running"), "waiting": ("waiting_approval",),
               "done": ("succeeded",), "failed": ("failed", "canceled")}


def ops(db, tenant_id, status: str | None = None, q: str = "", limit: int = 60) -> dict:
    """Every command and run that went out, from real rows: what it was, its state, its
    tasks (done/failed), the agents on it, what it built, when it started and finished."""
    from .models import Artifact, ContentItem, Event, ShopProduct, WorkflowRun

    qy = select(WorkflowRun).where(WorkflowRun.tenant_id == tenant_id)
    if status in OPS_FILTERS:
        qy = qy.where(WorkflowRun.status.in_(OPS_FILTERS[status]))
    if q.strip():
        qy = qy.where(WorkflowRun.objective.ilike(f"%{q.strip()[:80]}%"))
    runs = list(db.scalars(qy.order_by(WorkflowRun.created_at.desc()).limit(limit)))
    ids = [r.id for r in runs]
    tasks: dict = {i: [] for i in ids}
    agents: dict = {i: set() for i in ids}
    built: dict = {i: [] for i in ids}
    if ids:
        for t in db.scalars(select(Task).where(Task.run_id.in_(ids))):
            tasks[t.run_id].append(t)
        names = {a.id: a.name for a in db.scalars(select(Agent).where(
            Agent.tenant_id == tenant_id))}
        for rid, aid in db.execute(select(Event.run_id, Event.agent_id).where(
                Event.tenant_id == tenant_id, Event.run_id.in_(ids),
                Event.agent_id.is_not(None)).distinct()).all():
            if aid in names:
                agents[rid].add(names[aid])
        for rid, kind, meta in db.execute(select(Artifact.run_id, Artifact.kind,
                                                 Artifact.meta).where(
                Artifact.run_id.in_(ids))).all():
            m = meta or {}
            built[rid].append(f"{kind}: {m.get('title') or m.get('type') or 'file'}"[:120])
        for rid, ch, st, title in db.execute(select(ContentItem.run_id, ContentItem.channel,
                                                    ContentItem.status, ContentItem.title)
                                             .where(ContentItem.run_id.in_(ids))).all():
            built[rid].append(f"{ch} {st}: {title}")
        for rid, title, st in db.execute(select(ShopProduct.run_id, ShopProduct.title,
                                                ShopProduct.status).where(
                ShopProduct.run_id.in_(ids))).all():
            built[rid].append(f"Shopify {st}: {title}")
    rows = []
    for r in runs:
        ts = tasks[r.id]
        started = min((t.started_at for t in ts if t.started_at), default=None)
        finished = max((t.finished_at for t in ts if t.finished_at), default=None) \
            if r.status in ("succeeded", "failed", "canceled") else None
        err = next((t.error for t in ts if t.status == "failed" and t.error), None)
        rows.append({"id": str(r.id), "objective": r.objective[:300], "type": r.command_type,
                     "status": r.status, "created_at": r.created_at.isoformat(),
                     "started_at": started.isoformat() if started else None,
                     "finished_at": finished.isoformat() if finished else None,
                     "tasks": len(ts), "done": sum(t.status == "succeeded" for t in ts),
                     "failed": sum(t.status == "failed" for t in ts),
                     "agents": sorted(agents[r.id]), "built": built[r.id][:8],
                     "error": (err or "")[:240] or None})
    counts = dict(db.execute(select(WorkflowRun.status, func.count()).where(
        WorkflowRun.tenant_id == tenant_id).group_by(WorkflowRun.status)).all())
    return {"rows": rows, "counts": {k: sum(int(counts.get(s, 0)) for s in v)
                                     for k, v in OPS_FILTERS.items()}
            | {"all": sum(int(v) for v in counts.values())}}

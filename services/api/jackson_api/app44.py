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

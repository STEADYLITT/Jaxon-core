"""Daily AI cost guard (ADR-087).

Shows today's and this month's AI (model) spend against MODEL_MONTHLY_BUDGET_USD, from real
ModelUsage rows only. At 80% of the budget, Jackson pauses the non-essential agents (the
ones that only explore or create: idea scans, content, research, builds, the Agent Factory):
their tasks wait in the queue, and one alert is raised. Essential work keeps running:
Steady's own commands, money and customer work (sales, receipts, invoices, refunds,
interrupts) and approved Launches.
When spend drops back under 80% (a new month, or Steady raises the budget), their work
runs again by itself. Agents' own status (and anything Steady paused) is never touched.
"""

import os
from datetime import UTC, datetime

from sqlalchemy import func, select

from .models import Agent, Event, ModelUsage, Tenant

THRESHOLD = 0.8
# Exploring / creating work that can wait a few days; never money, customers or Steady's asks.
NON_ESSENTIAL = frozenset({
    "idea_scan", "opportunity_research", "marketplace_research", "web_research",
    "clip_scout", "content_generate", "content_video", "motion_video",
    "voice_generate", "ad_creative",
    "ad_draft", "weekly_plan", "agent_factory", "agent_eval", "course_build", "store_build",
    "site_build", "offer_draft", "follower_snapshot", "growth_track",
})
REASON = "cost guard: AI spend reached 80% of MODEL_MONTHLY_BUDGET_USD"
# ADR-154: a day's share and one job's share, so a bad day or a runaway job can't use up
# the month. Both can be set in Railway; the defaults follow the monthly budget.
DAY_SHARE = 0.25  # at most a quarter of the month in one day by default
RUN_DEFAULT_USD = 2.0  # one job (run) may spend at most this on AI by default


def _env_usd(name: str, default: str) -> float | None:
    try:
        v = float(os.environ.get(name, default))
    except ValueError:
        return None
    return v if v > 0 else None


def budget_usd() -> float | None:
    return _env_usd("MODEL_MONTHLY_BUDGET_USD", "20")


def daily_budget_usd() -> float | None:
    """MODEL_DAILY_BUDGET_USD, else a quarter of the monthly budget."""
    m = budget_usd()
    return _env_usd("MODEL_DAILY_BUDGET_USD", str(m * DAY_SHARE if m else 0))


def run_budget_usd() -> float | None:
    """MODEL_RUN_BUDGET_USD: the most one job may spend on AI (default $2)."""
    v = _env_usd("MODEL_RUN_BUDGET_USD", str(RUN_DEFAULT_USD))
    m = budget_usd()
    return min(v, m) if v and m else v


def spend(db, tenant_id) -> dict:
    now = datetime.now(UTC)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)

    def s(since):
        return int(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0))
                             .where(ModelUsage.tenant_id == tenant_id,
                                    ModelUsage.created_at >= since)) or 0) / 1e6

    today, mtd, b = s(day), s(month), budget_usd()
    pct = (mtd / b) if b else None
    d = daily_budget_usd()
    return {"today_usd": round(today, 4), "month_usd": round(mtd, 4), "budget_usd": b,
            "pct": round(pct, 4) if pct is not None else None,
            "guard_on": pct is not None and pct >= THRESHOLD,
            "day_budget_usd": d, "day_guard_on": bool(d) and today >= d,
            "run_budget_usd": run_budget_usd()}


def guard_on(db, tenant_id) -> bool:
    """Non-essential work waits: at 80% of the month, or once today's cap is reached
    (ADR-154: it runs again by itself tomorrow)."""
    s = spend(db, tenant_id)
    return s["guard_on"] or s["day_guard_on"]


def check(db, tenant_id) -> dict:
    """One alert per month when the guard first holds non-essential work (tenant bound).
    The hold itself is applied where the worker picks up tasks, so it lifts by itself when
    spend is back under 80% (agents' own status, and Steady's pauses, are never touched)."""
    from . import city

    s = spend(db, tenant_id)
    out = {**s, "alerted": False}
    if s["guard_on"]:
        month = datetime.now(UTC).strftime("%Y-%m")
        seen = db.scalar(select(Event.id).where(
            Event.tenant_id == tenant_id, Event.type == "alert.raised",
            Event.payload["kind"].as_string() == "cost_guard",
            Event.payload["month"].as_string() == month).limit(1))
        if seen is None:
            held = db.scalar(select(func.count()).select_from(Agent).where(
                Agent.tenant_id == tenant_id, Agent.task_kind.in_(NON_ESSENTIAL))) or 0
            city.emit(db, tenant_id, "alert.raised", payload={
                "kind": "cost_guard", "month": month,
                "message": f"AI spend ${s['month_usd']:.2f} is {s['pct']:.0%} of the "
                           f"${s['budget_usd']:.2f} monthly budget: {held} non-essential "
                           "agents are paused (raise MODEL_MONTHLY_BUDGET_USD or wait for "
                           "next month); money and customer work keeps running"})
            out["alerted"] = True
    return out


def sweep(db) -> dict:
    """Every tenant (the worker calls this with its launch sweep)."""
    from .db import bind_tenant

    out = {}
    for t in list(db.scalars(select(Tenant.id))):
        bind_tenant(db, t)
        r = check(db, t)
        db.commit()
        if r["alerted"]:
            out[str(t)] = r
    return out


def text(s: dict) -> list[str]:
    """Morning page line (ADR-087)."""
    b = s["budget_usd"]
    line = (f"AI SPEND: today ${s['today_usd']:.2f} · this month ${s['month_usd']:.2f}"
            + (f" of ${b:.2f} ({s['pct']:.0%})" if b else " (no monthly budget set)"))
    extra = (["  ! 80% reached: non-essential agents are paused until next month or a "
              "higher MODEL_MONTHLY_BUDGET_USD"] if s["guard_on"] else [])
    return [line, *extra, ""]

"""Jackson's home (ADR-061): the Opportunities view. Everything here is read from real rows:
Jackson's messages, today's directive, KPI tiles, sourced ideas and the activity feed.
Where a source is MOCK the view says so and names the key."""

import os
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import func, select

from .deps import DB, TenantMember, TenantWriter

router = APIRouter(tags=["jackson"])

DAILY_KEY = "daily-ideas"


def _say(e) -> str:
    """One line for the activity feed, from a real city event."""
    p = e.payload or {}

    def t(k):
        return str(p.get(k) or "")
    return {
        "command.issued": f"Steady → Jaxon: {t('text')}",
        "command.routed": f"Jaxon → {t('agent')}: {t('reason')}",
        "task.started": f"Started: {t('title')}",
        "task.completed": f"Done: {t('title')}",
        "task.failed": f"Failed: {t('title')}",
        "approval.requested": f"Needs approval: {t('question') or t('title')}",
        "approval.decided": f"Steady {t('decision')} an approval",
        "revenue.recorded": f"Revenue ${int(p.get('amount_cents') or 0) / 100:,.2f}"
        + (" (Whop)" if p.get("source") == "whop" else ""),
        "task.created": f"Queued: {t('title')}",
        "member.joined": f"New member: {t('name') or 'someone'} joined {t('product')}".strip(),
        "test.stopped": f"Stopped: {t('name')} ({t('reason')})",
        "pivot.proposed": f"Pivot proposal for {t('name')} (day {t('day')}, no sale yet)",
        "pivot.decided": f"Steady picked '{t('choice')}' for {t('name')}",
        "sale.rehearsal": f"TEST sale ${int(p.get('amount_cents') or 0) / 100:,.2f} "
                          "(rehearsal, not real money)",
        "alert.raised": f"Alert: {t('message')}",
    }.get(e.type, e.type)


def _idea(o) -> dict:
    s = o.scores or {}
    e = o.economics or {}
    return {"id": str(o.id), "title": o.title, "line": o.category, "thesis": o.summary,
            "probability": s.get("probability", round(o.score / 100, 2)),
            "probability_reason": s.get("reason"), "next_step": s.get("next_step"),
            "monthly_profit_usd": e.get("monthly_profit_usd"), "economics": e or None,
            "evidence": o.sources or [], "status": o.status, "kind": s.get("kind"),
            "plan": s.get("plan"), "marketing": s.get("marketing"),  # ADR-162
            "found_at": o.created_at.isoformat(), "updated_at": o.updated_at.isoformat()}


def _daily_run(db, tenant_id):
    from .models import WorkflowRun

    return db.scalar(select(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant_id,
        WorkflowRun.idempotency_key.like(f"{DAILY_KEY}-%"),
        WorkflowRun.status.not_in(("succeeded", "failed", "canceled")))
        .order_by(WorkflowRun.created_at.desc()).limit(1))


@router.get("/tenants/{tenant_id}/app/home")
def app_home(tenant_id: uuid.UUID, member: TenantMember, db: DB,
             tz: str | None = None) -> dict:
    """ADR-104: the Jackson app's Home: top message, KPI tiles, recent activity."""
    from . import marketing as mk
    from . import pilot, ui_views
    from .app44 import home as h
    from .idea_launch import summary as kit_summary
    from .leave_running import status as safe_status
    from .overnight import report
    from .picks import today
    from .pivot import card as pivot_card
    from .preview import counts as preview_counts
    from .reality import next_action
    from .say_week import latest as say_latest
    from .whop_sync import status as sales_check

    has_sv = pilot.biz(db, tenant_id) is not None
    if has_sv and member.role in ("owner", "admin") and pilot.ensure_warm(db, tenant_id):
        db.commit()  # ADR-164: the warm lead Steady named, once
        from .db import bind_tenant

        bind_tenant(db, tenant_id)
    return {**h(db, tenant_id), "next": next_action(db, tenant_id),  # ADR-140
            "pick": today(db, tenant_id),  # ADR-146: Jackson's top pick today
            "overnight": report(db, tenant_id, tz=(tz or "")[:64] or None),  # ADR-149
            "safe": safe_status(db, tenant_id),  # ADR-154
            "sales_check": sales_check(db, tenant_id),  # ADR-155
            "say": say_latest(db, tenant_id, show_names=member.role == "owner"),  # ADR-157
            "pivot": pivot_card(db, tenant_id),  # ADR-158
            "preview": preview_counts(db, tenant_id),  # ADR-161
            "marketing": {"week": mk.this_week(db, tenant_id), "sprint": mk.sprint(db, tenant_id),
                          "team": mk.team(db, tenant_id)} if has_sv else None,  # ADR-162
            "pilot": pilot.status(db, tenant_id) if has_sv else None,  # ADR-164
            "views": ui_views.get(db, tenant_id),  # ADR-210
            "kits": kit_summary(db, tenant_id)}  # ADR-215


class ViewsIn(BaseModel):
    city: StrictBool


@router.put("/tenants/{tenant_id}/app/views")
def app_views(tenant_id: uuid.UUID, body: ViewsIn, writer: TenantWriter, db: DB) -> dict:
    """ADR-210: show or hide the City views. Nothing is deleted either way."""
    from . import ui_views

    out = ui_views.save(db, tenant_id, writer.user_id, {"city": body.city})
    db.commit()
    return out


class PivotDecision(BaseModel):
    business_id: uuid.UUID
    choice: str = Field(max_length=8)


@router.post("/tenants/{tenant_id}/app/pivot/decide")
def app_pivot_decide(tenant_id: uuid.UUID, body: PivotDecision, writer: TenantWriter,
                     db: DB) -> dict:
    """ADR-158: Steady picks the Track B pivot: a new price, a new hook, a new idea or keep
    going. Drafts only; nothing is posted, sent or charged. Owner only."""
    from .pivot import decide

    if writer.role != "owner":
        raise HTTPException(403, "only the owner picks a pivot")
    try:
        out = decide(db, tenant_id, writer.user_id, body.business_id, body.choice)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    from .jobs import dispatch
    from .jobs import view as job_view

    run = dispatch(db, tenant_id, writer.user_id, "pivot", body.business_id,
                   f"pivot: {body.choice}", data={"choice": body.choice})  # ADR-217
    out = {**out, "job": job_view(db, tenant_id, run.id)}
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/app/say/start")
def app_say_start(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """ADR-157: write STU's posts, DMs and email for this week now (drafts only)."""
    from .say_week import start

    out = start(db, tenant_id, writer.user_id, force=True)
    db.commit()
    if out is None:
        raise HTTPException(409, "Steady Trades University isn't set up as a company yet")
    return {"queued": out}


class SayDecision(BaseModel):
    run_id: uuid.UUID
    key: str = Field(max_length=16)
    choice: str = Field(max_length=8)


@router.post("/tenants/{tenant_id}/app/say/decide")
def app_say_decide(tenant_id: uuid.UUID, body: SayDecision, writer: TenantWriter,
                   db: DB) -> dict:
    """ADR-157: approve version A or B of a DM / the email (words only, never sent), or
    reject it. Owner only."""
    from .say_week import decide

    if writer.role != "owner":
        raise HTTPException(403, "only the owner approves what is said")
    try:
        out = decide(db, tenant_id, writer.user_id, body.run_id, body.key, body.choice)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    from .jobs import dispatch
    from .jobs import view as job_view

    run = dispatch(db, tenant_id, writer.user_id, "say", body.run_id, f"{body.key}: "
                   f"{body.choice}", data={"key": body.key, "choice": body.choice})  # ADR-217
    out = {**out, "job": job_view(db, tenant_id, run.id)}
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/app/ideas")
def app_ideas(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-105: ideas by Pending / Executing / Completed / Rejected."""
    from .app44 import ideas as f
    from .marketing import ensure as marketing_plans
    from .marketing import ensure_drafts
    from .mode import marketing_only

    if member.role in ("owner", "admin") and not marketing_only():  # ADR-162 (ADR-258: parked)
        if marketing_plans(db, tenant_id) + ensure_drafts(db, tenant_id):
            db.commit()
            from .db import bind_tenant

            bind_tenant(db, tenant_id)  # the commit ended the tenant-scoped transaction

    return f(db, tenant_id)


@router.get("/tenants/{tenant_id}/app/ideas/{opp_id}")
def app_idea(tenant_id: uuid.UUID, opp_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-105: one idea: analysis, ESTIMATE profit range with assumptions and sources,
    cost to execute, risks, departments, steps."""
    from .app44 import idea_detail

    d = idea_detail(db, tenant_id, opp_id)
    if d is None:
        raise HTTPException(404, "idea not found")
    return d


class ExecuteIn(BaseModel):
    total_budget_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    duration_days: int | None = Field(default=None, ge=1, le=90)
    # ADR-125: the channels Steady ticked to post on without asking again. Default none:
    # every post on an unticked channel is kept as a draft that waits for Post.
    auto_post: list[str] = Field(default_factory=list, max_length=20)


@router.post("/tenants/{tenant_id}/app/ideas/{opp_id}/execute")
def app_execute(tenant_id: uuid.UUID, opp_id: uuid.UUID, body: ExecuteIn,
                writer: TenantWriter, db: DB) -> dict:
    """ADR-105: EXECUTE is Steady's one Launch approval: the idea's plan becomes a Launch
    (if it isn't one yet) and is approved with the cap shown on screen (or the one Steady
    set). Every step then runs under that scope, the caps and the policy engine."""
    from .models import Launch, LaunchStep, Opportunity
    from .routes_launches import Scope, approve_proposal
    from .ventures import clean_steps, scope_for

    if writer.role != "owner":
        raise HTTPException(403, "only the owner executes an idea")
    from .mode import MESSAGE, marketing_only

    if marketing_only():  # ADR-258: the ideas engine is parked
        raise HTTPException(409, {"code": "parked", "message": MESSAGE})
    o = db.get(Opportunity, opp_id)
    if o is None or o.tenant_id != tenant_id:
        raise HTTPException(404, "idea not found")
    la = db.scalar(select(Launch).where(Launch.tenant_id == tenant_id,
                                        Launch.opportunity_id == opp_id)
                   .order_by(Launch.created_at.desc()).limit(1))
    if la is not None and la.status not in ("proposed",):
        raise HTTPException(409, f"already {la.status}")
    if la is None:
        out = propose(tenant_id, opp_id, ProposeIn(), writer, db)
        lid = uuid.UUID(out["id"])
    else:
        lid = la.id
    from .db import bind_tenant

    bind_tenant(db, tenant_id)
    plan = (o.scores or {}).get("plan") or {}
    steps = [{"kind": s.kind, "title": s.title, "params": s.params or {}}
             for s in db.scalars(select(LaunchStep).where(LaunchStep.launch_id == lid))]
    sc = scope_for(clean_steps(steps) or steps, plan.get("budget_usd"), plan.get("days"))
    if body.total_budget_cents is not None:
        sc["total_budget_cents"] = body.total_budget_cents
    if body.duration_days is not None:
        sc["duration_days"] = body.duration_days
    sc["daily_cap_cents"] = min(sc["daily_cap_cents"], sc["total_budget_cents"])
    ticked = {c.lower() for c in body.auto_post}
    sc["channels"]["social_accounts"] = [c for c in sc["channels"]["social_accounts"]
                                         if c in ticked]
    if sc["channels"].get("community_admin") and not ticked & {"discord", "telegram"}:
        sc["channels"]["community_admin"] = False
    out = approve_proposal(tenant_id, lid, Scope(**sc), writer, db)
    # ADR-217: approving an idea also starts its Launch Plan and Needs flow (the setup
    # wizard on Home); steps that wait for a connection resume when setup is green
    from .idea_launch import attach

    bind_tenant(db, tenant_id)
    o = db.get(Opportunity, opp_id)
    out["kit"] = attach(db, tenant_id, writer, o, out["id"], sc["daily_cap_cents"] / 100,
                        sc["total_budget_cents"] / 100)
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/app/launches/{lid}/pipeline")
def app_pipeline(tenant_id: uuid.UUID, lid: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-106: an executing idea, department by department, from real step rows."""
    from .app44 import pipeline

    p = pipeline(db, tenant_id, lid)
    if p is None:
        raise HTTPException(404, "launch not found")
    return p


@router.post("/tenants/{tenant_id}/app/launches/{lid}/steps/{sid}/retry")
def app_retry_step(tenant_id: uuid.UUID, lid: uuid.UUID, sid: uuid.UUID,
                   writer: TenantWriter, db: DB) -> dict:
    """ADR-106: retry one failed step: it goes back in the queue and Jackson continues the
    plan inside the same approved Launch scope (no new approval is created or skipped)."""
    from .models import Launch, LaunchStep
    from .routes_launches import _run_steps

    if writer.role != "owner":
        raise HTTPException(403, "only the owner retries a step")
    la = db.get(Launch, lid)
    st = db.get(LaunchStep, sid)
    if la is None or la.tenant_id != tenant_id or st is None or st.launch_id != lid:
        raise HTTPException(404, "step not found")
    if st.status != "failed":
        raise HTTPException(409, f"step is {st.status}, not failed")
    if la.status != "active":
        raise HTTPException(409, f"launch is {la.status}")
    st.status, st.ask, st.result = "pending", None, None
    db.flush()
    from .models import Task

    busy = db.scalar(select(Task.id).where(
        Task.tenant_id == tenant_id, Task.kind == "venture_step",
        Task.status.in_(("queued", "running", "waiting_approval")),
        Task.input["launch_id"].as_string() == str(lid)).limit(1))
    # one runner per launch: if one is still going it picks the retried step up next;
    # starting a second would run the remaining steps twice (posts, spend)
    run_id = None if busy else _run_steps(db, la, writer.user_id, "retry")
    db.commit()
    return {"retried": str(sid), "run_id": run_id, "runner": "existing" if busy else "new"}


@router.get("/tenants/{tenant_id}/app/ops")
def app_ops(tenant_id: uuid.UUID, member: TenantMember, db: DB, status: str | None = None,
            q: str = "", run: uuid.UUID | None = None) -> dict:
    """ADR-107: every command that went out, its state, tasks, agents, builds and times."""
    from .app44 import ops

    return ops(db, tenant_id, status, q, run=run)


@router.get("/tenants/{tenant_id}/app/spend")
def app_spend(tenant_id: uuid.UUID, member: TenantMember, db: DB, period: str = "month",
              group: str = "task") -> dict:
    """ADR-108: what Jackson spent, line by line, each line clickable to its runs."""
    from .app44 import spend

    return spend(db, tenant_id, "day" if period == "day" else "month", group)


@router.get("/tenants/{tenant_id}/jackson/home")
def home(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    from .ideas import missing_keys
    from .lines import BY_KEY
    from .models import Approval, Artifact, Event, Opportunity, Persona, RevenueEntry, Task

    now = datetime.now(UTC)
    month = now.strftime("%Y-%m")
    ideas = db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"),
        Opportunity.status.not_in(("rejected",)), Opportunity.updated_at >= now -
        timedelta(days=30)).order_by(Opportunity.score.desc()).limit(30)).all()
    waiting = db.scalar(select(func.count()).select_from(Approval).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending")) or 0
    failed = db.scalars(select(Task.title).where(
        Task.tenant_id == tenant_id, Task.status == "failed",
        Task.finished_at >= now - timedelta(hours=24)).limit(3)).all()
    mock = missing_keys()

    from .ventures import waiting_on_steady

    asks = waiting_on_steady(db, tenant_id)
    feed = [{"kind": "ask", "text": f"Jackson needs one thing for {a['venture']}: {a['ask']}",
             "launch_id": a["launch_id"], "step_id": a["step_id"]} for a in asks]
    for o in sorted(ideas, key=lambda o: o.updated_at, reverse=True)[:5]:
        i = _idea(o)
        money = (f", est. ${i['monthly_profit_usd']:,.0f}/month profit potential"
                 if i["monthly_profit_usd"] is not None else "")
        line = BY_KEY[o.category].name if o.category in BY_KEY else o.category
        feed.append({"kind": "idea", "id": i["id"],
                     "text": f"New opportunity detected: {o.title} ({line}), "
                             f"est. {round(i['probability'] * 100)}% probability (model "
                             f"estimate){money}, "
                             f"{len(i['evidence'])} source(s)"})
    if waiting:
        feed.append({"kind": "approvals", "text": f"{waiting} approval(s) waiting for you"})
    if failed:
        feed.append({"kind": "failed", "text": f"{len(failed)} task(s) failed in the last "
                                               f"24 hours, e.g. {failed[0]}"})
    if mock:
        feed.append({"kind": "mock", "text": "Idea scanning is partly MOCK: set "
                                             + ", ".join(mock)})

    top = ideas[0] if ideas else None
    if asks:
        directive = (f"Your focus today is one thing Jackson can't do himself: {asks[0]['ask']}"
                     f" ({asks[0]['venture']}). He takes it from there.")
    elif top is not None:
        nxt = (top.scores or {}).get("next_step") or "simulate it"
        directive = f"Your focus today is {top.title}. Next: {nxt}"
    elif waiting:
        directive = f"Your focus today is clearing {waiting} approval(s) so work can continue."
    elif mock:
        directive = f"Your focus today is connecting {mock[0]} so Jackson can find real ideas."
    else:
        directive = "Your focus today is running an idea scan: no sourced ideas yet."

    has_rev = db.scalar(select(func.count()).select_from(RevenueEntry).where(
        RevenueEntry.tenant_id == tenant_id)) or 0
    revenue = (int(db.scalar(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0))
                             .where(RevenueEntry.tenant_id == tenant_id,
                                    RevenueEntry.kind == "actual",
                                    RevenueEntry.period == month)) or 0) if has_rev else None)
    tiles = [
        {"key": "revenue", "label": "Revenue this month", "value": revenue,
         "unit": "cents", "note": None if has_rev else "no connected revenue source yet"},
        {"key": "models", "label": "AI models", "value": db.scalar(
            select(func.count()).select_from(Persona).where(
                Persona.tenant_id == tenant_id, Persona.kind == "virtual_influencer")) or 0},
        {"key": "properties", "label": "Properties researched", "value": db.scalar(
            select(func.count()).select_from(Artifact).where(
                Artifact.tenant_id == tenant_id,
                Artifact.meta["type"].as_string().in_(("property_comps", "skip_trace")))) or 0},
        {"key": "ideas", "label": "Sourced ideas (30 days)", "value": len(ideas)},
    ]
    events = db.scalars(select(Event).where(Event.tenant_id == tenant_id, Event.type.not_in((
        "agent.heartbeat", "agent.log", "agent.offline", "tool.called", "cost.recorded")))
                        .order_by(Event.id.desc()).limit(15)).all()
    activity = [{"id": e.id, "ts": e.ts.isoformat(), "type": e.type, "text": _say(e),
                 "run_id": str(e.run_id) if e.run_id else None} for e in events
                if e.type not in ("agent.heartbeat", "agent.log", "agent.offline",
                                  "tool.called", "cost.recorded")]  # ADR-093: in the timeline
    daily = _daily_run(db, tenant_id)
    return {"feed": feed, "directive": directive, "tiles": tiles,
            "ideas": [_idea(o) for o in ideas[:12]], "activity": activity, "mock": mock,
            "daily": {"on": daily is not None, "run_id": str(daily.id) if daily else None},
            "asks": asks}


class ScanIn(BaseModel):
    urls: list[str] = Field(default_factory=list, max_length=8)
    web_search: bool = True
    idempotency_key: str = Field(min_length=8, max_length=200)


def _start(db, tenant_id, user_id, key, objective, inp):
    from .runs import CommandError, create_run

    try:
        run, created = create_run(db, tenant_id, user_id, {
            "type": "REPORT", "objective": objective, "idempotency_key": key},
            first_task={"kind": "idea_scan", "title": objective[:200], "tool_scope":
                        ["web.fetch"] if inp.get("urls") else [], "input": inp})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    db.commit()
    return run


@router.post("/tenants/{tenant_id}/ideas/scan", status_code=202)
def scan(tenant_id: uuid.UUID, body: ScanIn, writer: TenantWriter, db: DB) -> dict:
    """Scan now (on demand). Ideas appear in the Opportunities view when it finishes."""
    run = _start(db, tenant_id, writer.user_id, f"idea-scan-{body.idempotency_key}",
                 "Scan for new ideas across every line",
                 {"urls": body.urls, "web_search": body.web_search})
    return {"run_id": str(run.id)}


class DailyIn(BaseModel):
    enabled: bool
    hour_utc: int = Field(default=12, ge=0, le=23, description="12 UTC = 7am/8am Eastern")
    web_search: bool = True


@router.post("/tenants/{tenant_id}/ideas/daily")
def daily(tenant_id: uuid.UUID, body: DailyIn, writer: TenantWriter, db: DB) -> dict:
    """Turn the morning scan + email on (one long-running run that queues the next morning
    each day) or off (cancels that run). The email goes to the signed-in owner."""
    from .contracts import CommandType
    from .models import User
    from .runs import CommandError, control_run

    run = _daily_run(db, tenant_id)
    if not body.enabled:
        if run is not None:
            try:
                control_run(db, run, CommandType.STOP, writer.user_id)
            except CommandError as e:
                db.rollback()
                raise HTTPException(e.status, e.message) from None
            db.commit()
        return {"on": False}
    email = db.scalar(select(User.email).where(User.id == writer.user_id))
    if run is not None and (run.objective or "").endswith("(no email)") and email:
        try:  # ADR-091: the automatic scan has no email; Steady's switch adds the brief
            control_run(db, run, CommandType.STOP, writer.user_id)
        except CommandError:
            db.rollback()
        else:
            db.commit()
            from .db import bind_tenant

            bind_tenant(db, tenant_id)  # the commit ended the tenant-bound transaction
            run = None
    if run is not None:
        return {"on": True, "run_id": str(run.id)}
    run = _start(db, tenant_id, writer.user_id, f"{DAILY_KEY}-{uuid.uuid4().hex}",
                 "Daily ideas scan and morning brief",
                 {"daily": True, "email": email, "hour_utc": body.hour_utc,
                  "web_search": body.web_search})
    return {"on": True, "run_id": str(run.id), "email": email}


@router.get("/tenants/{tenant_id}/ideas/scans")
def scans(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-091: the last scans: what they found, from which sources, and what they cost."""
    from .ideas import configured_sources, last_scans

    return {"scans": last_scans(db, tenant_id), "sources": configured_sources()}


@router.get("/tenants/{tenant_id}/ideas/brief/preview")
def brief_preview(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-075: exactly the text the morning email would carry right now (top 3 sourced
    ideas, what Jackson needs, each company's page). A preview: nothing is sent."""
    from .connectors import email
    from .ideas import brief_text, department_activity, missing_keys
    from .models import Opportunity, User
    from .rhythm import morning_pages
    from .ventures import waiting_on_steady

    now = datetime.now(UTC)
    ideas = [_idea(o) for o in db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"),
        Opportunity.status != "rejected", Opportunity.updated_at >= now - timedelta(days=30))
        .order_by(Opportunity.score.desc()).limit(10)).all()]
    from . import connections as C
    from .cost_guard import spend
    from .jobs import ran_lines
    from .routes_connections import _last_tests
    from .watchdog import errors as connector_errors

    text = brief_text(ideas, department_activity(db, tenant_id), missing_keys(),
                      waiting_on_steady(db, tenant_id), morning_pages(db, tenant_id),
                      C.live(_last_tests(db, tenant_id)), connector_errors(db, tenant_id),
                      spend(db, tenant_id), ran=ran_lines(db, tenant_id))
    live = email.configured()
    return {"to": db.scalar(select(User.email).where(User.id == member.user_id)),
            "subject": f"Jackson's morning brief · {now.date().isoformat()}",
            "mode": "LIVE" if live else "MOCK",
            "missing": [] if live else [v for v in ("RESEND_API_KEY", "RESEND_FROM")
                                        if not os.environ.get(v)],
            "top": [i["title"] for i in sorted(ideas, key=lambda i: -i["probability"])[:3]],
            "text": text, "sent": False}


class ProposeIn(BaseModel):
    business_id: uuid.UUID | None = None


@router.post("/tenants/{tenant_id}/ideas/{opp_id}/propose", status_code=201)
def propose(tenant_id: uuid.UUID, opp_id: uuid.UUID, body: ProposeIn, writer: TenantWriter,
            db: DB) -> dict:
    """Turn Jackson's idea and its plan into a proposed venture (a Launch with steps).
    Steady approves it once with a scope and budget; Jackson then runs every step."""
    from .lines import BY_KEY
    from .models import Business, Launch, LaunchStep, Opportunity
    from .routes_launches import _out
    from .ventures import clean_steps, scope_for

    if writer.role != "owner":
        raise HTTPException(403, "only the owner can propose a launch from an idea")
    o = db.get(Opportunity, opp_id)
    if o is None or o.tenant_id != tenant_id:
        raise HTTPException(404, "idea not found")
    if o.category == "realestate":
        raise HTTPException(409, "real estate ideas are research only")
    sc = o.scores or {}
    plan = sc.get("plan") or {}
    steps = clean_steps(plan.get("steps") or [])
    if not steps:
        raise HTTPException(409, "this idea has no step plan yet: run a new scan")
    biz = body.business_id or (uuid.UUID(sc["business_id"]) if sc.get("business_id") else None)
    if biz is None:  # the first business of the idea's line
        biz = db.scalar(select(Business.id).where(Business.tenant_id == tenant_id,
                                                  Business.line == o.category).limit(1))
    if biz is None or db.scalar(select(Business.id).where(
            Business.id == biz, Business.tenant_id == tenant_id)) is None:
        line = BY_KEY[o.category].name if o.category in BY_KEY else o.category
        raise HTTPException(409, f"add a business for {line} first, then propose this launch")
    plan_text = "\n".join(f"{i}. {s['title']} ({s['kind']})" for i, s in enumerate(steps, 1))
    la = Launch(tenant_id=tenant_id, business_id=biz, opportunity_id=o.id,
                title=f"Venture: {o.title}"[:200], plan=f"{o.summary or ''}\n\n{plan_text}",
                proposed_by="jackson", status="proposed", version=1)
    db.add(la)
    db.flush()
    for i, s in enumerate(steps, 1):
        db.add(LaunchStep(tenant_id=tenant_id, launch_id=la.id, seq=i, kind=s["kind"],
                          title=s["title"], params=s["params"]))
    db.flush()
    out = {**_out(db, la, with_metrics=False),
           "suggested_scope": scope_for(steps, plan.get("budget_usd"), plan.get("days"))}
    db.commit()
    return out


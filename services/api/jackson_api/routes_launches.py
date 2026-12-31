"""Launch approvals API (phase 21, ADR-032). Only the OWNER approves, edits, resumes or
revokes a launch; Jackson can only propose one and stop one."""

import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select

from . import launches as L
from .deps import DB, TenantMember, TenantWriter
from .governance import audit
from .models import Business, Launch, LaunchSignal, Opportunity, WorkflowRun
from .runs import CommandError, control_run, create_run

router = APIRouter()


def _owner(m):
    if m.role != "owner":
        raise HTTPException(403, "only the owner can approve or change a launch")


class Channels(BaseModel):
    shopify_publish: bool = False
    social_accounts: list[str] = Field(default_factory=list, max_length=20,
                                       description="e.g. instagram, tiktok")
    email_lists: list[str] = Field(default_factory=list, max_length=20,
                                   description="campaign list names (audience.list)")
    ads: bool = False
    ad_platforms: list[Literal["meta", "tiktok", "google"]] = Field(
        default_factory=list, description="which ad platforms may spend (needs ads=true)")
    community_admin: bool = Field(default=False, description="Jackson may set up channels, "
                                  "roles and a welcome in Steady's community (ADR-064)")

    def stored(self) -> dict:
        return {"shopify_publish": self.shopify_publish,
                "social": {"accounts": sorted({a.strip().lower() for a in self.social_accounts
                                               if a.strip()})},
                "email": {"lists": sorted({x.strip() for x in self.email_lists if x.strip()})},
                "ads": self.ads,
                "ad_platforms": sorted(set(self.ad_platforms)) if self.ads else [],
                "community_admin": self.community_admin}


class KillRules(BaseModel):
    max_cac_cents: int | None = Field(default=None, gt=0)
    zero_sales_after_days: int | None = Field(default=None, ge=1, le=90)


class Scope(BaseModel):
    total_budget_cents: int = Field(ge=0, le=100_000_000)
    daily_cap_cents: int = Field(ge=0, le=100_000_000)
    duration_days: int = Field(ge=1, le=90)
    channels: Channels = Field(default_factory=Channels)
    kill_rules: KillRules = Field(default_factory=KillRules)

    @model_validator(mode="after")
    def _caps(self):
        if self.daily_cap_cents > self.total_budget_cents:
            raise ValueError("daily cap can't be more than the total budget")
        return self


class LaunchIn(Scope):
    business_id: uuid.UUID
    opportunity_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=200)
    plan: str = Field(default="", max_length=20_000)


def _out(db, la: Launch, with_metrics=True) -> dict:
    ch = la.channels or {}
    d = {"id": str(la.id), "business_id": str(la.business_id),
         "opportunity_id": str(la.opportunity_id) if la.opportunity_id else None,
         "title": la.title, "plan": la.plan, "proposed_by": la.proposed_by,
         "status": la.status, "status_reason": la.status_reason,
         "total_budget_cents": la.total_budget_cents, "daily_cap_cents": la.daily_cap_cents,
         "channels": {"shopify_publish": bool(ch.get("shopify_publish")),
                      "social_accounts": (ch.get("social") or {}).get("accounts", []),
                      "email_lists": (ch.get("email") or {}).get("lists", []),
                      "ads": bool(ch.get("ads")),
                      "ad_platforms": ch.get("ad_platforms") or [],
                      "community_admin": bool(ch.get("community_admin"))},
         "kill_rules": la.kill_rules, "starts_at": la.starts_at, "ends_at": la.ends_at,
         "version": la.version, "approved_by": str(la.approved_by) if la.approved_by else None,
         "approved_at": la.approved_at, "created_at": la.created_at}
    if with_metrics and la.status not in ("proposed", "rejected"):
        d["metrics"] = L.metrics(db, la)
    d["steps"] = _steps(db, la)
    return d


def _steps(db, la: Launch) -> list[dict]:
    """A venture's plan (ADR-063): each step and where it stands."""
    from .models import LaunchStep
    from .ventures import STEPS, hands_missing

    rows = db.scalars(select(LaunchStep).where(LaunchStep.launch_id == la.id)
                      .order_by(LaunchStep.seq)).all()
    return [{"id": str(r.id), "seq": r.seq, "kind": r.kind, "title": r.title,
             "params": r.params, "status": r.status, "ask": r.ask, "result": r.result,
             "what": STEPS.get(r.kind, {}).get("what"),
             "hands_missing": hands_missing(r.kind, r.params) if r.kind in STEPS else [],
             "done_at": r.done_at.isoformat() if r.done_at else None} for r in rows]


def _run_steps(db, la: Launch, user_id, why: str, force: bool = False) -> str | None:
    """Start (or continue) Jackson's work on a venture's steps inside the launch scope.
    force (ADR-217): an approval always queues a job, even with nothing pending; the
    worker then reports the plan's real state instead of the approval ending in silence."""
    from .models import LaunchStep

    if not force and not db.scalar(select(func.count()).select_from(LaunchStep).where(
            LaunchStep.launch_id == la.id, LaunchStep.status.in_(("pending", "running")))):
        return None
    run, _ = create_run(db, la.tenant_id, user_id, {
        "type": "EXECUTE", "business_id": la.business_id,
        "objective": f"Venture: {la.title} ({why})"[:2000],
        "idempotency_key": f"venture-{la.id}-{uuid.uuid4().hex[:12]}"}, launch_id=la.id,
        first_task={"kind": "venture_step", "title": f"Run the plan: {la.title}"[:200],
                    "tool_scope": [], "input": {"launch_id": str(la.id)}})
    return str(run.id)


def _resume(db, la: Launch, user_id, why: str) -> str | None:
    """ADR-218: setup is complete: steps that waited for a connection go back in the
    queue (steps that wait for Steady himself keep waiting) and a job runs them."""
    from .models import LaunchStep

    for st in db.scalars(select(LaunchStep).where(LaunchStep.launch_id == la.id,
                                                  LaunchStep.status == "waiting_human",
                                                  LaunchStep.kind != "human")):
        st.status, st.ask = "pending", None
    db.flush()
    return _run_steps(db, la, user_id, why, force=True) if la.status == "active" else None


def _get(db, tenant_id, lid) -> Launch:
    la = db.get(Launch, lid)
    if la is None or la.tenant_id != tenant_id:
        raise HTTPException(404, "launch not found")
    return la


def _apply_scope(la: Launch, s: Scope, start: bool) -> None:
    la.total_budget_cents, la.daily_cap_cents = s.total_budget_cents, s.daily_cap_cents
    la.channels, la.kill_rules = s.channels.stored(), s.kill_rules.model_dump(exclude_none=True)
    if start:
        la.starts_at = L.now()
    la.ends_at = la.starts_at + timedelta(days=s.duration_days)


@router.get("/tenants/{tenant_id}/launches")
def list_launches(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> list[dict]:
    rows = db.scalars(select(Launch).where(Launch.tenant_id == tenant_id)
                      .order_by(Launch.created_at.desc()).limit(100)).all()
    for la in rows:  # keep statuses honest whenever the owner looks
        L.check_health(db, la)
    out = [_out(db, la) for la in rows]
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/launches/{lid}")
def get_launch(tenant_id: uuid.UUID, lid: uuid.UUID, member: TenantMember, db: DB) -> dict:
    la = _get(db, tenant_id, lid)
    L.check_health(db, la)
    out = _out(db, la)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/launches", status_code=201)
def create_launch(tenant_id: uuid.UUID, body: LaunchIn, writer: TenantWriter, db: DB) -> dict:
    """The owner's ONE approval for a launch: scope, budget, caps, window, kill rules."""
    _owner(writer)
    if db.scalar(select(Business.id).where(Business.id == body.business_id,
                                           Business.tenant_id == tenant_id)) is None:
        raise HTTPException(422, "business not found")
    if body.opportunity_id and db.scalar(select(Opportunity.id).where(
            Opportunity.id == body.opportunity_id, Opportunity.tenant_id == tenant_id)) is None:
        raise HTTPException(422, "opportunity not found")
    la = Launch(tenant_id=tenant_id, business_id=body.business_id,
                opportunity_id=body.opportunity_id, title=body.title, plan=body.plan,
                proposed_by="owner", status="active", approved_by=writer.user_id,
                approved_at=func.now(), version=1)
    _apply_scope(la, body, start=True)
    db.add(la)
    db.flush()
    audit(db, tenant_id, writer.user_id, "launch.approved", "Launch", la.id,
          scope=_scope_record(la))
    db.flush()
    db.refresh(la)
    out = _out(db, la)
    db.commit()
    return out


def _scope_record(la: Launch) -> dict:
    return {"total_budget_cents": la.total_budget_cents, "daily_cap_cents": la.daily_cap_cents,
            "channels": la.channels, "kill_rules": la.kill_rules,
            "ends_at": la.ends_at.isoformat() if la.ends_at else None, "version": la.version}



def _prepare_sites(db, tenant_id, la, user_id) -> None:
    """ADR-083: a plan's site_build steps get their draft site record now, under Steady's
    approval (agents can't create sites). Nothing is hosted or launched."""
    from .models import Business, LaunchStep, SiteProject
    from .routes_sites import Requirements

    biz = db.get(Business, la.business_id) if la.business_id else None
    for st in db.scalars(select(LaunchStep).where(LaunchStep.launch_id == la.id,
                                                  LaunchStep.kind == "site_build")).all():
        p = dict(st.params or {})
        if db.scalar(select(SiteProject.id).where(
                SiteProject.tenant_id == tenant_id,
                SiteProject.requirements["launch_step_id"].as_string() == str(st.id))):
            continue
        name = str(p.get("business_name") or (biz.name if biz else "") or la.title)[:120]
        req = Requirements.model_validate({
            "business_name": name if len(name) >= 2 else "My business",
            "tagline": (str(p.get("tagline") or name) + "   ")[:200].strip() or name,
            "intro": str(p.get("intro") or "")[:5000], "about": str(p.get("about") or "")[:10000],
            "contact_email": p.get("contact_email") or None}).model_dump()
        req["launch_step_id"] = str(st.id)  # how the step finds its draft site
        site = SiteProject(tenant_id=tenant_id, business_id=la.business_id,
                           name=f"{name} site"[:200], requirements=req, status="draft")
        db.add(site)
        db.flush()
        audit(db, tenant_id, user_id, "site.created", "SiteProject", site.id,
              via="launch approval")

@router.post("/tenants/{tenant_id}/launches/{lid}/approve")
def approve_proposal(tenant_id: uuid.UUID, lid: uuid.UUID, body: Scope, writer: TenantWriter,
                     db: DB) -> dict:
    """Approve a launch Jackson proposed, with the owner's scope."""
    _owner(writer)
    la = _get(db, tenant_id, lid)
    if la.status != "proposed":
        raise HTTPException(409, f"launch is {la.status}")
    la.status, la.approved_by, la.approved_at = "active", writer.user_id, func.now()
    _apply_scope(la, body, start=True)
    audit(db, tenant_id, writer.user_id, "launch.approved", "Launch", la.id,
          scope=_scope_record(la))
    _prepare_sites(db, tenant_id, la, writer.user_id)
    db.flush()
    db.refresh(la)
    try:  # a venture: Jackson starts on its steps right away, no further asks in scope
        run_id = _run_steps(db, la, writer.user_id, "approved", force=True)
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    from .jobs import view as job_view

    out = {**_out(db, la), "run_id": run_id, "job": job_view(db, tenant_id, run_id)}
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/launches/{lid}/steps/{sid}/done")
def step_done(tenant_id: uuid.UUID, lid: uuid.UUID, sid: uuid.UUID, writer: TenantWriter,
              db: DB) -> dict:
    """Steady did the one thing Jackson asked for (or connected the missing account).
    Jackson continues by himself."""
    from .models import LaunchStep

    _owner(writer)
    la = _get(db, tenant_id, lid)
    st = db.get(LaunchStep, sid)
    if st is None or st.launch_id != la.id:
        raise HTTPException(404, "step not found")
    if st.status != "waiting_human":
        raise HTTPException(409, f"step is {st.status}")
    # a human step is now done; a step that waited for a connection gets tried again
    st.status = "done" if st.kind == "human" else "pending"
    st.result = {"by": "steady"} if st.kind == "human" else None
    st.done_at = func.now() if st.kind == "human" else None
    audit(db, tenant_id, writer.user_id, "launch.step_done", "Launch", la.id,
          step=st.title, kind=st.kind)
    db.flush()
    run_id = None
    if la.status == "active":
        try:
            run_id = _run_steps(db, la, writer.user_id, f"continuing after: {st.title}")
        except CommandError as e:
            db.rollback()
            raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    out = {**_out(db, la), "run_id": run_id}
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/launches/{lid}/steps/{sid}/skip")
def step_skip(tenant_id: uuid.UUID, lid: uuid.UUID, sid: uuid.UUID, writer: TenantWriter,
              db: DB) -> dict:
    """ADR-081: Steady skips a step that waits on him (e.g. a key he won't connect now).
    It is recorded as skipped by Steady and the plan moves on; nothing is done for it."""
    from .models import LaunchStep

    _owner(writer)
    la = _get(db, tenant_id, lid)
    st = db.get(LaunchStep, sid)
    if st is None or st.launch_id != la.id:
        raise HTTPException(404, "step not found")
    if st.status != "waiting_human":
        raise HTTPException(409, f"step is {st.status}")
    st.status, st.result, st.done_at = "skipped", {"skipped": "by Steady", "ask": st.ask}, \
        func.now()
    audit(db, tenant_id, writer.user_id, "launch.step_skipped", "Launch", la.id,
          step=st.title, kind=st.kind)
    db.flush()
    run_id = None
    if la.status == "active":
        try:
            run_id = _run_steps(db, la, writer.user_id, f"continuing after skipping: {st.title}")
        except CommandError as e:
            db.rollback()
            raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    out = {**_out(db, la), "run_id": run_id}
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/launches/{lid}/reject")
def reject_proposal(tenant_id: uuid.UUID, lid: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    _owner(writer)
    la = _get(db, tenant_id, lid)
    if la.status != "proposed":
        raise HTTPException(409, f"launch is {la.status}")
    la.status = "rejected"
    audit(db, tenant_id, writer.user_id, "launch.rejected", "Launch", la.id)
    out = _out(db, la, with_metrics=False)
    db.commit()
    return out


@router.patch("/tenants/{tenant_id}/launches/{lid}")
def edit_scope(tenant_id: uuid.UUID, lid: uuid.UUID, body: Scope, writer: TenantWriter,
               db: DB) -> dict:
    """Owner edits the scope (raise/lower budget, change channels, extend). New version,
    old and new scope both kept in the audit log."""
    _owner(writer)
    la = _get(db, tenant_id, lid)
    if la.status not in ("active", "paused"):
        raise HTTPException(409, f"launch is {la.status}")
    before = _scope_record(la)
    _apply_scope(la, body, start=False)
    la.version += 1
    audit(db, tenant_id, writer.user_id, "launch.scope_changed", "Launch", la.id,
          before=before, after=_scope_record(la))
    db.flush()
    db.refresh(la)
    out = _out(db, la)
    db.commit()
    return out


def _runs(db, la) -> list[WorkflowRun]:
    return db.scalars(select(WorkflowRun).where(
        WorkflowRun.launch_id == la.id,
        WorkflowRun.status.not_in(("succeeded", "failed", "canceled")))).all()


class StartIn(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=200)
    objective: str | None = Field(default=None, max_length=2000)


@router.post("/tenants/{tenant_id}/launches/{lid}/start", status_code=202)
def start(tenant_id: uuid.UUID, lid: uuid.UUID, body: StartIn, writer: TenantWriter,
          db: DB) -> dict:
    """Start Jackson's work for the launch: a run whose every action is checked against
    the launch scope (in scope: runs alone; out of scope: approvals inbox)."""
    _owner(writer)
    la = _get(db, tenant_id, lid)
    if la.status != "active":
        raise HTTPException(409, f"launch is {la.status}")
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "EXECUTE", "business_id": la.business_id,
            "objective": body.objective or f"Launch: {la.title}. {la.plan}"[:2000],
            "idempotency_key": body.idempotency_key}, launch_id=la.id)
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    run_id = run.id
    db.commit()
    return {"run_id": str(run_id)}


class SignalIn(BaseModel):
    kind: Literal["sale", "refund", "send", "bounce", "complaint", "platform_error"]
    quantity: int = Field(default=1, ge=0, le=100_000)
    amount_cents: int = Field(default=0, ge=0, le=100_000_000)
    external_ref: str | None = Field(default=None, max_length=300)


@router.post("/tenants/{tenant_id}/launches/{lid}/signals", status_code=201)
def add_signal(tenant_id: uuid.UUID, lid: uuid.UUID, body: SignalIn, writer: TenantWriter,
               db: DB) -> dict:
    """Record an outcome by hand (e.g. a sale) until a connector reports it."""
    la = _get(db, tenant_id, lid)
    db.add(LaunchSignal(tenant_id=tenant_id, launch_id=la.id, source="owner",
                        **body.model_dump()))
    db.flush()
    status = L.check_health(db, la)
    db.commit()
    return {"recorded": True, "launch_status": la.status, "changed_to": status}


def propose_handler(ctx):
    """Jackson proposes a launch (status 'proposed', no scope). The owner sets the scope
    and approves it; the worker role can't create anything but a proposal."""
    from .worker import TaskResult
    from .worker_errors import NonRetryableError

    inp = ctx.input or {}
    with ctx.db_session() as db:
        opp = db.get(Opportunity, uuid.UUID(inp["opportunity_id"])) \
            if inp.get("opportunity_id") else None
        if opp is not None and opp.tenant_id != ctx.tenant_id:
            opp = None
        business_id = (opp.business_id if opp and opp.business_id else ctx.business_id)
        if business_id is None:
            raise NonRetryableError("a launch needs a business")
        la = Launch(tenant_id=ctx.tenant_id, business_id=business_id,
                    opportunity_id=opp.id if opp else None,
                    title=(inp.get("title") or (f"Launch {opp.title}" if opp else "Launch"))[:200],
                    plan=(inp.get("plan") or "")[:20_000], proposed_by="jackson",
                    status="proposed", version=1)
        db.add(la)
        db.flush()
        lid = str(la.id)
        db.commit()
    return TaskResult({"launch_id": lid, "status": "proposed",
                       "next": "the owner sets budget, caps, channels and kill rules"})


# Declared last so the fixed paths above (approve, reject, start, signals) win.
@router.post("/tenants/{tenant_id}/launches/{lid}/{action}")
def control(tenant_id: uuid.UUID, lid: uuid.UUID, action: Literal["pause", "resume", "revoke"],
            writer: TenantWriter, db: DB) -> dict:
    _owner(writer)
    la = _get(db, tenant_id, lid)
    if action == "pause":
        if la.status != "active":
            raise HTTPException(409, f"launch is {la.status}")
        la.status, la.status_reason = "paused", "paused by the owner"
    elif action == "resume":
        if la.status not in ("paused", "killed", "completed"):
            raise HTTPException(409, f"launch is {la.status}")
        if la.ends_at and L.now() >= la.ends_at:
            raise HTTPException(409, "the launch window has ended; extend it first")
        la.status, la.status_reason = "active", None
    else:  # revoke: ends the launch and cancels its unfinished runs
        if la.status in ("revoked", "rejected", "expired"):
            raise HTTPException(409, f"launch is {la.status}")
        la.status, la.status_reason = "revoked", "revoked by the owner"
        from .contracts import CommandType

        for run in _runs(db, la):
            control_run(db, run, CommandType.STOP, writer.user_id)
    audit(db, tenant_id, writer.user_id, f"launch.{action}", "Launch", la.id)
    db.flush()
    out = _out(db, la)
    db.commit()
    return out

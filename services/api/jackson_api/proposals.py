"""Proposed agents as plain-words cards with one-tap approval (ADR-145).

Each draft agent in the Agent Factory gets a card that answers three questions:
  What would it do?  its objective, what it makes (drafts only) and what it can read.
  What does it cost? the real average cost of an agent run on this account in the last 30 days
                     when there is one; otherwise an ESTIMATE from the model's list price.
  What's the risk?   low or medium, with the reason, from the tools it holds and its job.
The card also lists what would stop approval (a tool not granted, the active-agent cap).

Approve is one tap, and the gates don't change. If the agent already passed its sandbox test
it is switched on now. Otherwise the tap starts the test, and the agent is switched on when
the test passes, only if every gate still holds then. A failed test or a blocked gate is
reported on the card in plain words. Only the owner can approve.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

# A typical agent step: about 3,000 tokens in and 1,500 out (ESTIMATE, used until real runs exist).
TYPICAL_IN, TYPICAL_OUT = 3000, 1500
TOOL_WORDS = {"web.fetch": "reads public web pages", "web.firecrawl": "reads web pages "
              "through Firecrawl (about 2¢ a page)"}
# Jobs that touch money or customers: still drafts only, but say why it's not "low".
MEDIUM = {
    "paid-social-strategist": "it plans ad spend. It only drafts paused campaigns; spending "
                              "still needs your yes",
    "ad-creative-strategist": "its copy is meant for paid ads. Nothing runs without your yes",
    "support-responder": "it writes to your customers. They're drafts, and money or refund "
                         "questions come to you",
    "email-strategist": "it writes emails for your list. Drafts only, opted-in people only",
    "reddit-community-builder": "it drafts posts for public communities. Nothing is posted "
                                "without your yes",
}
STEP = {"approved": "Approved: it's on its floor now.",
        "testing": "Testing it in the sandbox. It switches on if the test passes.",
        "test_failed": "Its sandbox test failed, so it wasn't switched on.",
        "blocked": "Can't switch on yet.",
        "ready": "Its sandbox test passed: one tap switches it on.",
        "untested": "One tap tests it in the sandbox, then switches it on if it passes."}


def _usd(micros: int) -> str:
    c = micros / 1e4  # cents
    return f"about {c:.0f}¢" if c >= 1 else "under 1¢"


def _route_price(profile: str) -> tuple[str, int | None]:
    from .models_ai.base import cost_micros
    from .models_ai.router import DEFAULT_ROUTES

    _, model, _ = DEFAULT_ROUTES.get(profile, DEFAULT_ROUTES["standard"])
    return model, cost_micros(model, TYPICAL_IN, TYPICAL_OUT)


def real_average(db, tenant_id) -> tuple[int, int] | None:
    """(average model cost per agent run in micros, runs) over the last 30 days, or None."""
    from .models import ModelUsage, Task

    since = datetime.now(UTC) - timedelta(days=30)
    per_task = (select(Task.id, func.sum(ModelUsage.cost_usd_micros).label("c"))
                .join(ModelUsage, ModelUsage.task_id == Task.id)
                .where(Task.tenant_id == tenant_id, Task.kind == "agent",
                       ModelUsage.mode == "live", ModelUsage.created_at >= since)
                .group_by(Task.id).subquery())
    n, avg = db.execute(select(func.count(), func.avg(per_task.c.c))).one()
    return (int(avg), int(n)) if n else None


def cost(db, tenant_id, spec, avg=None) -> dict:
    model, est = _route_price(spec.model_profile or "standard")
    tests = len(spec.success_tests or []) or 1
    if avg:
        micros, n = avg
        return {"per_run_micros": micros, "basis": "real",
                "words": f"{_usd(micros)} a run (your agents' real average, {n} run(s) in "
                         "30 days)",
                "test_words": f"testing it: {_usd(micros * tests)}"}
    if est is None:
        return {"per_run_micros": None, "basis": "unknown",
                "words": f"no price on file for {model}", "test_words": ""}
    return {"per_run_micros": est, "basis": "estimate",
            "words": f"{_usd(est)} a run (ESTIMATE: {model} list price, a typical step)",
            "test_words": f"testing it: {_usd(est * tests)} (ESTIMATE)"}


def risk(spec) -> dict:
    from .re_agents import MEDIUM as RE_MEDIUM

    tools = list(spec.allowed_tools or [])
    reads = [TOOL_WORDS.get(t, f"uses {t}") for t in tools]
    if spec.name in MEDIUM:
        return {"level": "medium", "why": MEDIUM[spec.name] + "."}
    if spec.name in RE_MEDIUM:  # ADR-205
        return {"level": "medium", "why": RE_MEDIUM[spec.name][0].upper()
                + RE_MEDIUM[spec.name][1:] + "."}
    why = "Drafts only: nothing is posted, sent or paid without your yes."
    if reads:
        why += " It " + " and ".join(reads) + "."
    return {"level": "low", "why": why}


def _latest_eval(db, spec) -> tuple[str | None, dict | None]:
    """('queued'|'running'|'succeeded'|'failed', output) of this version's newest test."""
    from .models import Task

    t = db.scalars(select(Task).where(Task.agent_spec_id == spec.id, Task.kind == "agent_eval")
                   .order_by(Task.created_at.desc()).limit(1)).first()
    return (t.status, t.output if isinstance(t.output, dict) else None) if t else (None, None)


def blockers(db, tenant_id, spec, granted: set[str] | None = None,
             active: int | None = None) -> list[str]:
    """What would stop switching it on, in plain words (empty: nothing)."""
    from .agents import MAX_ACTIVE_SPECS, validate_spec
    from .models import AgentSpec, ToolGrant

    out = []
    v = validate_spec(spec)
    if not v["ok"]:
        out.append("its setup is invalid: " + "; ".join(map(str, v["errors"]))[:200])
    if granted is None:
        granted = {g.tool_name for g in db.scalars(select(ToolGrant).where(
            ToolGrant.tenant_id == tenant_id, ToolGrant.status == "active"))}
    missing = [t for t in spec.allowed_tools or [] if t not in granted]
    if missing:
        out.append("it needs a tool you haven't granted: " + ", ".join(missing)
                   + " (More → Tools)")
    if active is None:
        active = db.scalar(select(func.count()).select_from(AgentSpec).where(
            AgentSpec.tenant_id == tenant_id, AgentSpec.status == "active",
            AgentSpec.name != spec.name)) or 0
    if active >= MAX_ACTIVE_SPECS:
        out.append(f"you already have {MAX_ACTIVE_SPECS} agents on (the cap): retire one first")
    return out


def state(db, spec, blocks: list[str]) -> str:
    if spec.status == "active":
        return "approved"
    status, out = _latest_eval(db, spec)
    if status in ("queued", "running"):
        return "testing"
    if blocks:
        return "blocked"
    if status == "succeeded" and out and out.get("passed"):
        return "ready"
    if status in ("succeeded", "failed"):
        return "test_failed"
    return "untested"


def card(db, tenant_id, spec, granted=None, active=None, avg=None) -> dict:
    from .agency_agents import AGENCY_AGENTS
    from .re_agents import NAMES as RE_NAMES
    from .re_agents import SOURCE as RE_SOURCE

    blocks = blockers(db, tenant_id, spec, granted, active)
    st = state(db, spec, blocks)
    tools = list(spec.allowed_tools or [])
    source = "The Agency (MIT)" if spec.name in {a[0] for a in AGENCY_AGENTS} else (
        RE_SOURCE if spec.name in RE_NAMES else
        "Jackson" if spec.created_by in ("agent", "factory") else spec.created_by)
    return {"what": spec.objective, "makes": "drafts only, for your review",
            "reads": [TOOL_WORDS.get(t, t) for t in tools] or ["only what you give it"],
            "cost": cost(db, tenant_id, spec, avg), "risk": risk(spec), "blockers": blocks,
            "state": st, "state_words": STEP[st], "source": source}


def approve(db, tenant_id, user_id, spec) -> dict:
    """One tap. Switches it on now if it passed its test; else starts the test and switches
    it on when it passes. Gates are checked first so a blocked agent isn't tested for nothing."""
    from .governance import audit
    from .runs import create_run

    if spec.status == "active":
        return {"status": "approved", "message": f"{spec.name} is already on."}
    blocks = blockers(db, tenant_id, spec)
    if blocks:
        return {"status": "blocked", "message": f"Can't switch {spec.name} on: {blocks[0]}.",
                "blockers": blocks}
    status, out = _latest_eval(db, spec)
    if status == "succeeded" and out and out.get("passed"):
        activate(db, tenant_id, user_id, spec, out, how="one tap")
        return {"status": "approved", "message": f"{spec.name} approved: it's flying to its floor."}
    if status in ("queued", "running"):
        return {"status": "testing", "message": f"{spec.name} is already being tested."}
    run, _ = create_run(db, tenant_id, user_id, {
        "type": "SIMULATE", "objective": f"Evaluate agent {spec.name} v{spec.version}",
        "idempotency_key": f"approve-{spec.id}-{uuid.uuid4().hex[:8]}"}, first_task={
        "kind": "agent_eval", "title": f"Evaluate {spec.name} v{spec.version}",
        "agent_spec_id": spec.id, "tool_scope": [],
        "input": {"spec_id": str(spec.id), "approve_by": str(user_id)}})
    audit(db, tenant_id, user_id, "agent.approve_requested", "AgentSpec", spec.id,
          name=spec.name, version=spec.version, run_id=str(run.id))
    return {"status": "testing", "run_id": str(run.id),
            "message": f"Testing {spec.name} in the sandbox. It switches on if it passes."}


def activate(db, tenant_id, user_id, spec, ev: dict, how: str = "approve") -> None:
    """Switch it on (the gates were checked by the caller). Retires an older active
    version of the same name; the City shows the hire (a real agent.hired event)."""
    from .governance import audit
    from .models import AgentSpec
    from .routes_agents import _hired

    for other in db.scalars(select(AgentSpec).where(
            AgentSpec.tenant_id == tenant_id, AgentSpec.name == spec.name,
            AgentSpec.status == "active", AgentSpec.id != spec.id)):
        other.status = "retired"
    spec.status = "active"
    audit(db, tenant_id, user_id, "agent.activated", "AgentSpec", spec.id,
          name=spec.name, version=spec.version, evaluation_mode=ev.get("mode"), how=how)
    _hired(db, spec)


def after_eval(db, task, output) -> str | None:
    """Settle one finished sandbox test that the owner tapped Approve on: switch the agent on
    if it passed and every gate still holds. Returns what happened, or None when no approval
    was waiting. Runs on the API side (settle_approvals), never in the worker: the worker's
    database role can't change agents, and that boundary stays."""
    from .governance import audit
    from .models import AgentSpec, AuditEvent

    by = (task.input or {}).get("approve_by")
    if not by or task.agent_spec_id is None:
        return None
    spec = db.get(AgentSpec, task.agent_spec_id)
    if spec is None or spec.status != "draft":
        return None
    said = db.scalar(select(AuditEvent.id).where(
        AuditEvent.tenant_id == task.tenant_id, AuditEvent.entity_id == spec.id,
        AuditEvent.action.in_(("agent.approve_failed_test", "agent.approve_blocked")),
        AuditEvent.data["task_id"].as_string() == str(task.id)).limit(1))
    if said is not None:
        return None  # already settled (and said) for this test
    try:
        by = uuid.UUID(str(by))
    except ValueError:
        by = None  # still settled; the audit just has no actor
    if not (isinstance(output, dict) and output.get("passed")):
        audit(db, task.tenant_id, by, "agent.approve_failed_test", "AgentSpec", spec.id,
              name=spec.name, version=spec.version, task_id=str(task.id))
        return "test_failed"
    blocks = blockers(db, task.tenant_id, spec)
    if blocks:
        audit(db, task.tenant_id, by, "agent.approve_blocked", "AgentSpec", spec.id,
              name=spec.name, reason=blocks[0], task_id=str(task.id))
        return "blocked"
    activate(db, task.tenant_id, by, spec, output, how="one tap, after its test")
    return "approved"


def settle_approvals(db, tenant_id) -> list[str]:
    """Finish one-tap approvals whose sandbox test has ended. Called when the cards, the
    City or the agents list are read, so an approved agent switches on as soon as anyone
    looks after its test. Never raises: a read must not fail because of this."""
    from .models import AgentSpec, Task

    done: list[str] = []
    try:
        with db.begin_nested():
            tasks = db.scalars(select(Task).join(AgentSpec, AgentSpec.id == Task.agent_spec_id)
                               .where(Task.tenant_id == tenant_id, Task.kind == "agent_eval",
                                      Task.status.in_(("succeeded", "failed")),
                                      AgentSpec.status == "draft",
                                      Task.input["approve_by"].as_string().is_not(None))
                               .order_by(Task.created_at.desc()).limit(20)).all()
            for t in tasks:
                r = after_eval(db, t, t.output)
                if r:
                    done.append(r)
        if done:
            from .db import bind_tenant

            db.commit()
            bind_tenant(db, tenant_id)  # the scope dies with the transaction; the read goes on
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("settling one-tap approvals failed")
    return done


def proposal_cards(db, tenant_id, limit: int = 20) -> dict:
    """The newest draft of each proposed agent, as cards; plus the cap."""
    from .agents import MAX_ACTIVE_SPECS
    from .models import AgentSpec, ToolGrant

    settle_approvals(db, tenant_id)
    granted = {g.tool_name for g in db.scalars(select(ToolGrant).where(
        ToolGrant.tenant_id == tenant_id, ToolGrant.status == "active"))}
    active_names = set(db.scalars(select(AgentSpec.name).where(
        AgentSpec.tenant_id == tenant_id, AgentSpec.status == "active")))
    avg = real_average(db, tenant_id)
    out, seen = [], set()
    for d in db.scalars(select(AgentSpec).where(
            AgentSpec.tenant_id == tenant_id, AgentSpec.status == "draft")
            .order_by(AgentSpec.created_at.desc()).limit(60)):
        if d.name in seen:
            continue
        seen.add(d.name)
        active = len(active_names - {d.name})
        out.append({"id": str(d.id), "name": d.name, "role": d.role, "version": d.version,
                    "upgrade": d.name in active_names, **card(db, tenant_id, d, granted,
                                                              active, avg)})
        if len(out) >= limit:
            break
    return {"proposals": out, "active": len(active_names), "cap": MAX_ACTIVE_SPECS}

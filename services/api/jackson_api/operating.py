"""ADR-136: how Jackson keeps working hands-off. Four patterns, all from real rows:

- Goal ancestry: every run knows *why* it exists, as a chain from the company's mission,
  through the Launch Steady approved and any parent run, down to the run itself. The
  planner sees the chain, and Ops shows it ("Why: ...").
- Atomic task checkout: already the worker's claim (SELECT ... FOR UPDATE SKIP LOCKED with
  a lease), so two workers never take the same task. Nothing new here; it is tested.
- Heartbeat wakeups: every WAKE_EVERY the worker wakes each business's agents. A wakeup
  only reads: it lists the work waiting (queued tasks, approvals waiting on Steady), repairs
  a run left open with no work in it, and reminds Steady once a day about an approval that
  has waited a day. No model calls, no spend, nothing sent.
- Playbook memory (Hermes): when a run that Steady approved finishes well, the steps that
  worked are saved as a reusable "playbook" memory. The planner recalls it the next time a
  similar command comes in, and cites it.

Revisioned agent configs with rollback are AgentSpec versions (phase 12, routes_agents.py):
every edit is a new version, activation needs a passing evaluation, and rollback re-activates
the previous passing version. This module adds the version history read for the console.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import JSONB

from .contracts import TERMINAL_TASK_STATES, TaskState

WAKE_EVERY = timedelta(minutes=15)
APPROVAL_NUDGE_AFTER = timedelta(days=1)
STALE_RUN_AFTER = timedelta(minutes=10)
MAX_PARENTS = 5


# --- Goal ancestry -------------------------------------------------------------------------

def _first_sentence(text: str, n: int = 160) -> str:
    t = " ".join((text or "").split())
    cut = t.find(". ")
    return (t[:cut + 1] if 0 < cut < n else t[:n]).strip()


def ancestry(db, run) -> list[dict]:
    """The chain of why, top (mission) to bottom (this run). Every level is a real row."""
    from .models import Business, Launch, WorkflowRun

    chain: list[dict] = []
    seen = {run.id}
    parents = []
    p = run
    while getattr(p, "parent_run_id", None) and len(parents) < MAX_PARENTS:
        p = db.get(WorkflowRun, p.parent_run_id)
        if p is None or p.id in seen:
            break
        seen.add(p.id)
        parents.append(p)
    bid = run.business_id or next((x.business_id for x in parents if x.business_id), None)
    if bid is not None:
        b = db.get(Business, bid)
        if b is not None:
            mission = _first_sentence(b.description or "") or b.kind
            chain.append({"level": "mission", "text": f"{b.name}: {mission}",
                          "ref": str(b.id)})
    lid = run.launch_id or next((x.launch_id for x in parents if x.launch_id), None)
    if lid is not None:
        la = db.get(Launch, lid)
        if la is not None:
            chain.append({"level": "launch", "ref": str(la.id),
                          "text": f"Launch '{la.title}'" +
                                  (" (approved by Steady)" if la.approved_at else "")})
    for x in reversed(parents):
        chain.append({"level": "parent", "text": x.objective[:200], "ref": str(x.id)})
    chain.append({"level": "run", "text": run.objective[:200], "ref": str(run.id)})
    return chain


def why_line(chain: list[dict]) -> str:
    return " > ".join(c["text"] for c in chain)


# --- Version history (revisioned agent configs) ---------------------------------------------

def history(db, tenant_id, name: str) -> list[dict]:
    """Every version of one agent, newest first, with what changed from the version before."""
    from .models import AgentSpec

    rows = list(db.scalars(select(AgentSpec).where(
        AgentSpec.tenant_id == tenant_id, AgentSpec.name == name)
        .order_by(AgentSpec.version.desc())))
    fields = ("role", "objective", "instructions", "model_profile", "allowed_tools",
              "budget_cents_per_run", "max_concurrency", "max_runtime_s", "escalation")
    by_id = {r.id: r for r in rows}
    out = []
    for r in rows:
        prev = by_id.get(r.previous_version_id)
        changed = [f for f in fields if prev is not None and getattr(r, f) != getattr(prev, f)]
        out.append({"id": str(r.id), "version": r.version, "status": r.status,
                    "created_by": r.created_by, "created_at": r.created_at.isoformat(),
                    "changed": changed if prev is not None else ["first version"],
                    "can_roll_back_to": r.status == "retired"})
    return out


# --- Playbook memory (Hermes) -----------------------------------------------------------------

def _approved(db, run) -> str | None:
    """How Steady approved this run, or None. A Launch he approved counts; so does a
    restricted action he said yes to inside the run."""
    from .models import Approval, Launch

    if run.launch_id is not None:
        la = db.get(Launch, run.launch_id)
        if la is not None and la.approved_at is not None:
            return f"Launch '{la.title}'"
    ap = db.scalar(select(Approval).where(Approval.run_id == run.id,
                                          Approval.status == "approved").limit(1))
    if ap is not None:
        from .governance import headline

        return f"approval: {headline(ap.description, 120)}"  # ADR-174
    return None


def playbook_key(run, kinds: list[str]) -> str:
    sig = hashlib.sha256(("|".join([run.command_type, *kinds])).encode()).hexdigest()[:16]
    return f"playbook:{run.command_type.lower()}:{sig}"


def save_playbook(db, run) -> dict | None:
    """After a run Steady approved finishes well: save the steps that worked as one
    reusable memory (kind playbook). Same steps again = the same playbook (no duplicate).
    The worker may only insert memories, so a playbook is never overwritten by an agent."""
    from .memory import write_memory
    from .models import MemoryRecord, Task

    if run.status != TaskState.SUCCEEDED.value:
        return None
    how = _approved(db, run)
    if how is None:
        return None
    tasks = list(db.scalars(select(Task).where(Task.run_id == run.id,
                                               Task.status == TaskState.SUCCEEDED.value)
                            .order_by(Task.sequence)))
    if not tasks:
        return None
    kinds = [t.kind for t in tasks]
    key = playbook_key(run, kinds)
    if db.scalar(select(MemoryRecord.id).where(
            MemoryRecord.tenant_id == run.tenant_id, MemoryRecord.key == key,
            MemoryRecord.status.in_(("active", "pending_confirmation"))).limit(1)):
        return {"key": key, "new": False}
    steps = "; ".join(f"{i}) {t.title[:120]}" for i, t in enumerate(tasks, 1))
    content = (f"Playbook for a {run.command_type} like \"{run.objective[:200]}\": "
               f"{steps}. It worked and Steady approved it ({how}).")
    rec = write_memory(
        db, tenant_id=run.tenant_id, kind="playbook", epistemic="fact", content=content,
        source_type="run", source_ref=str(run.id),
        source_detail={"run_id": str(run.id), "kinds": kinds, "approved": how},
        key=key, business_id=run.business_id, agent="jackson.playbooks")
    return {"key": key, "new": True, "memory_id": str(rec.id)}


# --- Heartbeat wakeups ------------------------------------------------------------------------

def _repair(db, run, now) -> str | None:
    """A run left open with no open task (e.g. a worker died between two writes): close it
    as its tasks say. Returns the new status, or None if the run is fine."""
    from .models import Task
    from .runs import transition

    open_n = db.scalar(select(func.count()).select_from(Task).where(
        Task.run_id == run.id,
        Task.status.not_in([s.value for s in TERMINAL_TASK_STATES]))) or 0
    if open_n or run.paused or run.updated_at > now - STALE_RUN_AFTER:
        return None
    statuses = set(db.scalars(select(Task.status).where(Task.run_id == run.id)))
    if not statuses:
        return None
    new = TaskState.FAILED if TaskState.FAILED.value in statuses else TaskState.SUCCEEDED
    transition(db, run, new)
    return new.value


def wake(db, tenant_id, now: datetime | None = None) -> dict:
    """One heartbeat wakeup for a tenant: read what's waiting, repair stuck runs, nudge
    Steady about old approvals (once a day each). Emits one agent.wakeup event per business
    that has work waiting (a real event; nothing is animated without one)."""
    from .city import emit
    from .models import Approval, Business, Event, Task, WorkflowRun

    now = now or datetime.now(UTC)
    out = {"repaired": [], "nudged": 0, "businesses": 0}
    for run in db.scalars(select(WorkflowRun).where(
            WorkflowRun.tenant_id == tenant_id,
            WorkflowRun.status == TaskState.RUNNING.value)):
        st = _repair(db, run, now)
        if st:
            out["repaired"].append({"run_id": str(run.id), "status": st})
            if st == TaskState.SUCCEEDED.value:
                save_playbook(db, run)
    queued = dict(db.execute(select(WorkflowRun.business_id, func.count(Task.id))
                             .join(Task, Task.run_id == WorkflowRun.id).where(
        Task.tenant_id == tenant_id, Task.status == TaskState.QUEUED.value)
        .group_by(WorkflowRun.business_id)).all())
    waiting = list(db.execute(select(Approval.id, Approval.description, Approval.created_at,
                                     WorkflowRun.business_id)
                              .join(WorkflowRun, WorkflowRun.id == Approval.run_id).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending")).all())
    per_biz: dict = {}
    for aid, desc, created, bid in waiting:
        per_biz.setdefault(bid, []).append((aid, desc, created))
    day = now.strftime("%Y-%m-%d")
    for aid, desc, created, _bid in waiting:
        if created > now - APPROVAL_NUDGE_AFTER:
            continue
        ref = f"{aid}:{day}"
        if db.scalar(select(Event.id).where(
                Event.tenant_id == tenant_id, Event.type == "approval.reminder",
                func.cast(Event.payload, JSONB)["ref"].astext == ref).limit(1)):
            continue
        hours = int((now - created).total_seconds() // 3600)
        emit(db, tenant_id, "approval.reminder", from_=("jaxon", "jaxon"),
             to=("ceo", "steady"), payload={"ref": ref, "approval_id": str(aid),
                                            "text": f"Waiting on your yes for {hours}h: "
                                                    f"{desc[:200]}"})
        out["nudged"] += 1
    names = {b.id: b.name for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id))}
    for bid in set(queued) | set(per_biz):
        q, w = int(queued.get(bid, 0)), len(per_biz.get(bid, []))
        if not q and not w:
            continue
        emit(db, tenant_id, "agent.wakeup", from_=("jaxon", "jaxon"),
             payload={"business": names.get(bid, "Jackson"),
                      "business_id": str(bid) if bid else None, "queued_tasks": q,
                      "waiting_on_steady": w,
                      "text": f"{names.get(bid, 'Jackson')} woke up: {q} task(s) queued, "
                              f"{w} waiting on your yes"})
        out["businesses"] += 1
    return out


def wake_all(db, now: datetime | None = None) -> dict:
    """Worker loop entry: every tenant not on Global Stop."""
    from .models import Tenant

    total = {"tenants": 0, "repaired": 0, "nudged": 0}
    for tid in list(db.scalars(select(Tenant.id).where(Tenant.stopped_at.is_(None)))):
        r = wake(db, tid, now)
        total["tenants"] += 1
        total["repaired"] += len(r["repaired"])
        total["nudged"] += r["nudged"]
    return total

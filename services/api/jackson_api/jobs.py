"""Every approval does something (ADR-217).

Approving anything creates a real queued job (a WorkflowRun with a Task) that a worker
picks up, and the item shows its state in plain words: Queued, Running, Done or Failed,
with the reason. No approval ends in silence.

- Approvals that start work (a Launch, an idea, a launch plan, a campaign, a post) queue
  that work directly: venture_step, content_publish, outreach_send, agent_eval.
- Approvals whose effect is immediate (an agent that already passed its test, a pivot
  pick, a DM's words) queue an `approval_apply` job. The worker reads the result back from
  the database and reports what changed, so the item still goes Queued, Running, Done (or
  Failed, with the reason) like every other approval.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from .models import Task, WorkflowRun
from .worker_errors import NonRetryableError

STUCK_AFTER = timedelta(minutes=10)
LABEL = {"queued": "Queued", "running": "Running", "done": "Done", "failed": "Failed",
         "waiting": "Waiting for you"}


def dispatch(db, tenant_id, user_id, kind: str, entity_id, title: str, *,
             data: dict | None = None, business_id=None) -> WorkflowRun:
    """Queue an `approval_apply` job for an approval whose effect is immediate."""
    from .runs import create_run

    run, _ = create_run(db, tenant_id, user_id, {
        "type": "EXECUTE" if business_id else "BUILD",
        "objective": f"Approved: {title}"[:2000], "business_id": business_id,
        "idempotency_key": f"approved-{kind}-{entity_id}-{uuid.uuid4().hex[:10]}"},
        first_task={"kind": "approval_apply", "title": f"Carry out: {title}"[:200],
                    "tool_scope": [], "input": {"kind": kind, "entity_id": str(entity_id),
                                                "data": data or {}}})
    return run


def view(db, tenant_id, run_id) -> dict | None:
    """The job's state in plain words, from the run's real task rows."""
    if run_id is None:
        return None
    rid = uuid.UUID(str(run_id))
    run = db.get(WorkflowRun, rid)
    if run is None or run.tenant_id != tenant_id:
        return None
    tasks = db.scalars(select(Task).where(Task.run_id == rid).order_by(Task.sequence)).all()
    now = datetime.now(UTC)
    sts = [t.status for t in tasks]
    failed = next((t for t in tasks if t.status == "failed"), None)
    if run.status == "canceled" or "canceled" in sts and not any(
            s in ("queued", "running") for s in sts):
        state, reason = "failed", "it was stopped before it finished"
    elif failed is not None:
        state, reason = "failed", (failed.error or "the step failed")[:300]
    elif "running" in sts or run.status == "running" and not sts:
        cur = next((t for t in tasks if t.status == "running"), None)
        state, reason = "running", f"working on: {cur.title if cur else run.objective}"
    elif "waiting_approval" in sts:
        state, reason = "waiting", "it needs your yes on one action (see Approvals)"
    elif "queued" in sts:
        t = next(t for t in tasks if t.status == "queued")
        when = t.next_attempt_at
        if when is not None and when > now:
            state, reason = "queued", f"queued for {when.isoformat(timespec='minutes')}"
        elif run.paused:
            state, reason = "queued", "paused: press Resume to let it run"
        elif now - (t.created_at or now) > STUCK_AFTER:
            mins = int((now - t.created_at).total_seconds() // 60)
            state, reason = "queued", (f"waiting {mins} min for a worker to pick it up. If "
                                       "this keeps growing, the worker isn't running: check "
                                       "Health on the More tab.")
        else:
            state, reason = "queued", "queued: a worker picks it up in a moment"
    elif sts and all(s == "succeeded" for s in sts):
        last = tasks[-1]
        out = last.output or {}
        state, reason = "done", str(out.get("summary") or out.get("message")
                                    or "finished")[:300]
    else:
        state, reason = "queued", "queued"
    # A venture step that stops on Steady's part ends its task as succeeded; say so plainly
    # so a GO card shows "Waiting on you: ..." and links the plan, never a bare "Done."
    out = tasks[-1].output if tasks and isinstance(tasks[-1].output, dict) else {}
    needs_you = out.get("waiting_on_steady") if state == "done" else None
    return {"run_id": str(rid), "state": state, "label": LABEL[state], "reason": reason,
            "needs_you": str(needs_you)[:300] if needs_you else None,
            "launch_id": str(out["launch_id"]) if out.get("launch_id") else None,
            "step": str(out["step"])[:200] if out.get("step") else None,
            "kind": tasks[0].kind if tasks else None, "title": run.objective[:200],
            "updated_at": max([t.updated_at for t in tasks if t.updated_at] or
                              [run.created_at]).isoformat()}


def recent(db, tenant_id, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(WorkflowRun.id).where(WorkflowRun.tenant_id == tenant_id)
                      .order_by(WorkflowRun.created_at.desc()).limit(limit)).all()
    return [v for v in (view(db, tenant_id, r) for r in rows) if v]


# --- the worker side -------------------------------------------------------------------

def apply_handler(ctx):
    """Carry out an approval whose effect was immediate, and report it from the DB."""
    from .worker import TaskResult

    inp = ctx.input or {}
    kind, eid, data = inp.get("kind"), inp.get("entity_id"), inp.get("data") or {}
    fn = APPLY.get(kind)
    if fn is None:
        raise NonRetryableError(f"Jackson doesn't know how to carry out a '{kind}' approval")
    with ctx.db_session() as db:
        out = fn(db, ctx.tenant_id, uuid.UUID(eid), data)
        db.rollback()  # read-only: the approval itself was saved by the API
    return TaskResult(out)


def _agent(db, tenant_id, eid, data):
    from .models import AgentSpec

    s = db.get(AgentSpec, eid)
    if s is None or s.tenant_id != tenant_id:
        raise NonRetryableError("that agent no longer exists")
    if s.status != "active":
        raise NonRetryableError(f"{s.name} is {s.status}, not on: approve it again")
    return {"agent": s.name, "summary": f"{s.name} is on and takes its next task from the "
                                        "queue."}


def _pivot(db, tenant_id, eid, data):
    from .models import ContentItem

    n = len(db.scalars(select(ContentItem.id).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == eid,
        ContentItem.status == "in_review")).all())
    return {"choice": data.get("choice"),
            "summary": f"Pivot '{data.get('choice')}' applied: {n} draft(s) wait in Preview "
                       "with the change. Nothing was posted or sent."}


def _say(db, tenant_id, eid, data):
    if data.get("choice") == "reject":
        return {"summary": "Rejected: that draft won't be shown again."}
    return {"summary": f"Version {data.get('choice')} of {data.get('key')} is saved and ready "
                       "for you to copy. Jackson never sends DMs or email himself."}


def _noop_check(db, tenant_id, eid, data):
    return {"summary": data.get("summary") or "done"}


def _preview(db, tenant_id, eid, data):
    from . import preview as P
    from .models import ContentItem

    c = db.get(ContentItem, eid)
    if c is None or c.tenant_id != tenant_id:
        raise NonRetryableError("that draft no longer exists")
    if P.sha(c.body) != data.get("hash") or not P.approved(c):
        raise NonRetryableError("the words changed after your yes: look at it in Preview "
                                "again")
    return {"summary": "Your yes is on these exact words. It goes out when you press Post, "
                       "or with its week's batch."}


def _kit(db, tenant_id, eid, data):
    from .idea_launch import load

    k = load(db, tenant_id, str(eid))
    if k is None:
        raise NonRetryableError("that launch plan no longer exists")
    req = [r for r in k["needs"] if r["required"]]
    ok = sum(r["status"] == "verified" for r in req)
    if k["status"] == "running":
        return {"summary": "Standing approval saved and the launch is running."}
    nxt = next((r["title"] for r in req if r["status"] != "verified"), None)
    return {"summary": f"Standing approval saved. Setup {ok} of {len(req)} done; next: "
                       f"{nxt}. Tap Run it on the board when the last one is green."}


def _week(db, tenant_id, eid, data):
    from .models import ContentItem

    n = len(db.scalars(select(ContentItem.id).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status == "scheduled")).all())
    return {"summary": f"Week approved: {data.get('scheduled', 0)} post(s) queued one a day "
                       f"({n} scheduled in all), {data.get('clips', 0)} waiting for a clip, "
                       f"{data.get('exceptions', 0)} need you one by one."}


APPLY = {"week": _week, "agent": _agent, "pivot": _pivot, "say": _say, "note": _noop_check,
         "preview": _preview, "kit": _kit}


KIND_WORDS = {"content_publish": "posts published", "content_generate": "draft batches written",
              "content_video": "clips made",
              "motion_video": "motion videos made", "offer_copy": "offers written",
              "venture_step": "launch steps",
              "approval_apply": "approvals carried out", "outreach_send": "outreach sends",
              "agent_eval": "agent tests", "idea_scan": "idea scans"}


def ran_lines(db, tenant_id, hours: int = 24) -> list[str]:
    """ADR-219: what ran on its own in the last day, from real task rows (no estimates)."""
    since = datetime.now(UTC) - timedelta(hours=hours)
    rows = db.execute(select(Task.kind, Task.status, Task.error).where(
        Task.tenant_id == tenant_id, Task.updated_at >= since,
        Task.status.in_(("succeeded", "failed")))).all()
    by: dict[str, list[int]] = {}
    errs: list[str] = []
    for kind, st, err in rows:
        d = by.setdefault(kind, [0, 0])
        d[0 if st == "succeeded" else 1] += 1
        if st == "failed" and err and len(errs) < 3:
            errs.append(f"{KIND_WORDS.get(kind, kind)}: {err[:140]}")
    lines = ["WHAT RAN (last 24 hours, real jobs)"]
    if not by:
        lines.append("Nothing ran in the last 24 hours.")
    for kind, (ok, bad) in sorted(by.items(), key=lambda kv: -sum(kv[1])):
        lines.append(f"- {KIND_WORDS.get(kind, kind)}: {ok} done"
                     + (f", {bad} failed" if bad else ""))
    lines += [f"  Failed: {e}" for e in errs]
    lines.append("")
    return lines

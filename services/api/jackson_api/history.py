"""Run history (ADR-143), the Hermes "session search" pattern: every piece of work Jackson
did is searchable, and each run carries a short summary of what happened.

Summaries are built from real rows only (the run, its tasks, their results and errors);
nothing is invented and no model is called, so searching costs nothing. A search matches
every word against the run's objective, its company, its tasks' titles, their results and
their errors.
"""

import re
import uuid

from sqlalchemy import Text, cast, or_, select

from .models import Business, Task, WorkflowRun

STATUS = {"queued": "waiting to start", "running": "working", "succeeded": "done",
          "failed": "failed", "canceled": "canceled",
          "waiting_approval": "waiting on your yes"}
MAX_WORDS = 6


def _esc(w: str) -> str:
    return w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _said(t: Task) -> str | None:
    """What a task reported (its own summary line), if any."""
    o = t.output if isinstance(t.output, dict) else {}
    s = o.get("summary")
    return str(s)[:300] if s else None


def summary(run: WorkflowRun, tasks: list[Task]) -> dict:
    """A short, plain-words account of one run, from its rows."""
    done = [t for t in tasks if t.status == "succeeded"]
    failed = [t for t in tasks if t.status == "failed"]
    waiting = [t for t in tasks if t.status == "waiting_approval"]
    said = [s for s in (_said(t) for t in sorted(done, key=lambda t: t.sequence)) if s]
    parts = [f"{STATUS.get(run.status, run.status).capitalize()}."]
    if tasks:
        parts.append(f"{len(done)} of {len(tasks)} step(s) done"
                     + (f", {len(failed)} failed" if failed else "")
                     + (f", {len(waiting)} waiting on your yes" if waiting else "") + ".")
    if said:
        parts.append("Result: " + said[-1].rstrip(".") + ".")
    if failed and failed[-1].error:
        parts.append("Problem: " + failed[-1].error[:200].rstrip(".") + ".")
    if waiting:
        parts.append(f"Needs your yes: {waiting[0].title}.")
    return {"text": " ".join(parts), "results": said[-3:],
            "steps": [{"title": t.title, "status": t.status, "said": _said(t),
                       "error": (t.error or "")[:200] or None}
                      for t in sorted(tasks, key=lambda t: t.sequence)]}


def words(q: str) -> list[str]:
    return [w for w in re.findall(r"[\w$'-]+", (q or "").lower()) if len(w) > 1][:MAX_WORDS]


def search(db, tenant_id, q: str = "", business_id: uuid.UUID | None = None,
           limit: int = 20) -> dict:
    stmt = select(WorkflowRun).where(WorkflowRun.tenant_id == tenant_id)
    if business_id is not None:
        stmt = stmt.where(WorkflowRun.business_id == business_id)
    for w in words(q):
        pat = f"%{_esc(w)}%"
        in_tasks = select(Task.run_id).where(
            Task.tenant_id == tenant_id,
            or_(Task.title.ilike(pat, escape="\\"),
                cast(Task.output, Text).ilike(pat, escape="\\"),
                Task.error.ilike(pat, escape="\\")))
        in_biz = select(Business.id).where(Business.tenant_id == tenant_id,
                                           Business.name.ilike(pat, escape="\\"))
        stmt = stmt.where(or_(WorkflowRun.objective.ilike(pat, escape="\\"),
                              WorkflowRun.id.in_(in_tasks),
                              WorkflowRun.business_id.in_(in_biz)))
    runs = list(db.scalars(stmt.order_by(WorkflowRun.created_at.desc())
                           .limit(max(1, min(limit, 50)))))
    tasks: dict = {}
    if runs:
        for t in db.scalars(select(Task).where(Task.tenant_id == tenant_id,
                                               Task.run_id.in_([r.id for r in runs]))):
            tasks.setdefault(t.run_id, []).append(t)
    names = {b.id: b.name for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id))} if runs else {}
    out = []
    for r in runs:
        s = summary(r, tasks.get(r.id, []))
        out.append({"id": str(r.id), "objective": r.objective, "status": r.status,
                    "status_words": STATUS.get(r.status, r.status),
                    "company": names.get(r.business_id), "type": r.command_type,
                    "parent_run_id": str(r.parent_run_id) if r.parent_run_id else None,
                    "at": r.created_at.isoformat() if r.created_at else None,
                    "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                    "summary": s["text"], "results": s["results"], "steps": s["steps"]})
    return {"q": q or "", "words": words(q), "runs": out, "count": len(out)}

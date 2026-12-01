"""The work timeline (ADR-093): what each agent actually did, from real rows.

One row per task, newest first, running work on top: the agent, the task, when it
started and finished, every tool call (model calls with model and LIVE/MOCK, gateway tools
with their outcome and time), what it cost, its last log lines, and the outcome (the
task's own summary, what it waits for, or the error). Nothing here is estimated.
"""

from datetime import UTC, datetime

from sqlalchemy import select

from .models import Agent, Event, Task

LIVE_STATES = ("running", "queued", "waiting_approval")


def _outcome(t: Task) -> str:
    o = t.output or {}
    if t.status == "waiting_approval":
        return "waiting for your yes"
    if t.status == "failed":
        return f"failed: {(t.error or '')[:200]}"
    if t.status in ("running", "queued"):
        return "running" if t.status == "running" else "queued"
    for k in ("summary", "reason", "skipped"):
        if o.get(k):
            return str(o[k])[:240]
    if o.get("created"):
        return f"{len(o['created'])} draft(s) written"
    return t.status


def timeline(db, tenant_id, limit: int = 30) -> dict:
    tasks = list(db.scalars(select(Task).where(Task.tenant_id == tenant_id)
                            .order_by(Task.updated_at.desc()).limit(limit)))
    ids = [t.id for t in tasks]
    ev: dict = {i: [] for i in ids}
    agents: dict = {}
    if ids:
        for e in db.scalars(select(Event).where(
                Event.tenant_id == tenant_id, Event.task_id.in_(ids),
                Event.type.in_(("tool.called", "cost.recorded", "agent.log", "task.started")))
                .order_by(Event.id)):
            ev[e.task_id].append(e)
            if e.agent_id and e.task_id not in agents:
                agents[e.task_id] = e.agent_id
    names = {a.id: (a.name, a.role) for a in db.scalars(select(Agent).where(
        Agent.id.in_(set(agents.values()))))} if agents else {}
    now = datetime.now(UTC)
    rows = []
    for t in tasks:
        tools, cost, logs = [], 0.0, []
        for e in ev[t.id]:
            p = e.payload or {}
            if e.type == "tool.called":
                if p.get("tool") == "model":
                    tools.append({"tool": "Claude" if "claude" in str(p.get("model")) else
                                  str(p.get("model") or "model"),
                                  "detail": f"{p.get('model')} · {str(p.get('mode')).upper()}"
                                            f" · {p.get('profile') or ''}".rstrip(" ·"),
                                  "ok": True, "at": e.ts.isoformat()})
                else:
                    tools.append({"tool": str(p.get("tool")),
                                  "detail": f"{p.get('mode') or ''} · {p.get('outcome') or ''}"
                                            f" · {p.get('duration_ms') or 0} ms".strip(" ·"),
                                  "ok": p.get("outcome") != "failed", "at": e.ts.isoformat()})
            elif e.type == "cost.recorded":
                cost += float(p.get("usd") or 0)
            elif e.type == "agent.log" and p.get("line"):
                logs.append(str(p["line"])[:300])
        name, role = names.get(agents.get(t.id), (None, None))
        end = t.finished_at
        start = t.started_at
        rows.append({
            "task_id": str(t.id), "run_id": str(t.run_id), "title": t.title, "kind": t.kind,
            "status": t.status, "agent": name or t.kind.replace("_", " "), "role": role,
            "started_at": start.isoformat() if start else None,
            "finished_at": end.isoformat() if end else None,
            "seconds": round(((end or now) - start).total_seconds()) if start else None,
            "tools": tools[-12:], "tool_calls": len(tools), "cost_usd": round(cost, 4),
            "logs": logs[-3:], "outcome": _outcome(t),
            "updated_at": t.updated_at.isoformat()})
    rows.sort(key=lambda r: (r["status"] not in LIVE_STATES, ""), reverse=False)
    running = sum(1 for r in rows if r["status"] == "running")
    return {"rows": rows, "running": running,
            "waiting": sum(1 for r in rows if r["status"] == "waiting_approval"),
            "cost_usd": round(sum(r["cost_usd"] for r in rows), 4)}

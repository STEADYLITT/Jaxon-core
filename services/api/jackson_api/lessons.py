"""ADR-242: Jackson writes his own lessons from what actually happened.

A lesson is one sentence of fact Jackson can recall the next time he plans: how a launch
ended (killed by a kill rule, budget used up, window over, stopped by Steady) with its real
numbers, and every idea Steady passed on, with his note when he gave one. Lessons come only
from audit events (real rows); nothing is guessed. Each event makes at most one lesson
(key lesson:auto:<event id>), so the sweep can run any number of times.

The sweep runs in the API process with the app role, like the kit sweep (the worker role
cannot write memories, ADR-019). It never changes a launch, an idea or a setting.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from .models import AuditEvent, Launch, MemoryRecord, Opportunity

log = logging.getLogger(__name__)

ENDED = {"launch.killed": "was stopped by a kill rule",
         "launch.completed": "used up its budget",
         "launch.expired": "reached the end of its time window",
         "launch.revoke": "was stopped by Steady"}
LOOKBACK_DAYS = 90
AGENT = "jackson.lessons"


def _key(ev: AuditEvent) -> str:
    return f"lesson:auto:{ev.id}"


def _usd(cents) -> str:
    return f"${(cents or 0) / 100:,.2f}"


def _launch_lesson(db, ev: AuditEvent) -> tuple[str, uuid.UUID | None] | None:
    from . import launches as L

    la = db.get(Launch, ev.entity_id) if ev.entity_id else None
    if la is None:
        return None
    m = L.metrics(db, la)
    reason = (ev.data or {}).get("reason") or la.status_reason or ""
    idea = ""
    if la.opportunity_id:
        o = db.get(Opportunity, la.opportunity_id)
        idea = f" (idea: {o.title[:120]})" if o else ""
    text = (f"Launch '{la.title[:120]}'{idea} {ENDED[ev.action]}"
            f"{': ' + reason if reason else ''}. After {m['days_running']} days it spent "
            f"{_usd(m['spend_cents'])}, made {m['sales']} sales and "
            f"{_usd(m['revenue_cents'])} in revenue.")
    if m["sales"] == 0:
        text += " No sales: change the offer, the audience or the channel before trying again."
    return text, la.business_id


def _pass_lesson(db, ev: AuditEvent) -> tuple[str, uuid.UUID | None] | None:
    data = ev.data or {}
    if data.get("new") != "rejected" or not ev.entity_id:
        return None
    o = db.get(Opportunity, ev.entity_id)
    if o is None:
        return None
    note = (data.get("note") or "").strip()
    text = (f"Steady passed on the idea '{o.title[:150]}'"
            f"{' (' + o.category + ')' if o.category else ''}"
            f"{': ' + note[:400] if note else ' and gave no reason'}. "
            f"Don't pitch it again unless something about it changes.")
    return text, o.business_id


def write_lessons(db, tenant_id: uuid.UUID, now: datetime | None = None) -> list[str]:
    """Turn new end-of-launch and passed-idea events into lessons. Returns the lesson texts
    written. The caller commits."""
    now = now or datetime.now(UTC)
    evs = db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id,
        AuditEvent.action.in_((*ENDED, "opportunity.status")),
        AuditEvent.created_at >= now - timedelta(days=LOOKBACK_DAYS))
        .order_by(AuditEvent.created_at)).all()
    if not evs:
        return []
    done = set(db.scalars(select(MemoryRecord.key).where(
        MemoryRecord.tenant_id == tenant_id,
        MemoryRecord.key.in_([_key(e) for e in evs]))))
    out = []
    for ev in evs:
        if _key(ev) in done:
            continue
        made = (_pass_lesson if ev.action == "opportunity.status" else _launch_lesson)(db, ev)
        if not made:
            continue
        text, biz = made
        owner = ev.action in ("opportunity.status", "launch.revoke")
        db.add(MemoryRecord(
            tenant_id=tenant_id, business_id=biz, kind="lesson", epistemic="fact",
            key=_key(ev), content=text, impact="low", confidence=1.0,
            source_type="owner" if owner else "run", source_ref=str(ev.id),
            source_detail={"audit_event": str(ev.id), "action": ev.action,
                           "entity_id": str(ev.entity_id) if ev.entity_id else None},
            access_scope="tenant", status="active", created_by_agent=AGENT,
            created_by_user=ev.actor_user_id if owner else None))
        out.append(text)
    return out


def sweep(maker, only: list | None = None) -> int:
    """Every tenant that isn't stopped, one transaction each. Returns lessons written."""
    from .db import bind_tenant
    from .models import Tenant

    with maker() as db:
        q = select(Tenant.id).where(Tenant.stopped_at.is_(None))
        if only is not None:
            q = q.where(Tenant.id.in_(only))
        tids = list(db.scalars(q))
    n = 0
    for tid in tids:
        with maker() as db:
            bind_tenant(db, tid)
            try:
                n += len(write_lessons(db, tid))
                db.commit()
            except Exception:  # noqa: BLE001 - one tenant never stops the others
                log.exception("lesson sweep failed for %s", tid)
                db.rollback()
    return n

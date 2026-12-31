"""ADR-264: starting and pausing an Instantly campaign Steady lined up.

- instantly_start: only with Steady's recorded okay for exactly this campaign (an
  outbound_campaign approval), and only if the campaign still reads the way it did when he
  okayed it. A changed one is refused, not sent.
- instantly_pause: always allowed (a stop never waits).
"""

import uuid

from .policy import Action, Category
from .worker_errors import NonRetryableError


def start_action(row_id, seen: str) -> Action:
    """The one action an okay covers. The fingerprint of the words is part of it."""
    return Action(Category.OUTBOUND_CAMPAIGN, f"start Instantly campaign {row_id} ({seen})",
                  channel="email")


def _row(ctx, db):
    from .models import JarvisEmail

    r = db.get(JarvisEmail, uuid.UUID(str((ctx.input or {})["jarvis_email_id"])))
    if r is None or r.tenant_id != ctx.tenant_id:
        raise NonRetryableError("email campaign not found")
    return r


def _mark(ctx, status: str) -> None:
    from sqlalchemy import func, update

    from .models import JarvisEmail

    with ctx.db_session() as db:
        db.execute(update(JarvisEmail).where(JarvisEmail.id == _row(ctx, db).id)
                   .values(status=status, updated_at=func.now()))
        db.commit()


def start_handler(ctx):
    from .connectors import instantly as I
    from .worker import TaskResult

    want = str((ctx.input or {})["seen"])
    with ctx.db_session() as db:
        r = _row(ctx, db)
        cid, name, rid = r.campaign_id, r.name, r.id
        if r.status == "removed":
            raise NonRetryableError("this campaign was taken off the launch line")
        db.rollback()
    ctx.authorize(start_action(rid, want))
    be = I.backend()
    now = be.look(cid)
    if now["seen"] != want:
        raise NonRetryableError("the campaign changed in Instantly after your okay, so it "
                                "wasn't started: line it up again and read it back")
    if now["status"] not in (1, 4):  # already running: a retry after a lost answer
        be.start(cid)
    _mark(ctx, "started")
    return TaskResult({"jarvis_email_id": str(rid), "status": "started",
                       "people": now["people"], "daily_limit": now["daily_limit"],
                       "summary": f"Instantly is sending '{name[:80]}'"})


def pause_handler(ctx):
    from .connectors import instantly as I
    from .worker import TaskResult

    with ctx.db_session() as db:
        r = _row(ctx, db)
        cid, name, rid = r.campaign_id, r.name, r.id
        db.rollback()
    I.backend().pause(cid)
    _mark(ctx, "paused")
    return TaskResult({"jarvis_email_id": str(rid), "status": "paused",
                       "summary": f"Paused '{name[:80]}' in Instantly"})

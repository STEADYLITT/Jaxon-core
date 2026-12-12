"""ADR-161: the Preview before posting page's API. Approve, Edit, Reject (and why), Make it
better. Nothing here posts, sends or pays; Post (routes_content.post_now) needs the yes
given here for the exact text."""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func

from . import preview as P
from .deps import DB, TenantMember, TenantWriter
from .governance import audit
from .models import ContentItem, MemoryRecord
from .routes_content import _item, _review

router = APIRouter()


@router.get("/tenants/{tenant_id}/app/preview")
def preview_page(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return P.page(db, tenant_id)


@router.get("/tenants/{tenant_id}/app/preview/export.md")
def preview_export(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> Response:
    day = datetime.now(UTC).date().isoformat()
    return Response(P.export_md(db, tenant_id), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             f'attachment; filename="draft-preview-{day}.md"'})


def _waiting(c: ContentItem) -> None:
    if c.status not in P.WAITING:
        raise HTTPException(409, {"code": f"already_{c.status}",
                                  "message": f"this draft is already {c.status}"})


class ApproveIn(BaseModel):
    hash: str = Field(min_length=8, max_length=64)  # the text Steady was shown
    variant: Literal["A", "B"] = "A"
    watched: bool = False


@router.post("/tenants/{tenant_id}/app/preview/{cid}/approve")
def approve(tenant_id: uuid.UUID, cid: uuid.UUID, body: ApproveIn, writer: TenantWriter,
            db: DB) -> dict:
    """Steady's yes to the exact words he saw. Version B is swapped in first if he picked
    it; a post with a clip needs `watched`."""
    c = _item(db, tenant_id, cid)
    _waiting(c)
    held = (c.review or {}).get("held")
    if held:
        raise HTTPException(409, {"code": "held", "message": f"this draft is {held}"})
    if body.variant == "B":  # "B" = the other version shown under it
        from .copywriting import swap

        try:
            new, ab = swap(c.ab or {}, c.body)
        except ValueError as e:
            raise HTTPException(409, {"code": "no_b", "message": str(e)}) from None
        if P.sha(new) != body.hash:
            raise HTTPException(409, {"code": "changed", "message": "version B changed since "
                                      "you looked: open Preview again"})
        c.body, c.ab = new, ab
    elif P.sha(c.body) != body.hash:
        raise HTTPException(409, {"code": "changed", "message": "the words changed since you "
                                  "looked: open Preview again"})
    if any((a or {}).get("kind") == "video" for a in c.assets or []) and not body.watched:
        raise HTTPException(409, {"code": "watch_first", "message": "watch the clip first, "
                                  "then approve"})
    rv = _review(db, c)
    if not rv["passed"]:
        c.review = {**(c.review or {}), **rv}
        db.commit()
        raise HTTPException(409, {"code": "review_failed", "message": "it fails the rules: "
                                  + "; ".join(rv["problems"])[:300]})
    c.review = {**(c.review or {}), **rv, "preview": {
        "hash": P.sha(c.body), "by": str(writer.user_id), "variant": body.variant,
        "watched": body.watched, "at": datetime.now(UTC).isoformat()}}
    c.status, c.approved_by, c.approved_at = "approved", writer.user_id, func.now()
    audit(db, tenant_id, writer.user_id, "content.preview_approved", "ContentItem", c.id,
          variant=body.variant, watched=body.watched, hash=P.sha(c.body))
    from .jobs import dispatch
    from .jobs import view as job_view

    run = dispatch(db, tenant_id, writer.user_id, "preview", c.id, f"Preview yes: {c.title}"
                   [:150], data={"hash": P.sha(c.body)}, business_id=c.business_id)
    job = job_view(db, tenant_id, run.id)  # ADR-217: the yes is checked by a worker job
    db.commit()
    return {"ok": True, "message": "Approved. It still won't go out until you press Post "
                                   "(or approve its week in one tap).",
            "item": P.item(c, {}), "job": job}


class EditIn(BaseModel):
    text: str = Field(min_length=1, max_length=60_000)


@router.post("/tenants/{tenant_id}/app/preview/{cid}/edit")
def edit(tenant_id: uuid.UUID, cid: uuid.UUID, body: EditIn, writer: TenantWriter,
         db: DB) -> dict:
    """Steady's own words. They are checked against the same rules; any yes is cleared."""
    c = _item(db, tenant_id, cid)
    _waiting(c)
    before = c.body
    c.body = body.text.strip()
    rv = _review(db, c)
    keep = {k: v for k, v in (c.review or {}).items() if k == "held"}  # a rewrite is used up
    c.review = {**rv, **keep, "edited_by_steady": True}
    c.approved_by, c.approved_at = None, None
    c.status = "in_review" if rv["passed"] else "draft"
    audit(db, tenant_id, writer.user_id, "content.preview_edited", "ContentItem", c.id,
          before=(before or "")[:2000])
    db.commit()
    return {"ok": True, "message": "Saved. Look at it once more and approve it."
            if rv["passed"] else "Saved, but it fails: " + "; ".join(rv["problems"])[:300],
            "item": P.item(c, {})}


class RejectIn(BaseModel):
    why: str = Field(default="", max_length=1000)


@router.post("/tenants/{tenant_id}/app/preview/{cid}/reject")
def reject(tenant_id: uuid.UUID, cid: uuid.UUID, body: RejectIn, writer: TenantWriter,
           db: DB) -> dict:
    """Rejected drafts never go out. The reason is kept and given to Jackson whenever he
    writes the next drafts."""
    c = _item(db, tenant_id, cid)
    _waiting(c)
    why = body.why.strip()
    c.status, c.approved_by, c.approved_at = "rejected", None, None
    c.review = {**(c.review or {}), "rejected_why": why or None}
    if why:
        db.add(MemoryRecord(tenant_id=tenant_id, business_id=c.business_id, kind="lesson",
                            epistemic="fact", key=P.REJECT_KEY,
                            content=f"{c.channel} draft '{c.title[:80]}': {why}",
                            impact="high", source_type="owner", source_ref=str(c.id),
                            source_detail={"content_id": str(c.id)},
                            created_by_user=writer.user_id))
    audit(db, tenant_id, writer.user_id, "content.preview_rejected", "ContentItem", c.id,
          why=why[:500])
    db.commit()
    return {"ok": True, "message": "Rejected." + (" Jackson will use your reason for the next "
                                                  "drafts." if why else "")}


class ImproveIn(BaseModel):
    instruction: str = Field(min_length=3, max_length=500)


@router.post("/tenants/{tenant_id}/app/preview/{cid}/improve", status_code=202)
def improve(tenant_id: uuid.UUID, cid: uuid.UUID, body: ImproveIn, writer: TenantWriter,
            db: DB) -> dict:
    """Make it better: Jackson rewrites this draft with Steady's instruction (a draft only;
    the yes is cleared and he looks again)."""
    from .runs import CommandError, create_run

    c = _item(db, tenant_id, cid)
    _waiting(c)
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "EXECUTE", "objective": f"Make it better: {c.title[:150]}",
            "idempotency_key": f"improve-{cid}-{P.sha(c.body)}-{P.sha(body.instruction)}",
            "business_id": c.business_id},
            first_task={"kind": "preview_improve", "title": "Rewrite a draft as Steady asked",
                        "tool_scope": [], "input": {"content_id": str(cid),
                                                    "instruction": body.instruction}})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    c.review = {**(c.review or {}), "improving": body.instruction}
    run_id = run.id
    db.commit()
    return {"ok": True, "run_id": str(run_id),
            "message": "Jackson is rewriting it. It shows here again in a minute for your look."}


# --- ADR-219: one tap approves the whole week ----------------------------------------------

PER_CHANNEL = 7   # a week is at most one post a day on each channel
SLOT_HOUR = 17    # UTC; each approved post gets its own day at this hour


def _week_rows(db, tenant_id) -> list[ContentItem]:
    from sqlalchemy import select

    rows = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status.in_(("draft", "in_review")))
        .order_by(ContentItem.created_at).limit(300)).all()
    seen: dict[str, int] = {}
    out = []
    for c in rows:
        if seen.get(c.channel, 0) < PER_CHANNEL:
            seen[c.channel] = seen.get(c.channel, 0) + 1
            out.append(c)
    return out


def _exception(db, c: ContentItem, watched: bool = True) -> str | None:
    """Why this draft can't ride in the weekly batch (it needs Steady by itself), or None.
    These are the standing-approval exceptions: email and DMs are his to send, held drafts,
    PLACEHOLDER links, a stop rule, a clip nobody watched, and anything that fails the rules
    (a new kind of claim, income or testimonial wording, a banned topic)."""
    from .preview import has_placeholder
    from .reality import PLACEHOLDER
    from .weekly_review import stopped_reason

    if c.channel == "email":
        return "email is yours to send from Instantly; Jackson never sends it"
    if c.kind in ("dm", "reply", "comment"):
        return "a reply or DM to a real person needs your own yes"
    held = (c.review or {}).get("held")
    if held:
        return f"held: {held}"
    why = stopped_reason(db, c.business_id)
    if why:
        return why
    if PLACEHOLDER in (c.body or "") or has_placeholder(c.body):
        return "a link is still a PLACEHOLDER: paste the real link first"
    if any((a or {}).get("kind") == "video" for a in c.assets or []) and not watched:
        return "watch its clip first, then it can ride with the week"
    rv = _review(db, c)
    if not rv["passed"]:
        return "fails the rules: " + "; ".join(rv["problems"])[:300]
    return None


def _needs_clip(c: ContentItem) -> bool:
    from .community_preview import COMMUNITY
    from .connectors import social

    return c.channel not in COMMUNITY and bool(social.missing_media(c.channel, c.assets or []))


@router.get("/tenants/{tenant_id}/app/week")
def week(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """This week's drafts in one list: the ones one tap approves, and the exceptions that
    still need Steady one by one (with the reason)."""
    ready, exceptions = [], []
    for c in _week_rows(db, tenant_id):
        it = P.item(c, {})
        why = _exception(db, c)
        clip = any((a or {}).get("kind") == "video" for a in c.assets or [])
        row = {"id": str(c.id), "hash": P.sha(c.body), "channel": c.channel, "title": c.title,
               "text": c.body, "has_clip": clip, "needs_clip": _needs_clip(c),
               "item": it}
        (exceptions if why else ready).append({**row, "why": why} if why else row)
    return {"ready": ready, "exceptions": exceptions, "slot_hour_utc": SLOT_HOUR,
            "message": (f"{len(ready)} post(s) ready: one tap approves them all and Jackson "
                        "posts one a day per channel." if ready else
                        "Nothing ready for this week's batch yet.")
            + (f" {len(exceptions)} need you one by one." if exceptions else "")}


class WeekItem(BaseModel):
    id: uuid.UUID
    hash: str = Field(min_length=8, max_length=64)
    watched: bool = False


class WeekIn(BaseModel):
    items: list[WeekItem] = Field(min_length=1, max_length=80)
    start: datetime | None = None  # the first posting day; default tomorrow


@router.post("/tenants/{tenant_id}/app/week/approve")
def approve_week(tenant_id: uuid.UUID, body: WeekIn, writer: TenantWriter, db: DB) -> dict:
    """ADR-219: one tap approves the week. Each draft is checked again against the exact
    words Steady saw (hash) and the rules; each passing one gets the same Preview yes as a
    single approve, and its publish job is queued at its own day. Drafts that need a clip
    get one made inside the Launch budget and wait for Steady to watch it. Anything else is
    an exception, returned with the reason and left untouched."""
    from datetime import timedelta

    from sqlalchemy import select

    from .db import bind_tenant
    from .jobs import dispatch
    from .jobs import view as job_view
    from .models import Tenant
    from .routes_content import ScheduleIn, schedule

    if db.scalar(select(Tenant.stopped_at).where(Tenant.id == tenant_id)) is not None:
        raise HTTPException(423, {"code": "tenant_stopped",
                                  "message": "global stop is on; resume before new work"})
    start = body.start or (datetime.now(UTC) + timedelta(days=1))
    start = (start if start.tzinfo else start.replace(tzinfo=UTC)).replace(
        hour=SLOT_HOUR, minute=0, second=0, microsecond=0)
    day: dict[str, int] = {}
    scheduled, clips, exceptions = [], [], []
    batch = uuid.uuid4().hex[:12]
    for w in body.items:
        bind_tenant(db, tenant_id)
        c = db.get(ContentItem, w.id)
        if c is None or c.tenant_id != tenant_id:
            exceptions.append({"id": str(w.id), "why": "that draft no longer exists"})
            continue
        if c.status not in ("draft", "in_review"):
            exceptions.append({"id": str(c.id), "why": f"already {c.status}"})
            continue
        if P.sha(c.body) != w.hash:
            exceptions.append({"id": str(c.id), "why": "the words changed since you looked: "
                                                       "open Preview again"})
            continue
        why = _exception(db, c, w.watched)
        if why:
            exceptions.append({"id": str(c.id), "title": c.title, "why": why})
            continue
        rv = _review(db, c)
        c.review = {**(c.review or {}), **rv, "preview": {
            "hash": P.sha(c.body), "by": str(writer.user_id), "variant": "A",
            "watched": w.watched, "batch": batch, "at": datetime.now(UTC).isoformat()}}
        c.status, c.approved_by, c.approved_at = "approved", writer.user_id, func.now()
        audit(db, tenant_id, writer.user_id, "content.preview_approved", "ContentItem", c.id,
              variant="A", watched=w.watched, hash=P.sha(c.body), batch=batch)
        if _needs_clip(c):
            from .routes_content import VideoIn, request_video

            db.flush()
            out = request_video(tenant_id, c.id, VideoIn(
                prompt=c.body[:4000], idempotency_key=f"week-{c.id}"), writer, db)
            clips.append({"id": str(c.id), "title": c.title, "run_id": out["run_id"],
                          "why": "a clip is being made inside the Launch budget; watch it in "
                                 "Preview and it posts with one tap"})
            continue
        n = day.get(c.channel, 0)
        day[c.channel] = n + 1
        when = start + timedelta(days=n)
        db.flush()
        out = schedule(tenant_id, c.id, ScheduleIn(scheduled_for=when,
                                                   idempotency_key=f"week-{c.id}"), writer, db)
        scheduled.append({"id": str(c.id), "title": c.title, "channel": c.channel,
                          "when": out["scheduled_for"], "run_id": out["run_id"]})
    bind_tenant(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "content.week_approved", "Tenant", tenant_id,
          batch=batch, scheduled=len(scheduled), clips=len(clips), exceptions=len(exceptions))
    run = dispatch(db, tenant_id, writer.user_id, "week", tenant_id,
                   f"This week's posts ({len(scheduled)} queued)",
                   data={"batch": batch, "scheduled": len(scheduled), "clips": len(clips),
                         "exceptions": len(exceptions)})
    job = job_view(db, tenant_id, run.id)
    db.commit()
    from .connectors import social

    msg = (f"Approved {len(scheduled)} post(s) for the week: Jackson posts them one a day "
           "per channel." if scheduled else "Nothing was queued.")
    if clips:
        msg += f" {len(clips)} need a clip first (being made)."
    if exceptions:
        msg += f" {len(exceptions)} need you one by one."
    return {"ok": bool(scheduled or clips), "message": msg, "batch": batch,
            "scheduled": scheduled, "clips": clips, "exceptions": exceptions, "job": job,
            "mock": not social.configured(),
            "note": None if social.configured() else
            "MOCK: Upload-Post isn't connected, so nothing really goes out"}

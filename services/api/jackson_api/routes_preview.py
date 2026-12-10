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
    return {"ok": True, "message": "Approved. It still won't go out until you press Post.",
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


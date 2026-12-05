"""ADR-164: the Steady Ventures founder-led pilot API. Leads, script, demo drafts and the
call tracker. Nothing here calls, texts, emails or charges anyone."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from . import pilot as P
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()


def _ready(db, tenant_id):
    if P.biz(db, tenant_id) is None:
        raise HTTPException(404, "no Steady Ventures business in this workspace")


@router.get("/tenants/{tenant_id}/app/pilot")
def overview(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return {**P.status(db, tenant_id), "leads": P.leads(db, tenant_id),
            "script": P.SCRIPT, "demo_checklist": P.DEMO_CHECKLIST}


class SetupIn(BaseModel):
    city: str | None = Field(default=None, max_length=120)
    niche: str | None = Field(default=None, min_length=3, max_length=120)


@router.post("/tenants/{tenant_id}/app/pilot/setup")
def setup(tenant_id: uuid.UUID, body: SetupIn, writer: TenantWriter, db: DB) -> dict:
    _ready(db, tenant_id)
    P.save(db, tenant_id, writer.user_id, city=(body.city or "").strip() or None,
           niche=(body.niche or "").strip() or None)
    out = P.status(db, tenant_id)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/app/pilot/start")
def start(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    _ready(db, tenant_id)
    out = P.start(db, tenant_id, writer.user_id)
    audit(db, tenant_id, writer.user_id, "pilot.started", "Tenant", tenant_id)
    db.commit()
    return out


class LogIn(BaseModel):
    field: Literal["calls", "answered", "interested", "booked", "demos", "closed"]
    n: Literal[1, -1] = 1


@router.post("/tenants/{tenant_id}/app/pilot/log")
def log(tenant_id: uuid.UUID, body: LogIn, writer: TenantWriter, db: DB) -> dict:
    _ready(db, tenant_id)
    P.log(db, tenant_id, writer.user_id, body.field, body.n)
    out = P.status(db, tenant_id)
    db.commit()
    return out


class FindIn(BaseModel):
    items: int = Field(default=150, ge=10, le=200)
    idempotency_key: str = Field(min_length=8, max_length=200)


@router.post("/tenants/{tenant_id}/app/pilot/leads/find", status_code=202)
def find(tenant_id: uuid.UUID, body: FindIn, writer: TenantWriter, db: DB) -> dict:
    """Public business listings for the niche and city (Google Maps via Apify). The run waits
    for Steady's yes on the cost cap before anything is paid for."""
    from .connectors import webresearch as R
    from .runs import CommandError, create_run

    _ready(db, tenant_id)
    s = P.settings(db, tenant_id)
    if not s["city"]:
        raise HTTPException(409, {"code": "city_first", "message": "pick the city first"})
    if not R.configured():
        raise HTTPException(409, {"code": "apify_missing", "message": "lead search isn't "
                                  "connected: APIFY_TOKEN is not set in Railway"})
    terms = P.NICHE["terms"] if s["niche"] == P.NICHE["name"] else [s["niche"]]
    cap = R.estimate_cents("places", body.items)
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "BUILD", "objective": f"Pilot leads: {', '.join(terms)} in {s['city']}"
                                          [:300],
            "idempotency_key": f"pilot-leads-{body.idempotency_key}",
            "business_id": P.biz(db, tenant_id).id},
            first_task={"kind": "web_research", "title": "Pilot leads (public listings)",
                        "tool_scope": [], "input": {"kind": "places", "terms": terms,
                                                    "location": s["city"], "country": "us",
                                                    "items": body.items}})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    db.commit()
    return {"run_id": str(run.id), "cap_usd": f"{cap / 100:.2f}",
            "message": f"Waiting for your yes on up to ${cap / 100:.2f} (Approvals). "
                       "Public listings only; nobody is contacted."}


class MarkIn(BaseModel):
    what: Literal["called", "answered", "interested", "booked", "demo_sent", "closed",
                  "not_now", "do_not_call"]


@router.post("/tenants/{tenant_id}/app/pilot/leads/{cid}/mark")
def mark(tenant_id: uuid.UUID, cid: uuid.UUID, body: MarkIn, writer: TenantWriter,
         db: DB) -> dict:
    try:
        out = P.mark(db, tenant_id, writer.user_id, cid, body.what)
    except LookupError:
        raise HTTPException(404, "lead not found") from None
    out["pilot"] = P.status(db, tenant_id)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/app/pilot/leads/{cid}/demo")
def demo(tenant_id: uuid.UUID, cid: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    try:
        item = P.demo(db, tenant_id, cid)
    except LookupError:
        raise HTTPException(404, "lead not found") from None
    out = {"content_id": str(item.id), "message": "Demo draft is in Preview. You send it "
           "yourself; Jackson never does."}
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/app/pilot/script.md")
def script(tenant_id: uuid.UUID, member: TenantMember) -> Response:
    return Response(P.script_md(), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="steady-ventures-call-script.md"'})

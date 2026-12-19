"""ADR-259: Jackson's org chart: CEO, leg managers, departments, workers with one job."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["org"])


class RunIn(BaseModel):
    offer_id: str = Field(min_length=1, max_length=20)
    use_model: bool = True


@router.get("/tenants/{tenant_id}/app/org")
def org_chart(tenant_id: uuid.UUID, member: TenantMember, db: DB,
              offer: str | None = None) -> dict:
    """Read only: the whole chart, each worker's job, approver, next hand-off and keys;
    with ?offer=<id>, each worker's latest draft for that offer."""
    from .org_work import view

    return view(db, tenant_id, (offer or "")[:20] or None)


def _owner(writer) -> None:
    if writer.role != "owner":
        raise HTTPException(403, "only Steady (the owner) runs agents")


@router.post("/tenants/{tenant_id}/app/org/workers/{key}/run")
def org_run_worker(tenant_id: uuid.UUID, key: str, body: RunIn, writer: TenantWriter,
                   db: DB) -> dict:
    """One worker does its one job for one offer, as a draft. Nothing goes out."""
    from . import org_work as ow

    _owner(writer)
    try:
        out = ow.run_worker(db, tenant_id, writer.user_id, ow.safe_key(key), body.offer_id,
                            body.use_model)
    except LookupError:
        raise HTTPException(404, "no such worker") from None
    except ow.Refused as e:
        raise HTTPException(409, {"code": "refused", "message": str(e)}) from None
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/app/org/depts/{key}/run")
def org_run_dept(tenant_id: uuid.UUID, key: str, body: RunIn, writer: TenantWriter,
                 db: DB) -> dict:
    """A department's workers in hand-off order for one offer. Drafts only."""
    from . import org_work as ow

    _owner(writer)
    try:
        out = ow.run_dept(db, tenant_id, writer.user_id, ow.safe_key(key), body.offer_id,
                          body.use_model)
    except LookupError:
        raise HTTPException(404, "no such department") from None
    audit(db, tenant_id, writer.user_id, "org.dept_ran", "org", None, dept=key,
          offer=body.offer_id, ran=len(out["ran"]))
    db.commit()
    return out

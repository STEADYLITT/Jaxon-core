"""ADR-252: the Retention team (the Retention leg) board, its switches and "Run once now"."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["retention"])


@router.get("/tenants/{tenant_id}/app/retention/leg")
def leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Retention team board: each agent, its switch, its keys (set or missing, never
    the values), drafts waiting, who was handed to Sales and (when on) the churn list."""
    from .retention_team import board

    return board(db, tenant_id)


class SwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/retention/leg/switch/{agent}")
def leg_switch(tenant_id: uuid.UUID, agent: str, body: SwitchIn, writer: TenantWriter,
               db: DB) -> dict:
    """Only the owner turns an agent on or off. A switch decides what runs by itself each
    day; it never sends, posts or charges."""
    from .mode import refuse_parked

    refuse_parked("retention", body.on)  # ADR-258: marketing-only
    from . import retention_team as rt

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Retention team agents")
    try:
        on = rt.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except rt.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "retention_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent, "on": on, "board": rt.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


@router.post("/tenants/{tenant_id}/app/retention/leg/run-once")
def leg_run_once(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Every Retention piece once, on Steady's press (whatever the switches say): drafts
    into Preview and upsell picks onto Sales' CRM list. Nothing is sent or posted."""
    from . import retention_team as rt

    if writer.role != "owner":
        raise HTTPException(403, "only the owner runs the Retention team")
    out = rt.run_once(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "retention_team.ran", "Tenant", tenant_id,
          drafted=out["drafted"], handed=out["handed"])
    db.flush()
    msg = (rt.summary(out) + ". Emails are drafts you send yourself; Discord drafts are "
           "held; Sales decides what to do with the picks.")
    res = {**out, "message": msg, "board": rt.board(db, tenant_id)}  # before commit
    db.commit()
    return res

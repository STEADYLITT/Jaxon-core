"""ADR-251: the Delivery team (the Delivery leg) API. The board, the owner's switches and
"Run once now". Nothing here sends email, grants access, opens a ticket or charges anyone:
every output is a draft in Preview or a read-only report."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["delivery"])


@router.get("/tenants/{tenant_id}/app/delivery/leg")
def leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Delivery team board: each agent, its switch, its keys (set or missing, never the
    values), paid orders with their welcome and access state, flags and drafts waiting.
    Buyer names only for the owner."""
    from .delivery_team import board

    return board(db, tenant_id, owner=member.role == "owner")


class SwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/delivery/leg/switch/{agent}")
def leg_switch(tenant_id: uuid.UUID, agent: str, body: SwitchIn, writer: TenantWriter,
               db: DB) -> dict:
    """Only the owner turns an agent on or off. A switch decides what runs by itself; it
    never sends, grants or charges."""
    from .mode import refuse_parked

    refuse_parked("delivery", body.on)  # ADR-258: marketing-only
    from . import delivery_team as dt

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Delivery team agents")
    try:
        on = dt.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except dt.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "delivery_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent, "on": on, "board": dt.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


@router.post("/tenants/{tenant_id}/app/delivery/leg/run")
def leg_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Every Delivery agent once, on Steady's press (whatever the switches say): welcome
    drafts, access plans, build briefs, support answers and site updates into Preview.
    Nothing is sent, granted or charged."""
    from .delivery_team import run_once

    out = run_once(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "delivery_team.run", "Tenant", tenant_id,
          drafted=out["drafted"], orders=out["orders"], flagged=out["flagged"])
    db.commit()
    msg = (f"{out['drafted']} new drafts wait in Preview (emails are yours to send; access "
           "plans and build briefs are held)." if out["drafted"] else
           "Nothing new to draft.")
    msg += f" {out['orders']} paid orders in the last 30 days, {out['flagged']} flagged."
    if out["for_you"]:
        msg += f" {len(out['for_you'])} tickets need you."
    return {**out, "message": msg}

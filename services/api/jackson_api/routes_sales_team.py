"""ADR-248: the Sales team (the Sales leg) board, its switches and "Run once now"."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["sales-team"])


@router.get("/tenants/{tenant_id}/app/sales/leg")
def leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Sales team board: each agent, its switch, its keys (set or missing, never the
    values), drafts waiting and the pipeline from the CRM."""
    from .sales_team import board

    return board(db, tenant_id)


class SwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/sales/leg/switch/{agent}")
def leg_switch(tenant_id: uuid.UUID, agent: str, body: SwitchIn, writer: TenantWriter,
               db: DB) -> dict:
    """Only the owner turns an agent on or off. A switch decides what runs by itself each
    weekday; it never emails, calls, texts or charges anyone."""
    from .mode import refuse_parked

    refuse_parked("sales", body.on)  # ADR-258: marketing-only
    from . import sales_team as st

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Sales team agents")
    try:
        on = st.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except st.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "sales_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent[:40], "on": on, "board": st.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


class RunIn(BaseModel):
    industry: str | None = Field(default=None, max_length=100)
    region: str | None = Field(default=None, max_length=16)
    cap: int = Field(default=30, ge=1, le=500)


@router.post("/tenants/{tenant_id}/app/sales/leg/run")
def leg_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB,
            body: RunIn | None = None) -> dict:
    """Every Sales team piece once, on Steady's press (whatever the switches say): the
    sequence drafts, a lead list, booking follow-ups, call briefs and payment-link emails,
    all drafts in Preview. Nothing is emailed, called, texted or charged."""
    from . import sales_team as st

    body = body or RunIn()
    out = st.run_once(db, tenant_id, None, body.industry, body.region, body.cap)
    line = st.summary(out)
    audit(db, tenant_id, writer.user_id, "sales_team.run", "Tenant", tenant_id,
          drafted=out["drafted"], recorded=line)
    db.flush()
    res = {**{k: v for k, v in out.items() if k != "report"}, "recorded": line,
           "board": st.board(db, tenant_id),
           "message": (f"{out['drafted']} Sales team draft(s) wait in Preview. Email drafts "
                       "are yours to send from Instantly; lead lists and call briefs are "
                       "held (never sent)." if out["drafted"] else
                       "Nothing new to draft today.") + f" {line}."}
    db.commit()
    return res

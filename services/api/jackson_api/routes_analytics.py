"""Follower analytics (ADR-058): take today's real follower counts now (after that the
worker reads them once a day), and read the growth."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .deps import DB, TenantMember, TenantWriter

router = APIRouter(tags=["analytics"])


class SnapIn(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=200)


@router.post("/tenants/{tenant_id}/analytics/followers/snapshot", status_code=202)
def snapshot(tenant_id: uuid.UUID, body: SnapIn, writer: TenantWriter, db: DB) -> dict:
    from .connectors import analytics as A
    from .runs import CommandError, create_run

    if not A.enabled():
        raise HTTPException(409, "set PLATFORM_ANALYTICS (e.g. youtube,instagram,tiktok) and "
                                 "each platform's variables in Railway")
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "REPORT", "objective": "Read follower counts",
            "idempotency_key": f"followers-{body.idempotency_key}"},
            first_task={"kind": "follower_snapshot", "title": "Read follower counts",
                        "tool_scope": [], "input": {}})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    db.commit()
    return {"run_id": str(run.id)}


@router.get("/tenants/{tenant_id}/analytics/followers")
def followers(tenant_id: uuid.UUID, member: TenantMember, db: DB, days: int = 30) -> dict:
    from .followers import growth

    g = growth(db, tenant_id, max(1, min(days, 365)))
    return {**g, "first_day": g["first_day"].isoformat() if g["first_day"] else None,
            "accounts": [{**a, "first_on": a["first_on"].isoformat(),
                          "latest_on": a["latest_on"].isoformat()} for a in g["accounts"]]}


# --- ADR-253: the Data team (the Data leg) -------------------------------------------------

@router.get("/tenants/{tenant_id}/app/data/leg")
def data_leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Data team board: each agent, its switch, its keys (set or missing, never the
    values), the money from real rows, the funnel, today's alarms and the last report."""
    from .data_team import board

    return board(db, tenant_id)


class DataSwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/data/leg/switch/{agent}")
def data_leg_switch(tenant_id: uuid.UUID, agent: str, body: DataSwitchIn, writer: TenantWriter,
                    db: DB) -> dict:
    """Only the owner turns an agent on or off. A switch decides what runs by itself each
    morning; Data only reads rows, raises alerts in Jackson and saves its report."""
    from .mode import refuse_parked

    refuse_parked("data", body.on)  # ADR-258: marketing-only
    from . import data_team as dt
    from .governance import audit

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Data team agents")
    try:
        on = dt.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except dt.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "data_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent, "on": on, "board": dt.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


@router.post("/tenants/{tenant_id}/app/data/leg/run")
def data_leg_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Every Data piece once, on Steady's press, whatever the switches say: count the money
    and the funnel, check the alarms (an alert in Jackson, never a text or email), save the
    morning report. Reads rows only; nothing is posted, sent or spent."""
    from . import data_team as dt
    from .governance import audit

    out = dt.run(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "data_team.run", "Tenant", tenant_id,
          day=out["day"], alarms=out["alarms_recorded"])
    db.flush()
    msg = (f"Report for {out['day']} saved. "
           + (f"{out['alarms_recorded']} new alarm(s) in Jackson's alerts."
              if out["alarms_recorded"] else "No new alarm."))
    res = {**out, "message": msg, "board": dt.board(db, tenant_id)}  # before commit
    db.commit()
    return res

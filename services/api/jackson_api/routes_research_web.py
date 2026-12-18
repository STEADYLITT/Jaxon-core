"""Web research API (ADR-043): ask for Google search, Trends or Maps places research via
Apify. Shows the cost cap now; the run waits for approval (or a Launch's budget).

ADR-249 adds the Research team board (the Research leg) at the end of this file."""

import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .connectors import webresearch as R
from .deps import DB, TenantMember, TenantWriter

router = APIRouter(tags=["research"])


class WebIn(BaseModel):
    kind: Literal["search", "trends", "places"]
    terms: list[str] = Field(min_length=1, max_length=10)
    location: str = Field(default="", max_length=200)
    country: str = Field(default="us", pattern=r"^[A-Za-z]{2}$")
    items: int = Field(default=20, ge=1, le=R.MAX_ITEMS)
    business_id: uuid.UUID | None = None
    idempotency_key: str = Field(min_length=8, max_length=200)


@router.post("/tenants/{tenant_id}/research/web", status_code=202)
def web_research(tenant_id: uuid.UUID, body: WebIn, writer: TenantWriter, db: DB) -> dict:
    from .runs import CommandError, create_run

    if not R.configured():
        raise HTTPException(409, "web research isn't connected: set APIFY_TOKEN in Railway")
    try:
        R.build_input(body.kind, body.terms, body.location, body.items, body.country)
    except Exception as e:  # noqa: BLE001 - plain validation message
        raise HTTPException(422, str(e)) from None
    cap = R.estimate_cents(body.kind, body.items)
    inp = body.model_dump(exclude={"idempotency_key", "business_id"})
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "BUILD", "objective": f"Web research ({body.kind}): "
                                          f"{', '.join(body.terms)}"[:300],
            "idempotency_key": f"web-{body.idempotency_key}", "business_id": body.business_id},
            first_task={"kind": "web_research", "title": f"Web research ({body.kind})",
                        "tool_scope": [], "input": inp})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    db.commit()
    return {"run_id": str(run.id), "cap_cents": cap, "cap_usd": f"{cap / 100:.2f}",
            "actor": R.ACTORS[body.kind][0],
            "how": "Nothing runs or is paid for until you approve this cap (or an active "
                   "Launch approval covers it). Apify can never charge more than the cap."}


# --- ADR-249: the Research team (the Research leg) ------------------------------------------

@router.get("/tenants/{tenant_id}/app/research/leg")
def research_leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Research team board: each agent, its switch, its keys (set or missing, never the
    values), the weekly trend pull's switch and the latest top-three report."""
    from .research_team import board

    return board(db, tenant_id)


class SwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/research/leg/switch/{agent}")
def research_leg_switch(tenant_id: uuid.UUID, agent: str, body: SwitchIn,
                        writer: TenantWriter, db: DB) -> dict:
    """Only the owner turns an agent (or the weekly trend pull) on or off. A switch decides
    what runs by itself each week; it never launches, posts, sends or spends."""
    from .mode import refuse_parked

    refuse_parked("research", body.on)  # ADR-258: marketing-only
    from . import research_team as rt
    from .governance import audit

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Research team agents")
    try:
        on = rt.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except rt.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "research_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent[:40], "on": on, "board": rt.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


@router.post("/tenants/{tenant_id}/app/research/leg/run")
def research_leg_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """The Research Lead, once, on Steady's press: scores the open ideas and writes the
    top-three report from what's already saved (whatever the switches say). It never
    scrapes, files a pull, launches, posts, sends or spends."""
    from .governance import audit
    from .research_team import run_once

    out = run_once(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "research_team.report", "Tenant", tenant_id,
          week=out["week"], ideas=out["ideas"], top=len(out["top"]))
    db.flush()
    msg = (f"Top {len(out['top'])} of {out['ideas']} ideas saved for Jackson ({out['week']}). "
           "Nothing was launched or scraped." if out["top"] else
           "No open ideas in the last month yet: the report says so. Nothing was scraped.")
    res = {**out, "message": msg}
    db.commit()
    return res

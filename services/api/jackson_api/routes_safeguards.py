"""ADR-243: Steady's Safeguards, the decision log, the AI routing table, and the history
import (dry run first). Changing Safeguards and importing are owner-only."""

import uuid
import zipfile
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import history_import, safeguards
from .deps import DB, TenantMember
from .governance import audit
from .models_ai import jobs
from .runs import CommandError
from .security import IMPORT_MAX_BYTES

router = APIRouter()


def _owner(member) -> None:
    if member.role != "owner":
        raise HTTPException(403, "only the owner can change Jackson's safeguards or memory")


class SafeguardsIn(BaseModel):
    blocked: list[str] | None = None
    always_ask: list[str] | None = None
    max_single_spend_cents: int | None = Field(default=None, ge=0)
    daily_spend_cap_cents: int | None = Field(default=None, ge=0)
    ai_monthly_cap_cents: int | None = Field(default=None, ge=0)


@router.get("/tenants/{tenant_id}/safeguards")
def get_safeguards(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    out = safeguards.as_dict(safeguards.load(db, tenant_id))
    out["spent_today_cents"] = safeguards.spent_today_cents(db, tenant_id)
    out["always_needs_your_yes"] = sorted(safeguards.label(c) for c in (
        "public_post", "outbound_campaign", "payment", "account_creation",
        "production_change", "sensitive_data"))
    out["never"] = [safeguards.label("live_trade")]
    return out


@router.put("/tenants/{tenant_id}/safeguards")
def put_safeguards(tenant_id: uuid.UUID, body: SafeguardsIn, member: TenantMember,
                   db: DB) -> dict:
    _owner(member)
    data = body.model_dump(exclude_unset=True)
    try:
        row, before = safeguards.save(db, tenant_id, member.user_id, data)
    except CommandError as e:
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    after = safeguards.as_dict(row)
    audit(db, tenant_id, member.user_id, "safeguards.changed", "Tenant", tenant_id,
          before={k: before[k] for k in data}, after={k: after[k] for k in data})
    db.commit()
    return after


@router.get("/tenants/{tenant_id}/safeguards/log")
def decision_log(tenant_id: uuid.UUID, member: TenantMember, db: DB,
                 limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict:
    return {"decisions": safeguards.decision_log(db, tenant_id, limit)}


@router.get("/tenants/{tenant_id}/ai/routes")
def ai_routes(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    from .models import ModelUsage

    month = db.execute(
        select(ModelUsage.model, func.count(),
               func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0))
        .where(ModelUsage.tenant_id == tenant_id,
               ModelUsage.created_at >= func.date_trunc("month", func.now()))
        .group_by(ModelUsage.model)).all()
    return {
        "router_on": jobs.enabled(),
        "how_to_turn_on": "Set OPENROUTER_API_KEY and JACKSON_MODEL_ROUTER=1 in Railway "
                          "(Jackson OS > Jaxon-core > Variables)",
        "jobs": jobs.table(),
        "this_month": [{"model": m, "calls": int(n), "usd": int(c) / 1e6} for m, n, c in month],
    }


@router.post("/tenants/{tenant_id}/memory/import")
async def import_history(tenant_id: uuid.UUID, request: Request, member: TenantMember, db: DB,
                         dry_run: bool = True,
                         name: Annotated[str, Query(max_length=200)] = "upload.zip") -> dict:
    """Body: the export file itself (a .zip, or conversations.json). Dry run by default:
    nothing is written until the same file is sent again with dry_run=false."""
    _owner(member)
    blob = await request.body()
    if not blob:
        raise HTTPException(422, "send the export file as the request body")
    if len(blob) > IMPORT_MAX_BYTES:
        raise HTTPException(413, "file too big for one upload; split it or use the CLI")
    try:
        plan = history_import.plan({name: blob})
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        raise HTTPException(422, f"couldn't read that file: {e}") from None
    out = plan.summary()
    if dry_run:
        out["dry_run"] = True
        out["next"] = "send the same file with dry_run=false to store it"
        return out
    import_id = f"imp-{datetime.now(UTC):%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    res = history_import.apply(db, tenant_id, plan, user_id=member.user_id,
                               import_id=import_id)
    audit(db, tenant_id, member.user_id, "memory.imported", "Tenant", tenant_id,
          import_id=import_id, **res, sources=plan.sources)
    db.commit()
    out.update(res, dry_run=False, import_id=import_id)
    return out

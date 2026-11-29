"""Offer push (ADR-080): Steady names limited-time Whop codes; Jackson drafts the plan and
the messages from real Whop rows and queues them in Approvals. Nothing is sent."""

import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import offer_push as O
from .deps import DB, TenantMember, TenantWriter

router = APIRouter(tags=["offers"])


class PushIn(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=5)
    ends_at: datetime
    business_id: uuid.UUID | None = None

    @field_validator("codes")
    @classmethod
    def _codes(cls, v):
        out = [c.strip().upper() for c in v if c.strip()]
        if not out or any(not re.fullmatch(r"[A-Z0-9_-]{2,40}", c) for c in out):
            raise ValueError("codes are letters, digits, - or _")
        return out


@router.get("/tenants/{tenant_id}/offers/facts")
def offer_facts(tenant_id: uuid.UUID, m: TenantMember, db: DB,
                business_id: uuid.UUID | None = None) -> dict:
    return O.facts(db, tenant_id, business_id)


@router.post("/tenants/{tenant_id}/offers/push", status_code=202)
def push(tenant_id: uuid.UUID, body: PushIn, w: TenantWriter, db: DB) -> dict:
    if w.role != "owner":
        raise HTTPException(403, "only the owner starts an offer push")
    ends = body.ends_at if body.ends_at.tzinfo else body.ends_at.replace(tzinfo=UTC)
    if ends <= datetime.now(UTC):
        raise HTTPException(409, "those codes have already ended")
    f = O.facts(db, tenant_id, body.business_id)
    ids = O.start(db, tenant_id, w.user_id, body.codes, ends, body.business_id)
    db.commit()
    return {"runs": [str(i) for i in ids], "facts": f, "drafts": list(O.DRAFTS),
            "sent": False}

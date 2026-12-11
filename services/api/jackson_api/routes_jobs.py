"""ADR-217: an approval's job, in plain words (Queued, Running, Done, Failed + reason)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from . import jobs
from .deps import DB, TenantMember

router = APIRouter(prefix="/tenants/{tenant_id}/jobs", tags=["jobs"])


@router.get("")
def recent_jobs(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return {"jobs": jobs.recent(db, tenant_id)}


@router.get("/{run_id}")
def job(tenant_id: uuid.UUID, run_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    v = jobs.view(db, tenant_id, run_id)
    if v is None:
        raise HTTPException(404, "job not found")
    return v

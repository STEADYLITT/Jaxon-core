"""Jackson's CEO board (ADR-240). Members read; nothing here changes anything."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from . import ceo_board
from .deps import DB, TenantMember

router = APIRouter(prefix="/tenants/{tenant_id}/app/ceo", tags=["ceo-board"])


@router.get("")
def get_board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return ceo_board.board(db, tenant_id)

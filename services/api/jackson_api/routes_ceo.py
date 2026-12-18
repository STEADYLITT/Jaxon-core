"""Jackson's CEO board (ADR-240). Members read it. The one write is Steady's Run it tap,
which starts a launch he already approved with caps once its setup is green."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from . import ceo_board
from . import idea_launch as K
from .deps import DB, TenantMember, TenantWriter
from .flip import Refused

router = APIRouter(prefix="/tenants/{tenant_id}/app/ceo", tags=["ceo-board"])


@router.get("")
def get_board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return ceo_board.board(db, tenant_id)


@router.post("/kits/{kid}/run")
def run_kit(tenant_id: uuid.UUID, kid: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Run it: nothing on the board starts by itself (Dec 16); this tap is the start."""
    if writer.role != "owner":
        raise HTTPException(403, "only Steady (the owner) can run a launch")
    from .mode import MESSAGE, marketing_only

    if marketing_only():  # ADR-258: venture runs are parked
        raise HTTPException(409, {"code": "parked", "message": MESSAGE})
    try:
        out = K.run_now(db, tenant_id, writer, str(kid))
    except Refused as e:
        raise HTTPException(409, {"code": "not_ready", "message": str(e)}) from None
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    db.commit()
    return out

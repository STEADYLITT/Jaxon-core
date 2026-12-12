"""ADR-223: the simple Home's API. One read, one button, one switch."""

import uuid

from fastapi import APIRouter, HTTPException

from . import re_finder, simple
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()
P = "/tenants/{tenant_id}/app/simple"


@router.get(P)
def board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return simple.board(db, tenant_id)


@router.post(P + "/find")
def find(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """The Find deals button: read the sheriff sale lists now and score every lead."""
    try:
        rec = simple.find_now(db, tenant_id, writer.user_id)
    except re_finder.Stopped as e:
        raise HTTPException(409, {"code": "tenant_stopped", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.finder_run", "Tenant", tenant_id,
          added=rec["added"], merged=rec["merged"], trigger="simple_home")
    out = simple.board(db, tenant_id)
    out["found"] = {"line": rec["line"], "added": rec["added"], "merged": rec["merged"]}
    db.commit()
    return out


@router.put(P + "/auto")
def auto(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Turn the daily deal finding on or off."""
    on = body.get("on")
    if not isinstance(on, bool):
        raise HTTPException(422, {"code": "bad_input", "message": "on: true or false"})
    re_finder.save_settings(db, tenant_id, writer.user_id, {"auto": on})
    audit(db, tenant_id, writer.user_id, "re.finder_settings", "Tenant", tenant_id, auto=on,
          where="simple_home")
    out = simple.board(db, tenant_id)
    db.commit()
    return out

"""ADR-223: the simple Home's API. One read, one button, one switch."""

import uuid

from fastapi import APIRouter, HTTPException

from . import flip, re_finder, simple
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


@router.get(P + "/deals/{key}/preview")
def deal_preview(tenant_id: uuid.UUID, key: str, member: TenantMember, db: DB) -> dict:
    """ADR-228: what the investor would see. Saves and sends nothing."""
    try:
        return simple.preview(db, tenant_id, key)
    except KeyError:
        raise HTTPException(404, {"code": "not_found", "message": "no such deal"}) from None


@router.post(P + "/deals/{key}/send")
def deal_send(tenant_id: uuid.UUID, key: str, writer: TenantWriter, db: DB) -> dict:
    """ADR-228: Approve and send, pressed by Steady on the preview."""
    try:
        out = simple.send(db, tenant_id, writer.user_id, key)
    except KeyError:
        raise HTTPException(404, {"code": "not_found", "message": "no such deal"}) from None
    except flip.Refused as e:
        db.commit()  # the deal may be on the Deal Desk now; it was not sent
        raise HTTPException(422, {"code": "not_sent", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.investor_send", "Tenant", tenant_id,
          key=key, deal=out["deal_id"])
    db.commit()
    return {**out, "board": simple.board(db, tenant_id)}

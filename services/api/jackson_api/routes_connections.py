"""Connections panel API (ADR-038). Owner/admin only. Key values never leave the server."""

import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from . import connections as C
from .deps import DB, TenantMember, TenantWriter
from .governance import audit
from .models import AuditEvent, User

router = APIRouter()


def _admin(m) -> None:
    if m.role not in ("owner", "admin"):
        raise HTTPException(403, "only the owner or an admin can see and test connections")


def _entity(cid: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"jackson-connector:{cid}")


def _last_tests(db, tenant_id) -> dict:
    out: dict = {}
    for e in db.scalars(select(AuditEvent).where(
            AuditEvent.tenant_id == tenant_id, AuditEvent.action == "connector.tested")
            .order_by(AuditEvent.created_at.desc()).limit(200)):
        cid = (e.data or {}).get("connector")
        if cid and cid not in out:
            # masked on the way out too: older test results may hold a leaked key
            out[cid] = {**C.mask_all({k: v for k, v in (e.data or {}).items()
                                      if k != "connector"}),
                        "at": e.created_at.isoformat()}
    return out


@router.get("/tenants/{tenant_id}/tiles")
def live_tiles(tenant_id: uuid.UUID, m: TenantMember, db: DB, refresh: bool = False) -> dict:
    """ADR-092: live tiles: real reads from every LIVE connector, with last-updated times."""
    from .live_tiles import TILE_TTL, tiles

    return {"tiles": tiles(db, tenant_id, refresh=refresh), "ttl_seconds": TILE_TTL}


@router.get("/tenants/{tenant_id}/readiness")
def readiness(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    """ADR-084: what unblocks each Launch step and connection (names only, never values)."""
    from . import readiness as R

    conns = R.connectors(_last_tests(db, tenant_id))
    stps = R.steps(db, tenant_id)
    return {"summary": R.summary(conns, stps), "steps": stps, "connectors": conns}


@router.get("/tenants/{tenant_id}/admin/connectors")
def list_connectors(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> list[dict]:
    """LIVE / MOCK / ERROR per outside service, which variable names are missing, and the
    last test. Never returns a key's value."""
    _admin(writer)
    last = _last_tests(db, tenant_id)
    from .setup_guides import guide

    return [{**C.status(c, last.get(c.id)), "webhook": C.webhook(c.id, tenant_id),
             "setup": guide(c.id)}  # ADR-151: the guided setup card while keys are missing
            for c in C.CONNECTORS]


@router.get("/tenants/{tenant_id}/admin/settings")
def list_settings(tenant_id: uuid.UUID, writer: TenantWriter) -> list[dict]:
    """ADR-135: the core settings by NAME, whether each is set, and what breaks without it.
    Never a value."""
    _admin(writer)
    return C.core_settings()


@router.post("/tenants/{tenant_id}/admin/connectors/{cid}/test")
def test_connector(tenant_id: uuid.UUID, cid: str, writer: TenantWriter, db: DB) -> dict:
    """One real, harmless call to the service (see connections.py). Audited."""
    _admin(writer)
    c = C.BY_ID.get(cid)
    if c is None:
        raise HTTPException(404, "unknown connector")
    email = db.scalar(select(User.email).where(User.id == writer.user_id))
    res = C.run_test(c, {"owner_email": email, "tenant_id": tenant_id})
    audit(db, tenant_id, writer.user_id, "connector.tested", "Connector", _entity(cid),
          connector=cid, ok=res["ok"], ms=res.get("ms"),
          summary=res.get("result") if res["ok"] else None, error=res.get("error"))
    db.flush()
    out = {**res, "status": C.status(c, _last_tests(db, tenant_id).get(cid))}
    db.commit()  # after reading: the tenant scope ends with the transaction
    return out

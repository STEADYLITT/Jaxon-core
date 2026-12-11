"""ADR-209: the investor portal API (public, token-auth) and Steady's console side of it.
Nothing is sent from here: the portal pulls, and her reports wait for Steady."""

import uuid

from fastapi import APIRouter, HTTPException, Request

from . import flip, portal, portal_push
from .db import bind_tenant
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()
V1 = "/portal/v1"
P = "/tenants/{tenant_id}/app/flip"


def _gate(request: Request, db) -> uuid.UUID:
    if not portal.configured() or portal.tenant() is None:
        raise HTTPException(503, {"code": "not_connected", "mode": "MOCK",
                                  "message": portal.MOCK})
    if not portal.token_ok(request.headers.get("authorization")):
        raise HTTPException(401, "bad token")
    t = portal.tenant()
    bind_tenant(db, t)
    return t


def _do(fn):
    try:
        return fn()
    except KeyError:
        raise HTTPException(404, "no such shared deal") from None
    except flip.Refused as e:
        raise HTTPException(409, {"code": "refused", "message": str(e)}) from None


@router.get(V1 + "/deals", include_in_schema=False)
def p_deals(request: Request, db: DB) -> dict:
    t = _gate(request, db)
    return portal.deals(db, t)


@router.get(V1 + "/deals/{deal_id}", include_in_schema=False)
def p_deal(deal_id: str, request: Request, db: DB) -> dict:
    t = _gate(request, db)
    return _do(lambda: portal.deal(db, t, deal_id))


@router.post(V1 + "/deals/{deal_id}/decision", include_in_schema=False)
def p_decide(deal_id: str, body: dict, request: Request, db: DB) -> dict:
    t = _gate(request, db)
    out = _do(lambda: portal.decide(db, t, deal_id, body))
    audit(db, t, None, "portal.decision", "Tenant", t, deal=deal_id,
          decision=out["your_answer"])
    db.commit()
    return out


@router.post(V1 + "/deals/{deal_id}/money-landed", status_code=201, include_in_schema=False)
def p_landed(deal_id: str, body: dict, request: Request, db: DB) -> dict:
    t = _gate(request, db)
    out = _do(lambda: portal.report_landed(db, t, deal_id, body))
    audit(db, t, None, "portal.money_landed_reported", "Tenant", t, deal=deal_id,
          amount=out["amount"])
    db.commit()
    return out


@router.post(V1 + "/deals/{deal_id}/capital-calls/{call_id}", include_in_schema=False)
def p_call(deal_id: str, call_id: str, body: dict, request: Request, db: DB) -> dict:
    """ADR-213: her approve/decline on a request for additional funds."""
    t = _gate(request, db)
    out = _do(lambda: portal.decide_call(db, t, deal_id, call_id, body))
    audit(db, t, None, "portal.capital_call_decision", "Tenant", t, deal=deal_id,
          call=call_id, decision=body.get("decision"))
    db.commit()
    return out


# --- Steady's side, in the console ---

@router.get(P + "/portal")
def c_status(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return portal.status(db, tenant_id)


@router.put(P + "/deals/{deal_id}/portal")
def c_share(tenant_id: uuid.UUID, deal_id: str, body: dict, writer: TenantWriter,
            db: DB) -> dict:
    try:
        portal.share(db, tenant_id, writer.user_id, deal_id, body.get("share") is True)
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "portal.share", "Tenant", tenant_id, deal=deal_id,
          share=body.get("share") is True)
    out = portal.status(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/deals/{deal_id}/landed/{landed_id}")
def c_confirm(tenant_id: uuid.UUID, deal_id: str, landed_id: str, body: dict,
              writer: TenantWriter, db: DB) -> dict:
    ok = body.get("received")
    if ok not in (True, False):
        raise HTTPException(422, {"code": "bad_input",
                                  "message": "received: true (it's in the bank) or false"})
    try:
        portal.confirm_landed(db, tenant_id, writer.user_id, deal_id, landed_id, ok)
    except KeyError:
        raise HTTPException(404, "no such report") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "portal.money_landed_checked", "Tenant", tenant_id,
          deal=deal_id, received=ok)
    out = portal.status(db, tenant_id)
    db.commit()
    return out


# --- ADR-222: push to the Base44 portal and read its seller leads (Steady presses) ---

def _push(fn):
    try:
        return fn()
    except portal_push.Stopped as e:
        raise HTTPException(423, {"code": "stopped", "message": str(e)}) from None
    except flip.Refused as e:
        raise HTTPException(409, {"code": "refused", "message": str(e)}) from None


@router.get(P + "/portal/push")
def c_push_status(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return portal_push.status(db, tenant_id)


@router.put(P + "/portal/push")
def c_push_settings(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        portal_push.save_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "portal.push_settings", "Tenant", tenant_id)
    db.commit()
    bind_tenant(db, tenant_id)
    return portal_push.status(db, tenant_id)


@router.post(P + "/portal/push/sync")
def c_push_sync(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    out = _push(lambda: portal_push.sync(db, tenant_id, writer.user_id))
    audit(db, tenant_id, writer.user_id, "portal.push_sync", "Tenant", tenant_id,
          sent=len(out["sent"]), ok=sum(1 for r in out["sent"] if r["ok"]))
    db.commit()
    return out


@router.post(P + "/portal/push/leads")
def c_push_leads(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    out = _push(lambda: portal_push.pull_leads(db, tenant_id, writer.user_id))
    audit(db, tenant_id, writer.user_id, "portal.seller_leads_read", "Tenant", tenant_id,
          read=out["read"])
    db.commit()
    return out

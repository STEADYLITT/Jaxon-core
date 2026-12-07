"""ADR-186: the Flip Deal Desk API. Research and drafts only: nothing here makes an offer,
sends, calls, buys or charges. Every number is the user's own estimate."""

import uuid

from fastapi import APIRouter, HTTPException

from . import flip
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()
P = "/tenants/{tenant_id}/app/flip"


def _refused(e: flip.Refused):
    return HTTPException(422, {"code": "bad_input", "message": str(e)})


@router.get(P + "/deals")
def deals(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return {"deals": flip.deals(db, tenant_id), "stages": [
        {"key": k, "label": flip.STAGE_WORDS[k]} for k in flip.STAGES],
        "inputs_are": flip.ESTIMATE, "pa_note": flip.PA_NOTE,
        "note": "Numbers are your own estimates. Jackson never invents comps, ARVs or prices."}


@router.post(P + "/analyze")
def analyze(tenant_id: uuid.UUID, body: dict, member: TenantMember) -> dict:
    """Run the numbers without saving (try a different offer price)."""
    try:
        return flip.analyze(flip.clean(body))
    except flip.Refused as e:
        raise _refused(e) from None


@router.post(P + "/deals", status_code=201)
def create(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = flip.save(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.deal_saved", "Tenant", tenant_id,
          deal=out["id"])
    db.commit()
    return out


@router.get(P + "/deals/{deal_id}")
def one(tenant_id: uuid.UUID, deal_id: str, member: TenantMember, db: DB) -> dict:
    try:
        return flip.get(db, tenant_id, deal_id)
    except KeyError:
        raise HTTPException(404, "no such deal") from None


@router.put(P + "/deals/{deal_id}")
def edit(tenant_id: uuid.UUID, deal_id: str, body: dict, writer: TenantWriter,
         db: DB) -> dict:
    try:
        out = flip.update(db, tenant_id, writer.user_id, deal_id, body)
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.deal_updated", "Tenant", tenant_id,
          deal=deal_id)
    db.commit()
    return out


@router.delete(P + "/deals/{deal_id}")
def delete(tenant_id: uuid.UUID, deal_id: str, writer: TenantWriter, db: DB) -> dict:
    try:
        flip.remove(db, tenant_id, deal_id)
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    audit(db, tenant_id, writer.user_id, "flip.deal_removed", "Tenant", tenant_id,
          deal=deal_id)
    db.commit()
    return {"removed": deal_id}


@router.post(P + "/research")
def research(tenant_id: uuid.UUID, body: dict, member: TenantMember) -> dict:
    """ADR-190: address first. Proposes ARV from sold comps it actually found in free public
    records (with links), a rehab range by scope and a timeline, all labelled ESTIMATE and
    editable. Saves nothing and calls no paid service."""
    from . import flip_research
    try:
        return flip_research.research(body)
    except flip.Refused as e:
        raise _refused(e) from None

"""ADR-192: the Real Estate Lead Source Hub API. Research only: nothing is scraped,
looked up about a person, called, mailed, bid or bought."""

import uuid

from fastapi import APIRouter, HTTPException

from . import flip, re_guides, re_hub
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()
P = "/tenants/{tenant_id}/app/re"


@router.get(P + "/hub")
def hub(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_hub.hub(db, tenant_id)


@router.get(P + "/guides")
def guides(tenant_id: uuid.UUID, member: TenantMember) -> dict:
    return re_guides.guides()


@router.post(P + "/hub/import")
def import_list(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Paste or upload any list. Rows merge by address; each runs through the analyzer."""
    text = str(body.get("text") or "")
    if len(text) > 2_000_000:
        raise HTTPException(413, "at most 2 MB of text per import")
    county = body.get("county") or None
    try:
        out = re_hub.import_rows(db, tenant_id, writer.user_id, text,
                                 str(body.get("list_type") or ""), county)
    except KeyError:
        raise HTTPException(422, {"code": "bad_input", "message": "list_type: pick one of "
                                  "the list types"}) from None
    audit(db, tenant_id, writer.user_id, "re.list_imported", "Tenant", tenant_id,
          list_type=body.get("list_type"), added=out["added"], merged=out["merged"])
    out["hub"] = re_hub.hub(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/hub/research")
def research(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Public sold comps for up to 25 Philadelphia leads without an ARV (ADR-190)."""
    limit = max(1, min(int(body.get("limit") or 20), 25))
    out = re_hub.research(db, tenant_id, writer.user_id, limit)
    audit(db, tenant_id, writer.user_id, "re.leads_researched", "Tenant", tenant_id, **out)
    out["hub"] = re_hub.hub(db, tenant_id)
    db.commit()
    return out


@router.put(P + "/hub/leads/{lead_id}")
def edit(tenant_id: uuid.UUID, lead_id: str, body: dict, writer: TenantWriter,
         db: DB) -> dict:
    try:
        re_hub.update(db, tenant_id, writer.user_id, lead_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    out = re_hub.hub(db, tenant_id)
    db.commit()
    return out

"""ADR-192: the Real Estate Lead Source Hub API. Research only: nothing is scraped,
looked up about a person, called, mailed, bid or bought."""

import uuid

from fastapi import APIRouter, HTTPException

from . import flip, re_brief, re_guides, re_hub, re_outreach, re_pipeline, re_skip, re_wholesale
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


# --- ADR-193: skip trace, manual first; paid providers stay MOCK without Steady's yes ---

@router.get(P + "/skip")
def skip_board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_skip.board(db, tenant_id)


@router.post(P + "/skip/queue")
def skip_queue(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_skip.queue(db, tenant_id, writer.user_id, str(body.get("lead_id") or ""))
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    if out["queued"]:
        audit(db, tenant_id, writer.user_id, "re.trace_queued", "Tenant", tenant_id,
              lead_id=body.get("lead_id"))
    out["board"] = re_skip.board(db, tenant_id)
    db.commit()
    return out


@router.put(P + "/skip/{lead_id}")
def skip_edit(tenant_id: uuid.UUID, lead_id: str, body: dict, writer: TenantWriter,
              db: DB) -> dict:
    try:
        re_skip.update(db, tenant_id, writer.user_id, lead_id, body)
    except KeyError:
        raise HTTPException(404, "not on the trace queue") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    out = re_skip.board(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/skip/{lead_id}/provider/{key}")
def skip_provider(tenant_id: uuid.UUID, lead_id: str, key: str, writer: TenantWriter,
                  db: DB) -> dict:
    """Ask a provider. BatchData is MOCK without a key and never runs from here: a paid
    lookup goes through Approvals (ADR-046) with the cost shown first."""
    try:
        return re_skip.run_provider(db, tenant_id, lead_id, key)
    except KeyError:
        raise HTTPException(404, "no such provider or lead") from None


# --- ADR-194: seller outreach drafts; Jackson never calls, texts, mails or posts ---

@router.get(P + "/outreach")
def outreach_templates(tenant_id: uuid.UUID, member: TenantMember) -> dict:
    return re_outreach.templates()


@router.post(P + "/outreach/draft")
def outreach_draft(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """One letter, text or call script for a hub lead, into Preview. DNC and consent from
    the trace record decide whether a text or call draft can be made for a person."""
    try:
        out = re_outreach.draft(db, tenant_id, str(body.get("lead_id") or ""),
                                str(body.get("channel") or ""),
                                body.get("contact_id") or None)
    except KeyError:
        raise HTTPException(404, "no such lead or contact") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    if out["added"]:
        audit(db, tenant_id, writer.user_id, "re.outreach_drafted", "Tenant", tenant_id,
              lead_id=body.get("lead_id"), channel=body.get("channel"))
    db.commit()
    return out


# --- ADR-195: wholesale side; Act 52 license gate; packets are drafts, never sent ---

def _bad(e: flip.Refused) -> HTTPException:
    return HTTPException(422, {"code": "bad_input", "message": str(e)})


@router.get(P + "/wholesale")
def wholesale(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_wholesale.overview(db, tenant_id)


@router.put(P + "/wholesale/license")
def wholesale_license(tenant_id: uuid.UUID, body: dict, writer: TenantWriter,
                      db: DB) -> dict:
    try:
        re_wholesale.set_license(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _bad(e) from None
    audit(db, tenant_id, writer.user_id, "re.license_recorded", "Tenant", tenant_id,
          licensed=bool(body.get("licensed")))
    out = re_wholesale.overview(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/wholesale/buyers")
def wholesale_buyer(tenant_id: uuid.UUID, body: dict, writer: TenantWriter,
                    db: DB) -> dict:
    try:
        re_wholesale.save_buyer(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _bad(e) from None
    out = re_wholesale.overview(db, tenant_id)
    db.commit()
    return out


@router.delete(P + "/wholesale/buyers/{buyer_id}")
def wholesale_drop(tenant_id: uuid.UUID, buyer_id: str, writer: TenantWriter,
                   db: DB) -> dict:
    try:
        re_wholesale.drop_buyer(db, tenant_id, buyer_id)
    except KeyError:
        raise HTTPException(404, "no such buyer") from None
    out = re_wholesale.overview(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/wholesale/calc")
def wholesale_calc(tenant_id: uuid.UUID, body: dict, member: TenantMember) -> dict:
    try:
        return re_wholesale.calc(body)
    except flip.Refused as e:
        raise _bad(e) from None


@router.post(P + "/wholesale/deal/{lead_id}")
def wholesale_deal(tenant_id: uuid.UUID, lead_id: str, body: dict, member: TenantMember,
                   db: DB) -> dict:
    """Fee math, buyer matches and the packet for a hub lead."""
    try:
        return re_wholesale.deal_view(db, tenant_id, lead_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise _bad(e) from None


@router.post(P + "/wholesale/deal/{lead_id}/packet")
def wholesale_packet(tenant_id: uuid.UUID, lead_id: str, body: dict, writer: TenantWriter,
                     db: DB) -> dict:
    """The deal packet into Preview. INTERNAL ONLY without a recorded licensee."""
    try:
        view = re_wholesale.deal_view(db, tenant_id, lead_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise _bad(e) from None
    out = re_wholesale.packet_to_preview(db, tenant_id, view)
    if out["added"]:
        audit(db, tenant_id, writer.user_id, "re.packet_drafted", "Tenant", tenant_id,
              lead_id=lead_id)
    db.commit()
    return {**out, "packet": view["packet"]}


# --- ADR-196: the Real Estate morning brief on Home ---

@router.get(P + "/brief")
def brief(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_brief.brief(db, tenant_id)


# --- ADR-197: the daily pipeline run and stage board; free steps only ---

@router.get(P + "/pipeline")
def pipeline(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_pipeline.board(db, tenant_id)


@router.post(P + "/pipeline/run")
def pipeline_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB,
                 body: dict | None = None) -> dict:
    """Run now. With {"auto": true} (Home opening), only once a day and only with leads."""
    auto = bool((body or {}).get("auto"))
    if auto:
        b = re_pipeline.board(db, tenant_id)
        if b["ran_today"] or not b["leads"]:
            return b
    try:
        rec = re_pipeline.run(db, tenant_id, writer.user_id,
                              trigger="daily" if auto else "button")
    except re_pipeline.Stopped as e:
        raise HTTPException(409, {"code": "tenant_stopped", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.pipeline_run", "Tenant", tenant_id,
          counts=rec["counts"])
    out = re_pipeline.board(db, tenant_id)
    out["run"] = rec
    db.commit()
    return out


@router.post(P + "/pipeline/outcome", status_code=201)
def pipeline_outcome(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        ev = re_pipeline.log_outcome(db, tenant_id, writer.user_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.outcome_logged", "Tenant", tenant_id,
          lead_id=ev["lead_id"], kind=ev["kind"], channel=ev["channel"])
    out = re_pipeline.board(db, tenant_id)
    out["logged"] = ev
    db.commit()
    return out

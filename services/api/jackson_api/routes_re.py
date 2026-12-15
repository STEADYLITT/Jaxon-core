"""ADR-192: the Real Estate Lead Source Hub API. Research only: the one automatic read is
the sheriff's public sale list (ADR-221); nothing is looked up about a person, called,
mailed, bid or bought."""

import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse, Response

from . import (
    flip,
    mls_feed,
    re_agents,
    re_brief,
    re_calls,
    re_data,
    re_diligence,
    re_dispo,
    re_email,
    re_finder,
    re_funnel,
    re_gate,
    re_guard,
    re_guides,
    re_hub,
    re_intake,
    re_mail,
    re_market,
    re_outcomes,
    re_outreach,
    re_pipeline,
    re_skip,
    re_wholesale,
    reapi_feed,
)
from .db import bind_tenant
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()
P = "/tenants/{tenant_id}/app/re"


def _fresh(db, tenant_id) -> None:
    """ADR-198: apply finished paid-data results (the worker only adds rows)."""
    if re_data.apply_inbox(db, tenant_id):
        db.commit()
        bind_tenant(db, tenant_id)  # the tenant scope ends with the transaction


@router.get(P + "/hub")
def hub(tenant_id: uuid.UUID, member: TenantMember, db: DB, sort: str = "score") -> dict:
    _fresh(db, tenant_id)
    return re_hub.hub(db, tenant_id, sort=sort)


# --- ADR-214: target counties, the county source checklist, neighborhood medians ---

@router.get(P + "/market")
def market(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_market.settings(db, tenant_id)


@router.put(P + "/market")
def market_save(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_market.save_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.market_saved", "Tenant", tenant_id,
          counties=out["counties"], zips=sorted(out["zip_medians"]))
    db.commit()
    return out


@router.get(P + "/market/sources")
def market_sources(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_market.checklist(db, tenant_id)


@router.post(P + "/market/sources/{county}/{source}")
def market_confirm(tenant_id: uuid.UUID, county: str, source: str, body: dict,
                   writer: TenantWriter, db: DB) -> dict:
    """Steady opened the link and it's the right page (or it isn't any more)."""
    ok = body.get("ok") is True
    try:
        out = re_market.confirm_source(db, tenant_id, writer.user_id, county, source, ok)
    except KeyError:
        raise HTTPException(404, "no such county source") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.source_confirmed" if ok else
          "re.source_unconfirmed", "Tenant", tenant_id, county=county, source=source)
    db.commit()
    return out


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


# --- ADR-221: the Deal Finder reads the sheriff's public sale list into the Lead Hub ---

@router.get(P + "/finder")
def finder(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_finder.board(db, tenant_id)


@router.put(P + "/finder")
def finder_save(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        re_finder.save_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.finder_settings", "Tenant", tenant_id,
          auto=body.get("auto"))
    out = re_finder.board(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/finder/run")
def finder_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Read the target counties' sheriff sale lists now."""
    try:
        rec = re_finder.run(db, tenant_id, writer.user_id)
    except re_finder.Stopped as e:
        raise HTTPException(409, {"code": "tenant_stopped", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.finder_run", "Tenant", tenant_id,
          added=rec["added"], merged=rec["merged"])
    out = re_finder.board(db, tenant_id)
    out["run"] = rec
    db.commit()
    return out


@router.post(P + "/hub/leads/{lead_id}/record", status_code=201)
def lead_to_record(tenant_id: uuid.UUID, lead_id: str, writer: TenantWriter,
                   db: DB) -> dict:
    """ADR-221: work a lead: open its property record (comps, ARV, rehab), the step before
    the Deal Desk and the investor portal."""
    try:
        rec = re_hub.to_record(db, tenant_id, writer.user_id, lead_id)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.lead_to_record", "Tenant", tenant_id,
          lead=lead_id, prop=rec["id"])
    db.commit()
    return rec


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
    _fresh(db, tenant_id)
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
    _fresh(db, tenant_id)
    return re_brief.brief(db, tenant_id)


# --- ADR-197: the daily pipeline run and stage board; free steps only ---

@router.get(P + "/pipeline")
def pipeline(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    return re_pipeline.board(db, tenant_id)


@router.post(P + "/pipeline/run")
def pipeline_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB,
                 body: dict | None = None) -> dict:
    """Run now. With {"auto": true} (Home opening), only once a day and only with leads."""
    auto = bool((body or {}).get("auto"))
    if auto:
        b = re_pipeline.board(db, tenant_id)
        if b["ran_today"] or not (b["leads"] or re_finder.settings(db, tenant_id)["auto"]):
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


# --- ADR-198: paid property data and skip trace (BatchData), inside Steady's caps ---

@router.get(P + "/data")
def data_status(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    return re_data.status(db, tenant_id)


@router.put(P + "/data/cap")
def data_cap(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """The budget cap is the owner's own yes: an admin can't set or raise it."""
    if writer.role != "owner":
        raise HTTPException(403, "only the owner sets the paid-data cap")
    try:
        cap = re_data.set_cap(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.data_cap_set", "Tenant", tenant_id,
          per_run_cents=(cap or {}).get("per_run_cents", 0),
          daily_cents=(cap or {}).get("daily_cents", 0))
    out = re_data.status(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/data/run", status_code=202)
def data_run(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_data.start(db, tenant_id, writer, str(body.get("kind") or ""),
                            list(body.get("lead_ids") or []))
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise HTTPException(409, {"code": "not_allowed", "message": str(e)}) from None
    except Exception as e:  # noqa: BLE001 - a bad address, said plainly
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()
    return out



# --- ADR-199: the compliance gate every outbound passes ---

@router.get(P + "/gate")
def gate(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_gate.overview(db, tenant_id)


@router.put(P + "/gate/settings")
def gate_settings(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """The owner's own attestations (A2P registered, wholesaling, lawyer on AI calls)."""
    if writer.role != "owner":
        raise HTTPException(403, "only the owner records these")
    try:
        st = re_gate.set_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.gate_settings", "Tenant", tenant_id,
          a2p_registered=st["a2p_registered"], wholesaling=st["wholesaling"],
          ai_voice_lawyer_ok=st["ai_voice_lawyer_ok"])
    out = re_gate.overview(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/gate/check")
def gate_check(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_gate.check(db, tenant_id, writer.user_id, str(body.get("lead_id") or ""),
                            str(body.get("contact_id") or ""), str(body.get("channel") or ""),
                            body.get("body"), body.get("subject"))
    except KeyError:
        raise HTTPException(404, "no such lead or contact") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()
    return out


@router.post(P + "/gate/opt-out")
def gate_opt_out(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_gate.opt_out(db, tenant_id, writer.user_id, str(body.get("lead_id") or ""),
                              str(body.get("contact_id") or ""), str(body.get("text") or ""),
                              str(body.get("how") or "said so"))
    except KeyError:
        raise HTTPException(404, "no such lead or contact") from None
    db.commit()
    return out


# --- ADR-200: seller email through Resend, one approval per campaign, a daily cap ---

@router.get(P + "/email")
def email_status(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    return re_email.overview(db, tenant_id)


@router.post(P + "/email/campaign")
def email_campaign(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Prepare every message for Preview. Nothing is sent until the campaign's approve."""
    try:
        out = re_email.build(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    except Exception as e:  # noqa: BLE001 - e.g. the unsubscribe secret is missing
        db.rollback()
        raise HTTPException(409, {"code": "not_ready", "message": str(e)}) from None
    k = out.pop("campaign_row")
    if k is None:
        db.commit()
        return {**out, "campaign": None, "why": "no traced owner with an email passed the gate"}
    from .routes_crm import _start

    run = _start(db, tenant_id, writer.user_id, k, "outreach_prepare", "Prepare seller emails",
                 f"re-email-prep-{k.id}", f"Prepare seller emails: {k.name}")
    audit(db, tenant_id, writer.user_id, "re.email_prepared", "OutreachCampaign", k.id,
          owners=len(k.audience["re"]), left_out=len(out["left_out"]))
    body_out = {**out, "campaign": re_email.campaign(db, k), "run_id": str(run.id)}
    db.commit()
    return body_out


@router.post(P + "/email/reply", status_code=201)
def email_reply(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_email.log_reply(db, tenant_id, writer.user_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead or contact") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()
    return out


# --- ADR-206: address + upload intake, the property record, manual deal entry ---

def _bad(e: Exception) -> HTTPException:
    return HTTPException(422, {"code": "bad_input", "message": str(e)})


@router.get(P + "/intake")
def intake_board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_intake.board(db, tenant_id)


@router.post(P + "/intake", status_code=201)
def intake_add(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """One address or a list (one per line). Free public sources only; nothing is bought."""
    try:
        out = re_intake.intake(db, tenant_id, writer.user_id, body)
    except (flip.Refused, KeyError) as e:
        raise _bad(e) from None
    audit(db, tenant_id, writer.user_id, "re.intake", "Tenant", tenant_id,
          properties=[p["id"] for p in out])
    db.commit()
    return {"properties": out}


@router.post(P + "/intake/manual", status_code=201)
def intake_manual(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """A deal Steady found without Jackson (source manual): same analysis, same Deal Desk."""
    try:
        out = re_intake.manual(db, tenant_id, writer.user_id, body)
    except (flip.Refused, KeyError) as e:
        raise _bad(e) from None
    g = re_intake.gate_of(out["deal"]) if out["deal"] else {}
    audit(db, tenant_id, writer.user_id, "re.manual_deal", "Tenant", tenant_id,
          property=out["property"]["id"], deal=(out["deal"] or {}).get("id"), **g)
    db.commit()
    return {**out, "gate": g.get("gate")}


@router.post(P + "/intake/sellers", status_code=201)
def intake_seller(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        s = re_intake.save_seller(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _bad(e) from None
    db.commit()
    return s


@router.get(P + "/intake/{prop_id}")
def intake_view(tenant_id: uuid.UUID, prop_id: str, member: TenantMember, db: DB) -> dict:
    try:
        return re_intake.view(db, tenant_id, prop_id)
    except KeyError:
        raise HTTPException(404, "no such property") from None


@router.put(P + "/intake/{prop_id}")
def intake_edit(tenant_id: uuid.UUID, prop_id: str, body: dict, writer: TenantWriter,
                db: DB) -> dict:
    try:
        out = re_intake.update(db, tenant_id, writer.user_id, prop_id, body)
    except KeyError:
        raise HTTPException(404, "no such property or seller") from None
    except flip.Refused as e:
        raise _bad(e) from None
    db.commit()
    return out


@router.post(P + "/intake/{prop_id}/files", status_code=201)
def intake_upload(tenant_id: uuid.UUID, prop_id: str, body: dict, writer: TenantWriter,
                  db: DB) -> dict:
    """{name, media_type, data (base64), note}. Photos, PDFs or text, 10 MB each."""
    try:
        f = re_intake.add_file(db, tenant_id, writer.user_id, prop_id, body)
    except KeyError:
        raise HTTPException(404, "no such property") from None
    except flip.Refused as e:
        raise _bad(e) from None
    audit(db, tenant_id, writer.user_id, "re.file_added", "Tenant", tenant_id,
          property=prop_id, kind=f["kind"], size=f["size"])
    db.commit()
    return f


@router.get(P + "/intake/{prop_id}/files/{file_id}")
def intake_file(tenant_id: uuid.UUID, prop_id: str, file_id: str, member: TenantMember,
                db: DB) -> Response:
    try:
        f = re_intake.get_file(db, tenant_id, prop_id, file_id)
    except KeyError:
        raise HTTPException(404, "no such file") from None
    return Response(f.data, media_type=f.media_type, headers={
        "Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff",
        "Content-Disposition": ("inline" if f.kind == "photo" else "attachment")
        + f'; filename="{f.name.replace(chr(34), "")}"'})


@router.delete(P + "/intake/{prop_id}/files/{file_id}")
def intake_file_remove(tenant_id: uuid.UUID, prop_id: str, file_id: str,
                       writer: TenantWriter, db: DB) -> dict:
    try:
        re_intake.remove_file(db, tenant_id, prop_id, file_id)
    except KeyError:
        raise HTTPException(404, "no such file") from None
    db.commit()
    return {"removed": file_id}


@router.post(P + "/intake/{prop_id}/scope", status_code=202)
def intake_scope(tenant_id: uuid.UUID, prop_id: str, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_intake.request_scope(db, tenant_id, writer, prop_id)
    except KeyError:
        raise HTTPException(404, "no such property") from None
    except flip.Refused as e:
        raise HTTPException(409, {"code": "refused", "message": str(e)}) from None
    db.commit()
    return out


@router.get(P + "/intake/{prop_id}/report.md")
def intake_report(tenant_id: uuid.UUID, prop_id: str, member: TenantMember,
                  db: DB) -> PlainTextResponse:
    try:
        v = re_intake.view(db, tenant_id, prop_id)
    except KeyError:
        raise HTTPException(404, "no such property") from None
    return PlainTextResponse(re_intake.report_md(v), media_type="text/markdown")


@router.post(P + "/intake/{prop_id}/deal")
def intake_deal(tenant_id: uuid.UUID, prop_id: str, writer: TenantWriter, db: DB,
                body: dict | None = None) -> dict:
    """Send the record's numbers to the Flip Deal Desk, where the investor memo lives."""
    try:
        deal = re_intake.to_deal(db, tenant_id, writer.user_id, prop_id, body or {})
    except KeyError:
        raise HTTPException(404, "no such property") from None
    except flip.Refused as e:
        raise _bad(e) from None
    g = re_intake.gate_of(deal)
    audit(db, tenant_id, writer.user_id, "re.intake_to_deal", "Tenant", tenant_id,
          property=prop_id, deal=deal["id"], **g)
    out = {"deal": deal, "property": re_intake.view(db, tenant_id, prop_id),
           "gate": g.get("gate")}
    db.commit()
    return out


# --- ADR-201: the call sheet; texts and AI-voice calls (Twilio) each with a yes ---

@router.get(P + "/calls")
def calls(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    return re_calls.overview(db, tenant_id)


@router.put(P + "/calls/settings")
def calls_settings(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """The kill switch and per-day caps for texts and AI calls are the owner's own."""
    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches texts and AI calls on or off")
    try:
        st = re_calls.set_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.dial_settings", "Tenant", tenant_id, **st)
    out = re_calls.overview(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/calls/log", status_code=201)
def calls_log(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        e = re_calls.log_call(db, tenant_id, writer.user_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead or contact") from None
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()
    return e


@router.post(P + "/calls/send", status_code=202)
def calls_send(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_calls.request(db, tenant_id, writer, body)
    except KeyError:
        raise HTTPException(404, "no such lead or contact") from None
    except flip.Refused as e:
        raise HTTPException(409, {"code": "not_allowed", "message": str(e)}) from None
    db.commit()
    return out


# --- ADR-202: direct mail batches (letters, postcards) for Steady to mail after his yes ---

@router.get(P + "/mail")
def mail(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_mail.overview(db, tenant_id)


@router.post(P + "/mail/batch")
def mail_batch(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_mail.build(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    if out["batch"]:
        audit(db, tenant_id, writer.user_id, "re.mail_batch", "Tenant", tenant_id,
              batch=out["batch"]["id"], pieces=len(out["batch"]["pieces"]),
              left_out=len(out["left_out"]))
    db.commit()
    return out


@router.get(P + "/mail/batch/{batch_id}.csv")
def mail_csv(tenant_id: uuid.UUID, batch_id: str, member: TenantMember, db: DB):
    from fastapi.responses import Response

    try:
        text = re_mail.csv_for(db, tenant_id, batch_id)
    except KeyError:
        raise HTTPException(404, "no such batch") from None
    return Response(text, media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="mail-batch-{batch_id}.csv"'})


@router.post(P + "/mail/batch/{batch_id}/mailed")
def mail_mailed(tenant_id: uuid.UUID, batch_id: str, body: dict, writer: TenantWriter,
                db: DB) -> dict:
    try:
        out = re_mail.mark_mailed(db, tenant_id, writer.user_id, batch_id, body)
    except KeyError:
        raise HTTPException(404, "no such batch") from None
    except flip.Refused as e:
        raise HTTPException(409, {"code": "not_allowed", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.mail_mailed", "Tenant", tenant_id,
          batch=batch_id, mailed=out["mailed"], cost_cents=out["cost_cents"])
    db.commit()
    return out


# --- ADR-203: the live seller form, instant follow-up, marketing money only after a yes ---

@router.get(P + "/funnel")
def funnel(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return re_funnel.overview(db, tenant_id)


@router.put(P + "/funnel/settings")
def funnel_settings(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Putting the form live is the owner's own decision."""
    if writer.role != "owner":
        raise HTTPException(403, "only the owner puts the seller form live")
    try:
        st = re_funnel.set_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.funnel_settings", "Tenant", tenant_id,
          form_on=st["form_on"], auto_text=st["auto_text"])
    out = re_funnel.overview(db, tenant_id)
    db.commit()
    return out


@router.post(P + "/funnel/spend", status_code=202)
def funnel_spend(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_funnel.request_spend(db, tenant_id, writer, body)
    except flip.Refused as e:
        raise HTTPException(409, {"code": "not_allowed", "message": str(e)}) from None
    db.commit()
    return out


@router.post(P + "/funnel/paid")
def funnel_paid(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = re_funnel.record_paid(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise HTTPException(409, {"code": "not_allowed", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.marketing_paid", "Tenant", tenant_id,
          test=str(body.get("test")), amount=out["recorded"])
    db.commit()
    return out


# The public seller form: no login. The long random key in the URL is the credential, and
# the page exists only while the owner has the form switched on.
_FORM_PAGE = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta "
              "name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>{t}"
              "</title></head><body><main><h1>{t}</h1><p>{b}</p></main></body></html>")


def _form_settings(db, tenant_id: uuid.UUID, key: str) -> dict | None:
    import hmac

    bind_tenant(db, tenant_id)
    st = re_funnel.settings(db, tenant_id)
    if not (st["form_on"] and st["key"] and hmac.compare_digest(st["key"], key)):
        return None
    return st


@router.get("/f/{tenant_id}/{key}", include_in_schema=False)
def seller_page(tenant_id: uuid.UUID, key: str, db: DB):
    from fastapi.responses import HTMLResponse

    st = _form_settings(db, tenant_id, key)
    if st is None:
        return HTMLResponse(_FORM_PAGE.format(t="Page not found", b="This page isn't "
                                              "available."), status_code=404)
    return HTMLResponse(re_funnel.live_page(tenant_id, st),
                        headers={"X-Robots-Tag": "noindex"})


@router.post("/f/{tenant_id}/{key}", include_in_schema=False)
async def seller_submit(tenant_id: uuid.UUID, key: str, request: Request, db: DB):
    from urllib.parse import parse_qs

    from fastapi.responses import HTMLResponse

    st = _form_settings(db, tenant_id, key)
    if st is None:
        return HTMLResponse(_FORM_PAGE.format(t="Page not found", b="This page isn't "
                                              "available."), status_code=404)
    raw = (await request.body())[:20_000].decode("utf-8", "replace")
    form = {k: v[0] for k, v in parse_qs(raw).items()}
    try:
        out = re_funnel.capture(db, tenant_id, form)
    except flip.Refused as e:
        db.rollback()
        return HTMLResponse(_FORM_PAGE.format(t="Please check the form", b=str(e)),
                            status_code=422)
    if out.get("lead"):
        audit(db, tenant_id, None, "re.form_lead", "Tenant", tenant_id,
              lead_id=out["lead"]["lead_id"], text_consent=out["lead"]["text_consent"])
        db.commit()
        bind_tenant(db, tenant_id)
        try:  # the lead is saved; a follow-up that can't be queued never fails the page
            re_funnel.queue_text(db, tenant_id, out["lead"])
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
    return HTMLResponse(_FORM_PAGE.format(
        t="Thanks, we got it", b="We'll be in touch soon about your property. If you "
        "ticked the box, we may text you; reply STOP any time."))


# --- ADR-204: the outcomes dashboard; real rows and real money only ---

@router.get(P + "/outcomes")
def outcomes_dashboard(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    return re_outcomes.dashboard(db, tenant_id)


# --- ADR-205: the Real Estate Team agents (proposed) and the make-it-real checklist ---

@router.get(P + "/team")
def re_team(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    return {"agents": re_agents.team(db, tenant_id),
            "checklist": re_agents.checklist(db, tenant_id)}


@router.post(P + "/team/propose")
def re_team_propose(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Propose the six as drafts in the Agent Factory (owner only, idempotent). Nothing runs
    until the owner approves a card."""
    if writer.role != "owner":
        raise HTTPException(403, "only the owner can propose agents")
    added = re_agents.seed(db, tenant_id, writer.user_id)
    out = {"added": added, "agents": re_agents.team(db, tenant_id)}
    db.commit()
    return out


@router.put(P + "/team/checklist")
def re_team_tick(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    if writer.role != "owner":
        raise HTTPException(403, "only the owner can tick the checklist")
    from datetime import UTC, datetime

    try:
        re_agents.tick(db, tenant_id, writer.user_id, str(body.get("key") or ""),
                       bool(body.get("done")), datetime.now(UTC).date().isoformat())
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "re.makereal_tick", "Tenant", tenant_id,
          key=body.get("key"), done=bool(body.get("done")))
    out = re_agents.checklist(db, tenant_id)
    db.commit()
    return out


# --- ADR-224: the real estate desk (best deals + any address checked in one step) ---

@router.get(P + "/desk")
def desk(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _fresh(db, tenant_id)
    from . import re_desk

    return re_desk.board(db, tenant_id)


@router.post(P + "/desk/rentcast-test")
def desk_rentcast_test(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """ADR-227: one counted RentCast lookup to show what it answers (code and cause)."""
    from . import re_hub, rentcast_comps

    address = " ".join(str(body.get("address") or "").split())[:200]
    if len(address) < 5:
        leads = re_hub.hub(db, tenant_id)["leads"]
        address = leads[0]["address"] if leads else "1 N Front St, Harrisburg, PA 17101"
    out = rentcast_comps.test(db, tenant_id, address)
    audit(db, tenant_id, writer.user_id, "re.rentcast_test", "Tenant", tenant_id,
          ok=out["ok"], code=out.get("code"))
    db.commit()
    return out


@router.post(P + "/desk/check")
def desk_check(tenant_id: uuid.UUID, body: dict, member: TenantMember, db: DB) -> dict:
    """Asking, rehab, comps, ARV, max offer and profit for one address. Saves nothing but
    the count of paid lookups."""
    from . import re_desk

    try:
        out = re_desk.check(db, tenant_id, body)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()  # ADR-226: a paid RentCast lookup is counted toward the month's limit
    return out


# --- ADR-235: the wholesaling machine: follow-up cadence and buyer blasts, drafts only ---

@router.get(P + "/dispo")
def dispo(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """Every BUY with its wholesale terms and fitting buyers, and the follow-ups due."""
    return re_dispo.board(db, tenant_id)


@router.post(P + "/followups/draft")
def followups_draft(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Each follow-up touch that is due, into Preview. Nothing is sent."""
    out = re_dispo.draft_due(db, tenant_id)
    if out["drafted"]:
        audit(db, tenant_id, writer.user_id, "re.followups_drafted", "Tenant", tenant_id,
              n=len(out["drafted"]))
    db.commit()
    return out


@router.post(P + "/wholesale/deal/{lead_id}/blast")
def wholesale_blast(tenant_id: uuid.UUID, lead_id: str, body: dict, writer: TenantWriter,
                    db: DB) -> dict:
    """One email draft per fitting buyer, into Preview. INTERNAL ONLY without a licensee."""
    try:
        out = re_dispo.blast(db, tenant_id, lead_id, body)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise _bad(e) from None
    if any(d["new"] for d in out["drafted"]):
        audit(db, tenant_id, writer.user_id, "re.blast_drafted", "Tenant", tenant_id,
              lead_id=lead_id, n=sum(1 for d in out["drafted"] if d["new"]))
    db.commit()
    return out


@router.post(P + "/wholesale/buyers/import")
def wholesale_buyers_import(tenant_id: uuid.UUID, body: dict, writer: TenantWriter,
                            db: DB) -> dict:
    """Buyers from a CSV. Only rows marked as agreeing to get deals are added."""
    try:
        out = re_dispo.import_buyers(db, tenant_id, writer.user_id, str(body.get("csv") or ""))
    except flip.Refused as e:
        raise _bad(e) from None
    out["overview"] = re_wholesale.overview(db, tenant_id)
    db.commit()
    return out


# --- ADR-236: the profit guard, the capital, and the research report on one deal ---

@router.get(P + "/guard")
def guard_board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """Every live lead with GO / CHECK FIRST / NEED NUMBERS / NO-GO, and the capital."""
    out = re_guard.deals(db, tenant_id)
    out["explain"] = re_guard.EXPLAIN
    out["mls"] = mls_feed.status()
    return out


@router.put(P + "/guard/settings")
def guard_settings(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        s = re_guard.save_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _bad(e) from None
    audit(db, tenant_id, writer.user_id, "re.guard_settings", "Tenant", tenant_id,
          keys=sorted(k for k in body if k in re_guard.DEFAULTS))
    db.commit()
    return {"settings": s, "capital": re_guard.capital(db, tenant_id, s)}


@router.get(P + "/deal/{lead_id}/report")
def deal_report(tenant_id: uuid.UUID, lead_id: str, member: TenantMember, db: DB) -> dict:
    try:
        return re_diligence.report(db, tenant_id, lead_id)
    except KeyError:
        raise HTTPException(404, "no such lead") from None


@router.post(P + "/deal/{lead_id}/comps/import")
def deal_comps_import(tenant_id: uuid.UUID, lead_id: str, body: dict, writer: TenantWriter,
                      db: DB) -> dict:
    """A comps file for this deal (ADR-237): a PropStream or Propwire export of homes sold
    nearby, or an agent's MLS export. body.source names it (propstream, propwire, mls,
    other); left out, Jackson tells an MLS export by its column names."""
    try:
        re_diligence.report(db, tenant_id, lead_id)  # 404 for an unknown lead
        src = str(body.get("source") or "").strip().lower() or None
        if src is not None and src not in re_diligence.SOURCES:
            raise flip.Refused("source: propstream, propwire, mls or other")
        out = re_diligence.import_comps(db, tenant_id, writer.user_id, lead_id,
                                        str(body.get("csv") or ""), src)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    except flip.Refused as e:
        raise _bad(e) from None
    audit(db, tenant_id, writer.user_id, "re.comps_imported", "Tenant", tenant_id,
          lead_id=lead_id, rows=out["rows"], source=out["source"])
    out["report"] = re_diligence.report(db, tenant_id, lead_id)
    db.commit()
    return out


@router.post(P + "/deal/{lead_id}/comps/pull")
def deal_comps_pull(tenant_id: uuid.UUID, lead_id: str, writer: TenantWriter,
                    db: DB) -> dict:
    """One RealEstateAPI comps call for this deal (ADR-237), only when Steady presses it and
    only with a key set; the answer replaces this deal's comps."""
    try:
        r = re_diligence.report(db, tenant_id, lead_id)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    got = reapi_feed.fetch(r["lead"]["address"])
    if not got["ok"]:
        raise HTTPException(422, {"code": "not_pulled", "message": got["line"]})
    if not got["rows"]:
        return {"rows": 0, "line": got["line"], "report": r}
    out = re_diligence.save_rows(db, tenant_id, writer.user_id, lead_id, got["rows"],
                                 "reapi")
    audit(db, tenant_id, writer.user_id, "re.comps_pulled", "Tenant", tenant_id,
          lead_id=lead_id, rows=out["rows"], source="reapi")
    out["line"] = got["line"]
    out["report"] = re_diligence.report(db, tenant_id, lead_id)
    db.commit()
    return out


@router.post(P + "/deal/{lead_id}/flood")
def deal_flood(tenant_id: uuid.UUID, lead_id: str, writer: TenantWriter, db: DB) -> dict:
    """FEMA's public flood map for this address (one free lookup)."""
    try:
        lead = re_diligence.report(db, tenant_id, lead_id)["lead"]
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    out = re_diligence.look_flood(db, tenant_id, writer.user_id, lead_id, lead["address"])
    db.commit()
    return out

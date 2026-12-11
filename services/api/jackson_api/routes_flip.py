"""ADR-186: the Flip Deal Desk API. Research and drafts only: nothing here makes an offer,
sends, calls, buys or charges. Every number is the user's own estimate."""

import uuid

from fastapi import APIRouter, HTTPException, Response

from . import deal_cap, deal_money, flip, waterfall, wholesaler
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()
P = "/tenants/{tenant_id}/app/flip"


def _refused(e: flip.Refused):
    return HTTPException(422, {"code": "bad_input", "message": str(e)})


@router.get(P + "/under-cap")
def under_cap(tenant_id: uuid.UUID, member: TenantMember, db: DB,
              cap: float = deal_cap.DEFAULT_CAP) -> dict:
    """ADR-222: deals whose price + rehab fit the cap, best estimated profit first."""
    try:
        return deal_cap.under(db, tenant_id, cap)
    except flip.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None


@router.get(P + "/deals")
def deals(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return {"deals": flip.deals(db, tenant_id), "stages": [
        {"key": k, "label": flip.STAGE_WORDS[k]} for k in flip.STAGES],
        "inputs_are": flip.ESTIMATE, "pa_note": flip.PA_NOTE,
        "note": "Numbers are your own estimates. Jackson never invents comps, ARVs or prices."}


@router.post(P + "/analyze")
def analyze(tenant_id: uuid.UUID, body: dict, member: TenantMember, db: DB) -> dict:
    """Run the numbers without saving (try a different offer price)."""
    try:
        return flip.analyze(flip.clean({**body,
                                        "wf_settings": waterfall.settings(db, tenant_id)}))
    except flip.Refused as e:
        raise _refused(e) from None


# --- ADR-207: the investor waterfall calculator and Steady's defaults ---

@router.post(P + "/waterfall")
def waterfall_calc(tenant_id: uuid.UUID, body: dict, member: TenantMember, db: DB) -> dict:
    """Purchase, rehab, sale price (+ fee, return %, days, costs): the full waterfall."""
    st = waterfall.settings(db, tenant_id)
    try:
        raw = {**{k: st[k] for k in waterfall.SETTING_KEYS if k in st}, **body}
        if st.get("tiers") and not body.get("tiers"):
            raw["tiers"] = st["tiers"]
        return waterfall.compute(waterfall.clean(raw))
    except flip.Refused as e:
        raise _refused(e) from None


@router.get(P + "/waterfall/settings")
def waterfall_settings(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return waterfall.settings_view(db, tenant_id)


@router.put(P + "/waterfall/settings")
def waterfall_settings_put(tenant_id: uuid.UUID, body: dict, writer: TenantWriter,
                           db: DB) -> dict:
    try:
        out = waterfall.save_settings(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.waterfall_settings", "Tenant", tenant_id)
    db.commit()
    return out


# --- ADR-211: the wholesaler's side: the buy box and each deal's two price views ---

@router.get(P + "/buybox")
def buybox(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return wholesaler.buybox(db, tenant_id)


@router.put(P + "/buybox")
def buybox_put(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        out = wholesaler.save_buybox(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.buybox", "Tenant", tenant_id)
    db.commit()
    return out


@router.get(P + "/deals/{deal_id}/wholesale")
def deal_wholesale(tenant_id: uuid.UUID, deal_id: str, member: TenantMember,
                   db: DB) -> dict:
    try:
        return wholesaler.deal_view(db, tenant_id, deal_id)
    except KeyError:
        raise HTTPException(404, "no such deal") from None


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


@router.get(P + "/deals/{deal_id}/memo.md")
def memo(tenant_id: uuid.UUID, deal_id: str, member: TenantMember, db: DB) -> Response:
    """ADR-187: the one-page investor memo, a draft Steady sends himself."""
    try:
        d = flip.get(db, tenant_id, deal_id)
        body = flip.memo_md(d, deal_money.memo_money(db, tenant_id, d))
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    except flip.Refused as e:  # ADR-213: a BLOCKED deal has no investor memo
        raise HTTPException(409, {"code": "blocked", "message": str(e)}) from None
    return Response(body, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             f'attachment; filename="deal-memo-{deal_id}-DRAFT.md"'})


@router.get(P + "/deals/{deal_id}/team-memo.md")
def team_memo(tenant_id: uuid.UUID, deal_id: str, writer: TenantWriter, db: DB) -> Response:
    """ADR-213: the team's memo (owner/admin only): ARV, comps, margin, the gate."""
    try:
        d = flip.get(db, tenant_id, deal_id)
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    if not d["analysis"].get("waterfall"):
        raise HTTPException(422, {"code": "bad_input",
                                  "message": "only deals on fixed-return funding"})
    return Response(flip.team_memo_md(d), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             f'attachment; filename="team-memo-{deal_id}-INTERNAL.md"'})


@router.post(P + "/deals/{deal_id}/memo")
def memo_preview(tenant_id: uuid.UUID, deal_id: str, writer: TenantWriter, db: DB) -> dict:
    try:
        d = flip.get(db, tenant_id, deal_id)
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    try:
        c, made = flip.memo_draft(db, tenant_id, d)
    except flip.Refused as e:
        raise HTTPException(409, {"code": "blocked", "message": str(e)}) from None
    cid = str(c.id)
    audit(db, tenant_id, writer.user_id, "flip.memo_prepared", "Tenant", tenant_id,
          deal=deal_id, made=made)
    db.commit()
    return {"content_id": cid, "added": made,
            "message": "The memo waits in Preview. Send it to her yourself; Jackson never "
                       "sends it." if made else "This version of the memo is already in "
                       "Preview."}


@router.get(P + "/board")
def board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-188: the deal pipeline and the investor fund, from what Steady entered."""
    return flip.board(db, tenant_id)


@router.put(P + "/deals/{deal_id}/stage")
def stage(tenant_id: uuid.UUID, deal_id: str, body: dict, writer: TenantWriter,
          db: DB) -> dict:
    try:
        flip.move(db, tenant_id, writer.user_id, deal_id, body)
    except KeyError:
        raise HTTPException(404, "no such deal") from None
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.deal_moved", "Tenant", tenant_id,
          deal=deal_id, stage=body.get("stage"))
    out = flip.board(db, tenant_id)  # before commit: the tenant binding ends with it
    db.commit()
    return out


@router.put(P + "/fund")
def fund(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    try:
        flip.set_fund(db, tenant_id, writer.user_id, body.get("total"))
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.fund_set", "Tenant", tenant_id)
    out = flip.board(db, tenant_id)
    db.commit()
    return out


def _mk(db, tenant_id, writer, what, fn) -> dict:
    try:
        fn()
    except KeyError:
        raise HTTPException(404, "no such entry") from None
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, f"flip.marketing_{what}", "Tenant", tenant_id)
    out = flip.board(db, tenant_id)
    db.commit()
    return out


@router.put(P + "/marketing")
def marketing_budget(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """The separate marketing budget line, as Steady enters it."""
    return _mk(db, tenant_id, writer, "budget",
               lambda: flip.set_marketing(db, tenant_id, writer.user_id, body.get("budget"),
                                          body.get("fee_pct")))


@router.post(P + "/marketing/spend")
def marketing_spend(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Record money Steady already spent. Jackson spends nothing."""
    return _mk(db, tenant_id, writer, "spend",
               lambda: flip.add_spend(db, tenant_id, writer.user_id, body))


@router.delete(P + "/marketing/spend/{spend_id}")
def marketing_unspend(tenant_id: uuid.UUID, spend_id: str, writer: TenantWriter,
                      db: DB) -> dict:
    return _mk(db, tenant_id, writer, "spend_removed",
               lambda: flip.drop_spend(db, tenant_id, writer.user_id, spend_id))


@router.get(P + "/sources")
def sources(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-189: Pennsylvania lead sources for Akeem, public only, each with its next step."""
    from . import flip_leads as fl

    return {**fl.checklist(db, tenant_id), "leads": fl.leads(db, tenant_id)}


@router.post(P + "/sources/{key}/done")
def source_done(tenant_id: uuid.UUID, key: str, body: dict, writer: TenantWriter,
                db: DB) -> dict:
    from . import flip_leads as fl

    try:
        out = fl.mark_done(db, tenant_id, writer.user_id, key, str(body.get("note") or ""))
    except KeyError:
        raise HTTPException(404, "no such source") from None
    db.commit()
    return out


@router.post(P + "/leads")
def add_leads(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Paste rows (address, price) or a CSV export; addresses only, nothing looked up."""
    from . import flip_leads as fl

    text = str(body.get("text") or "")
    if len(text) > 200_000:
        raise HTTPException(413, "paste at most 200,000 characters")
    try:
        out = fl.add_leads(db, tenant_id, writer.user_id, text, str(body.get("source") or ""))
    except KeyError:
        raise HTTPException(422, {"code": "bad_input", "message": "source: pick one of "
                                  "the lead sources"}) from None
    audit(db, tenant_id, writer.user_id, "flip.leads_added", "Tenant", tenant_id,
          added=out["added"])
    out["leads"] = fl.leads(db, tenant_id)
    db.commit()
    return out


@router.delete(P + "/leads/{lead_id}")
def drop_lead(tenant_id: uuid.UUID, lead_id: str, writer: TenantWriter, db: DB) -> dict:
    from . import flip_leads as fl

    try:
        fl.drop_lead(db, tenant_id, lead_id)
    except KeyError:
        raise HTTPException(404, "no such lead") from None
    db.commit()
    return {"removed": lead_id}


# --- ADR-191: the seller funnel, drafts only ---

@router.get(P + "/funnel")
def funnel(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    from . import flip_funnel as ff

    p = ff.get_plan(db, tenant_id)
    spend = flip.marketing(db, tenant_id)["spend"]
    return {"plan": p, "verdicts": ff.verdicts(p, spend), "form": ff.FORM,
            "followups": [{"kind": k, "n": n, "when": w, "body": b}
                          for k, n, w, b in ff.FOLLOWUPS],
            "rules_note": ff.RULES_NOTE, "draft": ff.DRAFT,
            "note": "Drafts only. Nothing is published, sent, spent or launched."}


@router.get(P + "/funnel/landing.html")
def landing(tenant_id: uuid.UUID, member: TenantMember) -> Response:
    """The landing page draft as a file to download. Not published anywhere."""
    from . import flip_funnel as ff

    return Response(ff.landing_html(), media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="we-buy-houses-landing-DRAFT.html"',
                             "X-Robots-Tag": "noindex, nofollow"})


@router.post(P + "/funnel/followups")
def followups(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Put the follow-up texts and emails in Preview. Jackson never sends them."""
    from . import flip_funnel as ff

    out = ff.prepare_followups(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "flip.followups_prepared", "Tenant", tenant_id,
          added=out["added"])
    db.commit()
    return out


@router.put(P + "/funnel/plan")
def funnel_plan(tenant_id: uuid.UUID, body: dict, writer: TenantWriter, db: DB) -> dict:
    """Budget, profit per deal (his estimate) and each test's results, as he enters them."""
    from . import flip_funnel as ff

    try:
        p = ff.set_plan(db, tenant_id, writer.user_id, body)
    except flip.Refused as e:
        raise _refused(e) from None
    audit(db, tenant_id, writer.user_id, "flip.marketing_plan_set", "Tenant", tenant_id)
    out = {"plan": p, "verdicts": ff.verdicts(p, flip.marketing(db, tenant_id)["spend"])}
    db.commit()
    return out


# --- ADR-208: the money on each deal: split, ledger, tax set-aside, refi-hold, agreement ---

def _money(fn):
    try:
        return fn()
    except KeyError:
        raise HTTPException(404, "no such deal or entry") from None
    except flip.Refused as e:
        raise _refused(e) from None


@router.get(P + "/deals/{deal_id}/money")
def money(tenant_id: uuid.UUID, deal_id: str, member: TenantMember, db: DB) -> dict:
    return _money(lambda: deal_money.view(db, tenant_id, deal_id))


@router.put(P + "/deals/{deal_id}/money")
def money_put(tenant_id: uuid.UUID, deal_id: str, body: dict, writer: TenantWriter,
              db: DB) -> dict:
    _money(lambda: deal_money.save_settings(db, tenant_id, writer.user_id, deal_id, body))
    audit(db, tenant_id, writer.user_id, "flip.money_settings", "Tenant", tenant_id,
          deal=deal_id)
    out = _money(lambda: deal_money.view(db, tenant_id, deal_id))
    db.commit()
    return out


@router.post(P + "/deals/{deal_id}/ledger", status_code=201)
def ledger_add(tenant_id: uuid.UUID, deal_id: str, body: dict, writer: TenantWriter,
               db: DB) -> dict:
    out = _money(lambda: deal_money.add_entry(db, tenant_id, writer.user_id, deal_id, body))
    audit(db, tenant_id, writer.user_id, "flip.ledger_entry", "Tenant", tenant_id,
          deal=deal_id)
    db.commit()
    return out


@router.post(P + "/deals/{deal_id}/ledger/{entry_id}/confirm")
def ledger_confirm(tenant_id: uuid.UUID, deal_id: str, entry_id: str, writer: TenantWriter,
                   db: DB) -> dict:
    """ADR-213: an owner or admin confirms an escrow event against the escrow statement."""
    out = _money(lambda: deal_money.confirm_entry(db, tenant_id, writer.user_id, deal_id,
                                                  entry_id))
    audit(db, tenant_id, writer.user_id, "flip.escrow_confirmed", "Tenant", tenant_id,
          deal=deal_id, entry=entry_id)
    db.commit()
    return out


@router.post(P + "/deals/{deal_id}/capital-calls", status_code=201)
def capital_call(tenant_id: uuid.UUID, deal_id: str, body: dict, writer: TenantWriter,
                 db: DB) -> dict:
    """ADR-213: ask her for additional funds (amount, reason). She approves in the portal."""
    d = _money(lambda: deal_money.request_call(db, tenant_id, writer.user_id, deal_id, body))
    audit(db, tenant_id, writer.user_id, "flip.capital_call", "Tenant", tenant_id,
          deal=deal_id, amount=d["capital_calls"][-1]["amount"])
    db.commit()
    return {"capital_calls": d["capital_calls"]}


@router.delete(P + "/deals/{deal_id}/ledger/{entry_id}")
def ledger_drop(tenant_id: uuid.UUID, deal_id: str, entry_id: str, writer: TenantWriter,
                db: DB) -> dict:
    out = _money(lambda: deal_money.drop_entry(db, tenant_id, writer.user_id, deal_id,
                                                entry_id))
    audit(db, tenant_id, writer.user_id, "flip.ledger_removed", "Tenant", tenant_id,
          deal=deal_id)
    db.commit()
    return out


@router.get(P + "/deals/{deal_id}/ledger.csv")
def ledger_csv(tenant_id: uuid.UUID, deal_id: str, member: TenantMember, db: DB):
    body = _money(lambda: deal_money.ledger_csv(db, tenant_id, deal_id))
    return Response(body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="deal-ledger-{deal_id}.csv"'})


@router.get(P + "/deals/{deal_id}/agreement.md")
def agreement(tenant_id: uuid.UUID, deal_id: str, member: TenantMember, db: DB):
    body = _money(lambda: deal_money.agreement_md(db, tenant_id, deal_id))
    return Response(body, media_type="text/markdown; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="investor-agreement-{deal_id}-DRAFT.md"'})

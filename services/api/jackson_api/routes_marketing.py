"""ADR-162: Marketing mode API. Plans, the Steady Ventures 14-day card, the Sales Team
checklist and the one-page offer site draft. Nothing here posts, sends, calls or pays."""

import uuid

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from . import marketing as mk
from .booking import fill as _fill
from .booking import link as booking_link
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter()


@router.get("/tenants/{tenant_id}/app/marketing")
def overview(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    from .marketing_plans import PLANS

    return {"plans": [{"key": p["key"], "title": p["title"], "order": p["order"],
                       "cost_usd": p["cost"]["usd"]} for p in PLANS],
            "week": mk.this_week(db, tenant_id), "sprint": mk.sprint(db, tenant_id),
            "team": mk.team(db, tenant_id)}


@router.post("/tenants/{tenant_id}/app/marketing/prepare")
def prepare(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """The plans as pending ideas and Steady Ventures' first drafts in Preview (once)."""
    ideas = mk.ensure(db, tenant_id)
    drafts = mk.ensure_drafts(db, tenant_id, writer.user_id)
    _fill(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing.prepared", "Tenant", tenant_id,
          ideas=ideas, drafts=drafts)
    db.commit()
    return {"ideas_added": ideas, "drafts_added": drafts,
            "message": "The plans are in Ideas; the first drafts wait in Preview."}


@router.post("/tenants/{tenant_id}/app/marketing/sprint")
def start(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    mk.ensure_drafts(db, tenant_id, writer.user_id)
    _fill(db, tenant_id)
    out = mk.start_sprint(db, tenant_id, writer.user_id)
    audit(db, tenant_id, writer.user_id, "marketing.sprint_started", "Tenant", tenant_id)
    db.commit()
    return out


class BookedIn(BaseModel):
    who: str = Field(min_length=1, max_length=200)


@router.post("/tenants/{tenant_id}/app/marketing/booked")
def booked(tenant_id: uuid.UUID, body: BookedIn, writer: TenantWriter, db: DB) -> dict:
    out = mk.log_booked(db, tenant_id, writer.user_id, body.who)
    audit(db, tenant_id, writer.user_id, "marketing.booked_call", "Tenant", tenant_id)
    db.commit()
    return out


class TickIn(BaseModel):
    done: bool


@router.post("/tenants/{tenant_id}/app/marketing/team/{key}")
def tick(tenant_id: uuid.UUID, key: str, body: TickIn, writer: TenantWriter, db: DB) -> dict:
    try:
        out = mk.tick(db, tenant_id, writer.user_id, key, body.done)
    except KeyError:
        raise HTTPException(404, "no such step") from None
    db.commit()
    return out


@router.get("/tenants/{tenant_id}/app/marketing/site.html")
def site(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> Response:
    """The one-page offer site, a DRAFT that isn't published anywhere (noindex)."""
    from .portfolio import slots

    return Response(mk.site_html(booking_link(db, tenant_id), demos=slots(db, tenant_id)),
                    media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="steady-ventures-offer-DRAFT.html"',
                             "X-Robots-Tag": "noindex"})


@router.get("/tenants/{tenant_id}/app/marketing/tests")
def tests(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-175: the Wojo-style ad test plan per Steady Ventures offer (drafts)."""
    from . import offer_tests as ot

    return {"plans": ot.plans(), "counts": ot.counts(db, tenant_id),
            "note": "Drafts for your yes. Nothing is launched, posted or paid."}


@router.post("/tenants/{tenant_id}/app/marketing/tests/prepare")
def tests_prepare(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    from . import offer_tests as ot

    made = ot.ensure_drafts(db, tenant_id)
    _fill(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing.tests_prepared", "Tenant", tenant_id,
          drafts=made)
    counts = ot.counts(db, tenant_id)  # before commit: the tenant binding ends with it
    db.commit()
    return {"drafts_added": made, "counts": counts,
            "message": "Round 1 creatives wait in Preview, held: they never go out as posts."}


@router.get("/tenants/{tenant_id}/app/marketing/tests.md")
def tests_md(tenant_id: uuid.UUID, member: TenantMember) -> Response:
    from .offer_tests import plan_md

    return Response(plan_md(), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="steady-ventures-ad-tests-DRAFT.md"'})


@router.get("/tenants/{tenant_id}/app/marketing/proposal.md")
def proposal(tenant_id: uuid.UUID, member: TenantMember, client: str | None = None,
             project: str | None = None) -> Response:
    """ADR-176: the custom-build scope and proposal, a draft with [PRICE] left for Steady."""
    from .proposal import proposal_md

    return Response(proposal_md(client, project), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="custom-build-proposal-DRAFT.md"'})


class DemoIn(BaseModel):
    name: str = Field(max_length=200)
    url: str = Field(max_length=400)
    what: str = Field(default="", max_length=400)


@router.get("/tenants/{tenant_id}/app/marketing/portfolio")
def portfolio(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-177: the four demo slots Steady fills in. Every card says DEMO."""
    from . import portfolio as pf

    return {"slots": pf.slots(db, tenant_id), "demo_line": pf.DEMO_LINE}


@router.put("/tenants/{tenant_id}/app/marketing/portfolio/{slot}")
def portfolio_save(tenant_id: uuid.UUID, slot: int, body: DemoIn, writer: TenantWriter,
                   db: DB) -> dict:
    from . import portfolio as pf

    try:
        out = pf.save(db, tenant_id, writer.user_id, slot, body.name, body.url, body.what)
    except KeyError:
        raise HTTPException(404, "no such slot") from None
    except pf.Refused as e:
        raise HTTPException(422, {"code": "not_a_demo", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "marketing.demo_saved", "Tenant", tenant_id,
          slot=slot)
    db.commit()
    return {"slots": out}


@router.delete("/tenants/{tenant_id}/app/marketing/portfolio/{slot}")
def portfolio_clear(tenant_id: uuid.UUID, slot: int, writer: TenantWriter, db: DB) -> dict:
    from . import portfolio as pf

    try:
        out = pf.clear(db, tenant_id, slot)
    except KeyError:
        raise HTTPException(404, "no such slot") from None
    db.commit()
    return {"slots": out}


@router.get("/tenants/{tenant_id}/app/marketing/portfolio.html")
def portfolio_page(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> Response:
    from . import portfolio as pf

    return Response(pf.page_html(pf.slots(db, tenant_id), booking_link(db, tenant_id)),
                    media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="steady-ventures-demos-DRAFT.html"',
                             "X-Robots-Tag": "noindex"})


@router.get("/tenants/{tenant_id}/app/marketing/consult.md")
def consult_sheet(tenant_id: uuid.UUID, member: TenantMember) -> Response:
    """ADR-178: the 15-minute consult question sheet; answers feed the proposal."""
    from .consult_kit import consult_md

    return Response(consult_md(), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="steady-ventures-consult-sheet.md"'})


@router.post("/tenants/{tenant_id}/app/marketing/consult/prepare")
def consult_prepare(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    from .consult_kit import ensure_drafts

    made = ensure_drafts(db, tenant_id)
    _fill(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing.consult_prepared", "Tenant", tenant_id,
          drafts=made)
    db.commit()
    return {"drafts_added": made,
            "message": "The three follow-up emails wait in Preview. You send them yourself."}


@router.post("/tenants/{tenant_id}/app/marketing/emails/prepare")
def emails_prepare(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """ADR-181: cold-email sequences for custom builds and the AI sales coach (drafts)."""
    from .offer_emails import ensure_drafts

    made = ensure_drafts(db, tenant_id)
    _fill(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing.emails_prepared", "Tenant", tenant_id,
          drafts=made)
    db.commit()
    return {"drafts_added": made,
            "message": "The email drafts wait in Preview. Load them into Instantly yourself."}


@router.post("/tenants/{tenant_id}/app/marketing/make-it/prepare")
def make_it_prepare(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """ADR-244: the Make It Command cold-email sequence as drafts in Preview."""
    from .make_it_sales import ensure_drafts

    made = ensure_drafts(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing.make_it_prepared", "Tenant", tenant_id,
          drafts=made)
    db.commit()
    return {"drafts_added": made,
            "message": "The Make It Command emails wait in Preview. Load them into Instantly "
                       "yourself; replies come back through the n8n workflow "
                       "sales-instantly-poll (Instantly Growth) or "
                       "sales-instantly-replies (Hypergrowth webhooks)."}


@router.get("/tenants/{tenant_id}/app/marketing/objections.md")
def objections(tenant_id: uuid.UUID, member: TenantMember) -> Response:
    """ADR-182: objection answers for custom builds and the AI sales coach."""
    from .objections import sheet_md

    return Response(sheet_md(), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition":
                             'attachment; filename="steady-ventures-objections.md"'})


@router.post("/tenants/{tenant_id}/app/marketing/posts/prepare")
def posts_prepare(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """ADR-183: organic post drafts for custom builds and the AI sales coach."""
    from .offer_tests import ensure_posts

    made = ensure_posts(db, tenant_id)
    _fill(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing.posts_prepared", "Tenant", tenant_id,
          drafts=made)
    db.commit()
    return {"drafts_added": made,
            "message": "The posts wait in Preview. Each needs the real booking link and "
                       "your yes." if booking_link(db, tenant_id) is None else
                       "The posts wait in Preview with your booking link. Each needs your "
                       "yes."}


class BookingIn(BaseModel):
    url: str = Field(max_length=400)


@router.get("/tenants/{tenant_id}/app/marketing/booking")
def booking(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """ADR-184: Steady's booking link and how many drafts still wait for it."""
    from . import booking as bk

    return {"link": bk.link(db, tenant_id), "waiting": bk.waiting(db, tenant_id),
            "address": bk.address(db, tenant_id),
            "address_waiting": bk.waiting(db, tenant_id, bk.ADDRESS),
            "note": "Paste it once: every Steady Ventures draft gets it. Nothing is posted "
                    "or sent; changed drafts need your yes in Preview again."}


@router.put("/tenants/{tenant_id}/app/marketing/booking")
def booking_save(tenant_id: uuid.UUID, body: BookingIn, writer: TenantWriter, db: DB) -> dict:
    from . import booking as bk

    try:
        out = bk.save(db, tenant_id, writer.user_id, body.url)
    except bk.Refused as e:
        raise HTTPException(422, {"code": "not_a_link", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "marketing.booking_link_saved", "Tenant", tenant_id,
          filled=out["filled"])
    db.commit()
    return out


class AddressIn(BaseModel):
    address: str = Field(max_length=400)


@router.put("/tenants/{tenant_id}/app/marketing/address")
def address_save(tenant_id: uuid.UUID, body: AddressIn, writer: TenantWriter, db: DB) -> dict:
    """ADR-185: the mailing address every commercial email must show, typed once."""
    from . import booking as bk

    try:
        out = bk.save_address(db, tenant_id, writer.user_id, body.address)
    except bk.Refused as e:
        raise HTTPException(422, {"code": "not_an_address", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "marketing.postal_address_saved", "Tenant",
          tenant_id, filled=out["filled"])
    db.commit()
    return out


# --- ADR-247: the Marketing team (the Marketing leg) ----------------------------------------

@router.get("/tenants/{tenant_id}/app/marketing/leg")
def leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Marketing team board: each agent, its switch, its keys (set or missing, never the
    values), drafts waiting and posts out."""
    from .marketing_team import board

    return board(db, tenant_id)


class SwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/marketing/leg/switch/{agent}")
def leg_switch(tenant_id: uuid.UUID, agent: str, body: SwitchIn, writer: TenantWriter,
               db: DB) -> dict:
    """Only the owner turns an agent on or off. A switch decides what runs by itself each
    week; it never posts, sends or spends."""
    from . import marketing_team as mt

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Marketing team agents")
    try:
        on = mt.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except mt.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "marketing_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent, "on": on, "board": mt.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


@router.post("/tenants/{tenant_id}/app/marketing/leg/draft-week")
def leg_draft_week(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """The Marketing Lead, once, on Steady's press: this week's drafts for all three offers
    into Preview (whatever the switches say). Nothing is posted, sent or spent."""
    from .marketing_team import plan_week

    out = plan_week(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "marketing_team.drafted", "Tenant", tenant_id,
          week=out["week"], drafted=out["drafted"])
    db.commit()
    msg = (f"{out['drafted']} drafts for {out['week']} wait in Preview. Posts need your yes "
           "and your press of Post; briefs, DM scripts and ad ideas are held (not posts); "
           "the newsletter is yours to send." if out["drafted"] else
           f"This week's drafts ({out['week']}) are already in Preview.")
    if out["missing_businesses"]:
        msg += " No business named " + ", ".join(out["missing_businesses"]) + " in Jackson."
    return {**out, "message": msg}


# --- ADR-258: put an offer in, the Marketing team markets it ----------------------------------

class OfferIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    price: str = Field(default="", max_length=60)
    link: str = Field(default="", max_length=500)
    audience: str = Field(default="", max_length=300)
    what: str = Field(default="", max_length=600)
    trading: bool = False


def _offers_view(db, tenant_id) -> dict:
    from . import offer_pipeline as op
    from .mode import view

    rows = []
    for o in op.offers(db, tenant_id):
        p = op.pipeline(db, tenant_id, o["id"])
        rows.append({**o, "nodes": p["nodes"], "waiting_on_you": p["waiting_on_you"]})
    return {"mode": view(), "offers": rows, "veo": op.veo_budget(db, tenant_id),
            "note": "Every piece is a draft in Preview. Nothing posts, sends, spends or "
                    "publishes until you approve it."}


def _motion(db, tenant_id, user_id, oid: str) -> str:
    """ADR-261: queue the offer's motion video. It never gets in the way of the drafts."""
    import logging

    from . import motion_video as mv
    from . import offer_pipeline as op

    try:
        with db.begin_nested():
            return mv.request(db, tenant_id, user_id, op.get(db, tenant_id, oid))
    except Exception as e:  # noqa: BLE001 - e.g. global stop is on
        logging.getLogger(__name__).warning("motion video not queued: %s", type(e).__name__)
        return "off"


def _copy(db, tenant_id, user_id, oid: str) -> str:
    """ADR-262: have Claude write the missing drafts. "off" means the templates are used."""
    import logging

    from . import offer_copy as oc
    from . import offer_pipeline as op

    try:
        with db.begin_nested():
            return oc.request(db, tenant_id, user_id, op.get(db, tenant_id, oid))
    except LookupError:
        raise
    except Exception as e:  # noqa: BLE001 - e.g. global stop is on
        logging.getLogger(__name__).warning("offer copy not queued: %s", type(e).__name__)
        return "off"


@router.get("/tenants/{tenant_id}/app/marketing/offers")
def offers_list(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """Every offer Steady added, each with its pipeline's live state from real rows."""
    return _offers_view(db, tenant_id)


@router.post("/tenants/{tenant_id}/app/marketing/offers")
def offers_add(tenant_id: uuid.UUID, body: OfferIn, writer: TenantWriter, db: DB) -> dict:
    """Add an offer and have the Marketing team work it at once: research, then every
    draft into Preview. Nothing is posted, sent or spent."""
    from . import offer_pipeline as op

    if writer.role != "owner":
        raise HTTPException(403, "only the owner adds offers")
    try:
        o = op.add(db, tenant_id, writer.user_id, body.name, body.price, body.link,
                   body.audience, body.what, body.trading)
    except op.Refused as e:
        raise HTTPException(422, {"code": "bad_offer", "message": str(e)}) from None
    copy = _copy(db, tenant_id, writer.user_id, o["id"])
    out = op.run(db, tenant_id, writer.user_id, o["id"], templates=copy == "off")
    motion = _motion(db, tenant_id, writer.user_id, o["id"])
    audit(db, tenant_id, writer.user_id, "marketing.offer_added", "Tenant", tenant_id,
          offer=o["id"], drafted=out["drafted"])
    db.flush()
    view = _offers_view(db, tenant_id)  # before commit: a new transaction can't see rows
    db.commit()
    return {"offer": o, "drafted": out["drafted"], "pipeline": out["pipeline"], **view,
            "motion_video": motion, "copy": copy,
            "message": (f"Claude is reading {o['name']}'s page and writing its "
                        f"{len(op.PIECES)} drafts. They land in Preview for your yes."
                        if copy == "queued" else
                        f"The Marketing team made {out['drafted']} drafts for {o['name']}. "
                        "They wait in Preview for your yes.")
                       + (" A motion video is being made too." if motion == "queued" else "")}


@router.post("/tenants/{tenant_id}/app/marketing/offers/{oid}/run")
def offers_run(tenant_id: uuid.UUID, oid: str, writer: TenantWriter, db: DB) -> dict:
    """Run the pipeline again: fresh research, and any draft that's missing."""
    from . import offer_pipeline as op

    if writer.role != "owner":
        raise HTTPException(403, "only the owner runs an offer")
    try:
        copy = _copy(db, tenant_id, writer.user_id, oid[:20])
        out = op.run(db, tenant_id, writer.user_id, oid[:20], templates=copy == "off")
    except LookupError:
        raise HTTPException(404, "no such offer") from None
    motion = _motion(db, tenant_id, writer.user_id, oid[:20])
    audit(db, tenant_id, writer.user_id, "marketing.offer_run", "Tenant", tenant_id,
          offer=oid[:20], drafted=out["drafted"])
    db.flush()
    view = _offers_view(db, tenant_id)
    db.commit()
    return {"drafted": out["drafted"], "pipeline": out["pipeline"], **view,
            "motion_video": motion, "copy": copy}


@router.post("/tenants/{tenant_id}/app/marketing/offers/{oid}/rewrite")
def offers_rewrite(tenant_id: uuid.UUID, oid: str, writer: TenantWriter, db: DB) -> dict:
    """ADR-262: set aside the drafts that aren't approved and have them written again."""
    from . import offer_pipeline as op

    if writer.role != "owner":
        raise HTTPException(403, "only the owner has drafts written again")
    try:
        aside = op.rewrite(db, tenant_id, oid[:20])
        copy = _copy(db, tenant_id, writer.user_id, oid[:20])
        out = op.run(db, tenant_id, writer.user_id, oid[:20], templates=copy == "off")
    except LookupError:
        raise HTTPException(404, "no such offer") from None
    audit(db, tenant_id, writer.user_id, "marketing.offer_rewritten", "Tenant", tenant_id,
          offer=oid[:20], set_aside=aside, copy=copy)
    db.flush()
    view = _offers_view(db, tenant_id)
    db.commit()
    return {"set_aside": aside, "drafted": out["drafted"], "copy": copy, **view}


@router.get("/tenants/{tenant_id}/app/marketing/offers/{oid}")
def offers_one(tenant_id: uuid.UUID, oid: str, member: TenantMember, db: DB) -> dict:
    from . import offer_pipeline as op

    try:
        return op.pipeline(db, tenant_id, oid[:20])
    except LookupError:
        raise HTTPException(404, "no such offer") from None


@router.delete("/tenants/{tenant_id}/app/marketing/offers/{oid}")
def offers_remove(tenant_id: uuid.UUID, oid: str, writer: TenantWriter, db: DB) -> dict:
    """Takes the offer off the list. Its drafts stay in Preview."""
    from . import offer_pipeline as op

    if writer.role != "owner":
        raise HTTPException(403, "only the owner removes offers")
    if not op.remove(db, tenant_id, oid[:20]):
        raise HTTPException(404, "no such offer")
    audit(db, tenant_id, writer.user_id, "marketing.offer_removed", "Tenant", tenant_id,
          offer=oid[:20])
    db.flush()
    view = _offers_view(db, tenant_id)
    db.commit()
    return view

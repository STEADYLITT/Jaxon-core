"""Offer push (ADR-080): Steady names limited-time Whop codes; Jackson drafts the plan and
the messages from real Whop rows and queues them in Approvals. Nothing is sent."""

import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from . import offer_push as O
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["offers"])


class PushIn(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=5)
    ends_at: datetime
    business_id: uuid.UUID | None = None

    @field_validator("codes")
    @classmethod
    def _codes(cls, v):
        out = [c.strip().upper() for c in v if c.strip()]
        if not out or any(not re.fullmatch(r"[A-Z0-9_-]{2,40}", c) for c in out):
            raise ValueError("codes are letters, digits, - or _")
        return out


def _codes(raw: str) -> list[str]:
    out = [c.strip().upper() for c in (raw or "").split(",") if c.strip()]
    if any(not re.fullmatch(r"[A-Z0-9_-]{2,40}", c) for c in out) or len(out) > 5:
        raise HTTPException(422, "codes are letters, digits, - or _ (up to 5)")
    return out


@router.get("/tenants/{tenant_id}/money")
def money_page(tenant_id: uuid.UUID, m: TenantMember, db: DB, codes: str = "",
               ends_at: datetime | None = None, business_id: uuid.UUID | None = None) -> dict:
    """ADR-088: the daily Money page from real Whop rows."""
    from . import money as M

    bid = business_id or M.default_business(db, tenant_id)
    ends = (ends_at if ends_at is None or ends_at.tzinfo else ends_at.replace(tzinfo=UTC))
    return M.page(db, tenant_id, bid, _codes(codes), ends)


@router.post("/tenants/{tenant_id}/money/posts", status_code=202)
def money_posts(tenant_id: uuid.UUID, body: PushIn, w: TenantWriter, db: DB) -> dict:
    """ADR-088: drafts for the next three days of posts, waiting in Approvals."""
    from . import money as M

    if w.role != "owner":
        raise HTTPException(403, "only the owner starts post drafts")
    ends = body.ends_at if body.ends_at.tzinfo else body.ends_at.replace(tzinfo=UTC)
    bid = body.business_id or M.default_business(db, tenant_id)
    ids = M.start_posts(db, tenant_id, w.user_id, bid, body.codes, ends)
    db.commit()
    return {"runs": [str(i) for i in ids], "days": 3, "posted": False}


@router.get("/tenants/{tenant_id}/money/week")
def money_week(tenant_id: uuid.UUID, m: TenantMember, db: DB, codes: str = "",
               ends_at: datetime | None = None, business_id: uuid.UUID | None = None) -> dict:
    """ADR-096: the next 7 days: who to contact, what to post, what to offer (real rows)."""
    from . import money as M
    from .week_plan import plan

    bid = business_id or M.default_business(db, tenant_id)
    ends = (ends_at if ends_at is None or ends_at.tzinfo else ends_at.replace(tzinfo=UTC))
    return plan(db, tenant_id, bid, _codes(codes), ends, show_names=m.role == "owner")


@router.get("/tenants/{tenant_id}/money/customers")
def money_customers(tenant_id: uuid.UUID, m: TenantMember, db: DB,
                    business_id: uuid.UUID | None = None) -> dict:
    """ADR-102: top, recent and lapsed-valuable customers from real Whop history (owner)."""
    from . import money as M
    from .week_plan import customers

    if m.role != "owner":
        raise HTTPException(403, "customer names are shown to the owner only")
    return customers(db, tenant_id, business_id or M.default_business(db, tenant_id))


class TodayIn(BaseModel):
    codes: list[str] = Field(default_factory=list, max_length=5)
    ends_at: datetime | None = None
    business_id: uuid.UUID | None = None


@router.post("/tenants/{tenant_id}/money/week/today", status_code=202)
def money_today(tenant_id: uuid.UUID, body: TodayIn, w: TenantWriter, db: DB) -> dict:
    """ADR-096: drafts of today's actions, each waiting in Approvals; nothing is sent."""
    from . import money as M
    from .week_plan import start_today

    if w.role != "owner":
        raise HTTPException(403, "only the owner starts today's drafts")
    bid = body.business_id or M.default_business(db, tenant_id)
    ends = body.ends_at if body.ends_at is None or body.ends_at.tzinfo else \
        body.ends_at.replace(tzinfo=UTC)
    ids = start_today(db, tenant_id, w.user_id, bid, _codes(",".join(body.codes)), ends)
    db.commit()
    return {"runs": [str(i) for i in ids], "sent": False}


class ShopBatchIn(BaseModel):
    business_id: uuid.UUID | None = None


@router.post("/tenants/{tenant_id}/shop/batch", status_code=202)
def shop_batch(tenant_id: uuid.UUID, body: ShopBatchIn, w: TenantWriter, db: DB) -> dict:
    """ADR-094: stage STU's real Whop offers as Shopify drafts behind one approval."""
    from . import money as M
    from .runs import CommandError, create_run

    if w.role != "owner":
        raise HTTPException(403, "only the owner stages Shopify drafts")
    bid = body.business_id or M.default_business(db, tenant_id)
    try:
        run, _ = create_run(db, tenant_id, w.user_id, {
            "type": "EXECUTE", "objective": "Stage Shopify drafts from real Whop offers",
            "business_id": str(bid) if bid else None,
            "idempotency_key": f"shop-batch-{uuid.uuid4().hex}"},
            first_task={"kind": "shopify_batch", "title": "Stage Shopify drafts from real "
                        "Whop offers", "tool_scope": ["shopify.drafts"],
                        "input": {"business_id": str(bid) if bid else None}})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, e.message) from None
    db.commit()
    return {"run_id": str(run.id), "published": False}


@router.get("/tenants/{tenant_id}/offers/facts")
def offer_facts(tenant_id: uuid.UUID, m: TenantMember, db: DB,
                business_id: uuid.UUID | None = None) -> dict:
    return O.facts(db, tenant_id, business_id)


@router.post("/tenants/{tenant_id}/offers/push", status_code=202)
def push(tenant_id: uuid.UUID, body: PushIn, w: TenantWriter, db: DB) -> dict:
    if w.role != "owner":
        raise HTTPException(403, "only the owner starts an offer push")
    ends = body.ends_at if body.ends_at.tzinfo else body.ends_at.replace(tzinfo=UTC)
    if ends <= datetime.now(UTC):
        raise HTTPException(409, "those codes have already ended")
    f = O.facts(db, tenant_id, body.business_id)
    ids = O.start(db, tenant_id, w.user_id, body.codes, ends, body.business_id)
    db.commit()
    return {"runs": [str(i) for i in ids], "facts": f, "drafts": list(O.DRAFTS),
            "sent": False}


# --- ADR-250: the Offers team (the Offers leg) ----------------------------------------------

@router.get("/tenants/{tenant_id}/app/offers/leg")
def leg(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """The Offers team board: each agent, its switch, its keys (set or missing, never the
    values), held drafts waiting and the live offers with their pages and checkouts."""
    from .offers_team import board

    return board(db, tenant_id)


class SwitchIn(BaseModel):
    on: bool


@router.post("/tenants/{tenant_id}/app/offers/leg/switch/{agent}")
def leg_switch(tenant_id: uuid.UUID, agent: str, body: SwitchIn, writer: TenantWriter,
               db: DB) -> dict:
    """Only the owner turns an agent on or off. A switch decides what runs by itself each
    week; it never publishes, creates a product or a payment link, or approves anything."""
    from .mode import refuse_parked

    refuse_parked("offers", body.on)  # ADR-258: marketing-only
    from . import offers_team as ot

    if writer.role != "owner":
        raise HTTPException(403, "only the owner switches Offers team agents")
    try:
        on = ot.set_switch(db, tenant_id, writer.user_id, agent[:40], body.on)
    except ot.Refused as e:
        raise HTTPException(422, {"code": "cant_switch", "message": str(e)}) from None
    audit(db, tenant_id, writer.user_id, "offers_team.switch", "Tenant", tenant_id,
          agent=agent[:40], on=on)
    db.flush()
    out = {"agent": agent, "on": on, "board": ot.board(db, tenant_id)}  # before commit:
    db.commit()  # a new transaction no longer sees tenant rows
    return out


@router.post("/tenants/{tenant_id}/app/offers/leg/run")
def leg_run(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """The Offers team once, on Steady's press, whatever the switches say: the live offers
    list, plus offer sheets, page drafts and checkout plans held in Preview. Nothing goes
    public; no product or payment link is created."""
    from .offers_team import run

    out = run(db, tenant_id)
    audit(db, tenant_id, writer.user_id, "offers_team.run", "Tenant", tenant_id,
          week=out["week"], drafted=out["drafted"])
    db.commit()
    msg = (f"{out['drafted']} held drafts for {out['week']} wait in Preview (offer sheets, "
           "page drafts, checkout plans). Nothing went live and nothing was created in Whop "
           "or Shopify." if out["drafted"] else
           f"This week's Offers drafts ({out['week']}) are already in Preview.")
    if out["missing_businesses"]:
        msg += " No business named " + ", ".join(out["missing_businesses"]) + " in Jackson."
    return {**out, "message": msg}

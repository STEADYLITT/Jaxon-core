"""The Reality Test (ADR-126): both tracks for Home and Ideas; start it; set the checkout
link that replaces the marked PLACEHOLDER in a track's post drafts."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from . import reality as R
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["reality"])


@router.get("/tenants/{tenant_id}/app/review")
def get_review(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    """ADR-153: the weekly review: what Jackson tried, what sold, what was stopped."""
    from .weekly_review import review

    return review(db, tenant_id)


@router.get("/tenants/{tenant_id}/app/reality")
def get_reality(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    b = R.board(db, tenant_id)
    return {**b, "ranking": R.rank(db, tenant_id), "next": R.next_action(db, tenant_id, b)}


@router.get("/tenants/{tenant_id}/app/next")
def get_next(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    """ADR-140: the ONE next action for Steady, and every step to the first sale."""
    from .whop_sync import status as sales_check

    b = R.board(db, tenant_id)
    return {"next": R.next_action(db, tenant_id, b),
            "steps": R.first_sale_steps(db, tenant_id, b),
            "sales_check": sales_check(db, tenant_id)}  # ADR-155


@router.post("/tenants/{tenant_id}/app/reality/start")
def start_reality(tenant_id: uuid.UUID, w: TenantWriter, db: DB) -> dict:
    if w.role != "owner":
        raise HTTPException(403, "only the owner starts the reality test")
    done = R.start(db, tenant_id, w.user_id)
    audit(db, tenant_id, w.user_id, "reality.started", "Tenant", tenant_id, done=done)
    db.commit()
    return {"queued": done}


class CheckoutIn(BaseModel):
    business_id: uuid.UUID
    url: str = Field(min_length=10, max_length=500)

    @field_validator("url")
    @classmethod
    def _https(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith("https://") or " " in v:
            raise ValueError("the checkout link must be a full https:// address")
        return v


@router.post("/tenants/{tenant_id}/app/reality/checkout")
def set_checkout(tenant_id: uuid.UUID, body: CheckoutIn, w: TenantWriter, db: DB) -> dict:
    """Steady says where people buy. The link replaces the PLACEHOLDER in that business's
    unposted drafts (each edited draft is reviewed again before it can be posted)."""
    from .models import Business, KnowledgeDoc

    if w.role != "owner":
        raise HTTPException(403, "only the owner sets the checkout link")
    b = db.get(Business, body.business_id)
    if b is None or b.tenant_id != tenant_id:
        raise HTTPException(404, "company not found")
    doc = db.scalar(select(KnowledgeDoc).where(
        KnowledgeDoc.tenant_id == tenant_id, KnowledgeDoc.business_id == b.id,
        KnowledgeDoc.folder == "offer", KnowledgeDoc.title == "Checkout link"))
    if doc is None:
        doc = KnowledgeDoc(tenant_id=tenant_id, business_id=b.id, folder="offer",
                           title="Checkout link", body=body.url, written_by="steady",
                           updated_by=w.user_id)
        db.add(doc)
    else:
        doc.body, doc.updated_by, doc.written_by = body.url, w.user_id, "steady"
    n = R.apply_checkout(db, tenant_id, b.id, body.url)
    audit(db, tenant_id, w.user_id, "reality.checkout_set", "Business", b.id, url=body.url,
          drafts_updated=n)
    db.commit()
    return {"business_id": str(b.id), "url": body.url, "drafts_updated": n}


@router.post("/tenants/{tenant_id}/app/reality/checkout/refresh")
def refresh_checkout(tenant_id: uuid.UUID, w: TenantWriter, db: DB) -> dict:
    """ADR-133: read STU's checkout from Whop again (after creating the plan in Whop)."""
    if w.role != "owner":
        raise HTTPException(403, "only the owner re-checks the checkout")
    out = R.refresh_checkout(db, tenant_id, w.user_id)
    audit(db, tenant_id, w.user_id, "reality.checkout_checked", "Tenant", tenant_id,
          ok=out.get("ok"), url=out.get("url"))
    db.commit()
    return out


# --- ADR-141: payments: where each business sells ----------------------------------------

@router.get("/tenants/{tenant_id}/app/payments")
def get_payments(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    """Whop / Shopify / Stripe states from real config, and each company's setting and the
    checkout link its drafts carry (no outside calls here)."""
    from .payments import payments

    return payments(db, tenant_id)


class SellsOnIn(BaseModel):
    sells_on: str | None = Field(default=None, max_length=16)


@router.put("/tenants/{tenant_id}/companies/{business_id}/sells-on")
def put_sells_on(tenant_id: uuid.UUID, business_id: uuid.UUID, body: SellsOnIn,
                 w: TenantWriter, db: DB) -> dict:
    """Steady says where a company sells. Its unposted drafts then carry that checkout link
    (or the marked PLACEHOLDER when there is none yet). Nothing is posted or charged."""
    from . import payments as P
    from .models import Business

    if w.role != "owner":
        raise HTTPException(403, "only the owner says where a company sells")
    if body.sells_on == "stripe":
        raise HTTPException(422, P.NO_STRIPE)
    if body.sells_on is not None and body.sells_on not in P.CHOICES:
        raise HTTPException(422, "pick whop or shopify")
    b = db.get(Business, business_id)
    if b is None or b.tenant_id != tenant_id:
        raise HTTPException(404, "company not found")
    before, was = b.sells_on, P.sells_on(b)[0]
    b.sells_on = body.sells_on
    db.flush()
    found = P.checkout_for(db, tenant_id, b, live=True)
    # a hiccup reading the same provider never strips a good link from the drafts
    n = (P.set_link(db, tenant_id, b, found, w.user_id)
         if found.get("url") or found["sells_on"] != was else 0)
    audit(db, tenant_id, w.user_id, "payments.sells_on_set", "Business", b.id,
          before=before, after=body.sells_on, checkout=found.get("url"), drafts_updated=n)
    db.commit()
    return {"business_id": str(b.id), "sells_on": found["sells_on"],
            "inferred": found["inferred"], "checkout": found.get("url"),
            "problem": found.get("error"), "drafts_updated": n}

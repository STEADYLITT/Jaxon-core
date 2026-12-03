"""Payments (ADR-141): where each business takes the money, and the checkout link its post
drafts carry.

Three ways to get paid, read from real state:
  Whop      LIVE when WHOP_API_KEY is set; the link is the real purchase link of the
            business's visible Whop plan (STU sells here).
  Shopify   checkout is DRAFT-ONLY: Jackson makes products as drafts; a link exists only
            once Steady publishes the product (its own approval).
  Stripe    NOT BUILT: Jackson has no Stripe connection; it can't be picked.

Each business has a plain setting, `sells_on`. When it is not set Jackson infers a default
and says so: STU sells on Whop, the Reality Test's new business on Shopify. A checkout
link Steady typed himself always wins. Drafts carry the link; if there is no link they
carry the marked PLACEHOLDER, which blocks Post.
"""

from sqlalchemy import or_, select

CHOICES = ("whop", "shopify")
NAMES = {"whop": "Whop", "shopify": "Shopify", "stripe": "Stripe"}
NOT_SET = "where this business sells isn't set: pick Whop or Shopify (More → Payments)"
NO_STRIPE = "Stripe isn't built in Jackson yet: pick Whop or Shopify"


def sells_on(b) -> tuple[str | None, bool]:
    """(where it sells, inferred?). STU → Whop and the Reality Test business → Shopify
    when Steady hasn't said."""
    from .reality import STU

    if b.sells_on:
        return b.sells_on, False
    if (b.name or "").strip().lower() == STU.lower():
        return "whop", True
    if b.source_system == "reality_test":
        return "shopify", True
    return None, True


def _saved_link(db, tenant_id, bid):
    from .reality import _doc

    return _doc(db, tenant_id, bid, "Checkout link")


def shopify_product(db, tenant_id, b):
    """The business's Shopify product (newest first): by business or by its idea."""
    from .models import ShopProduct

    conds = [ShopProduct.business_id == b.id]
    if b.source_id:
        try:
            import uuid

            conds.append(ShopProduct.opportunity_id == uuid.UUID(str(b.source_id)))
        except ValueError:
            pass
    return db.scalar(select(ShopProduct).where(ShopProduct.tenant_id == tenant_id, or_(*conds))
                     .order_by(ShopProduct.created_at.desc()).limit(1))


def shopify_checkout(db, tenant_id, b) -> dict:
    p = shopify_product(db, tenant_id, b)
    if p is None:
        return {"error": "no Shopify product for it yet (Jackson makes it as a draft)"}
    if p.backend == "mock":
        return {"error": "its Shopify product is a MOCK (Shopify isn't connected): no real "
                         "checkout"}
    if p.status != "ACTIVE":
        return {"error": "its Shopify product is still a DRAFT: publish it first (its own "
                         "approval), then checkout works", "admin_url": p.admin_url}
    if not p.store or not p.handle:
        return {"error": "Shopify gave no store address for the product"}
    return {"url": f"https://{p.store}/products/{p.handle}", "source": "Shopify product",
            "admin_url": p.admin_url}


def checkout_for(db, tenant_id, b, live: bool = False) -> dict:
    """The checkout link for a business's drafts, or {"error": plain words}.
    live=True asks Whop now; otherwise the last link Jackson saved is used."""
    from . import reality as R

    where, inferred = sells_on(b)
    out = {"sells_on": where, "inferred": inferred}
    saved = _saved_link(db, tenant_id, b.id)
    if saved is not None and saved.written_by == "steady" and saved.body:
        return {**out, "url": saved.body, "source": "the link you set"}
    if where is None:
        return {**out, "error": NOT_SET}
    if where == "stripe":
        return {**out, "error": NO_STRIPE}
    if where == "shopify":
        return {**out, **shopify_checkout(db, tenant_id, b)}
    if live:
        found = R.whop_checkout(db, tenant_id, b.id)
        if found.get("url"):
            return {**out, **found}
        return {**out, "error": R.plain_checkout_error(found["error"])}
    if saved is not None and saved.written_by == "whop" and saved.body:
        return {**out, "url": saved.body, "source": "Whop plans API"}
    last = R.last_check(db, tenant_id, b.id)
    return {**out, "error": last.get("note") or "Whop hasn't been checked yet: press "
                                                "Re-check on the Reality Test card"}


def replace_in_drafts(db, tenant_id, bid, old: str, new: str) -> int:
    """Swap one checkout link for another in the business's unposted drafts; each edited
    draft is reviewed again (approval is cleared). Returns how many changed."""
    from .content import review
    from .models import ContentItem

    if not old or old == new:
        return 0
    n = 0
    for c in db.scalars(select(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == bid,
            ContentItem.status.in_(("draft", "in_review", "approved")))):
        if old in (c.body or ""):
            c.body = c.body.replace(old, new)
            rv = review({"channel": c.channel, "title": c.title, "body": c.body,
                         "hashtags": c.hashtags, "sponsored": c.sponsored,
                         "assets": c.assets}, None)
            c.review, c.approved_by, c.approved_at = rv, None, None
            c.status = "in_review" if rv["passed"] else "draft"
            n += 1
    return n


def set_link(db, tenant_id, b, found: dict, user_id=None) -> int:
    """Make the drafts carry `found` (a link, or the PLACEHOLDER when there is none),
    replacing whatever link Jackson put there before. A link Steady set is never touched."""
    from .models import KnowledgeDoc
    from .reality import PLACEHOLDER

    saved = _saved_link(db, tenant_id, b.id)
    if saved is not None and saved.written_by == "steady":
        return 0
    old = saved.body if saved is not None and saved.body else PLACEHOLDER
    new = found.get("url") or PLACEHOLDER
    writer = "whop" if found.get("source") == "Whop plans API" else (
        "shopify" if found.get("source") == "Shopify product" else "jackson")
    if found.get("url"):
        if saved is None:
            db.add(KnowledgeDoc(tenant_id=tenant_id, business_id=b.id, folder="offer",
                                title="Checkout link", body=new, written_by=writer,
                                updated_by=user_id))
        else:
            saved.body, saved.written_by, saved.updated_by = new, writer, user_id
    elif saved is not None:
        db.delete(saved)  # the old provider's link must not stay in the drafts
    n = replace_in_drafts(db, tenant_id, b.id, old, new)
    if old != PLACEHOLDER and new != PLACEHOLDER:
        n += replace_in_drafts(db, tenant_id, b.id, PLACEHOLDER, new)
    return n


def after_publish(db, tenant_id, product) -> int:
    """A Shopify product was just published: if its business sells on Shopify, its drafts
    now carry the real product link."""
    from .models import Business

    b = db.get(Business, product.business_id) if product.business_id else None
    if b is None and product.opportunity_id:
        b = db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                             Business.source_id == str(product.opportunity_id)))
    if b is None or sells_on(b)[0] != "shopify":
        return 0
    found = checkout_for(db, tenant_id, b)
    return set_link(db, tenant_id, b, found) if found.get("url") else 0


def providers(db, tenant_id) -> list[dict]:
    """The three ways to get paid, from real state (names only, never a value)."""
    from .connectors import shopify as S
    from .connectors import whop as W
    from .models import ShopProduct

    whop_on = W.configured()
    shop_cfg = S.live_config()
    active = db.scalar(select(ShopProduct.id).where(
        ShopProduct.tenant_id == tenant_id, ShopProduct.status == "ACTIVE",
        ShopProduct.backend != "mock").limit(1)) is not None
    return [
        {"id": "whop", "name": "Whop", "state": "LIVE" if whop_on else "MOCK",
         "pickable": True,
         "what": ("Real checkout: each business's visible Whop plan link (STU sells here)."
                  if whop_on else "Not connected: set WHOP_API_KEY in Railway.")},
        {"id": "shopify", "name": "Shopify checkout",
         "state": ("LIVE" if active else "DRAFT ONLY") if shop_cfg else "MOCK",
         "pickable": True,
         "what": ("A product is published, so its checkout takes real money."
                  if shop_cfg and active else
                  "Jackson makes products as drafts only. Checkout works after you publish "
                  "one (its own approval)." if shop_cfg else
                  "Not connected: set SHOPIFY_STORE_DOMAIN and its token in Railway.")},
        {"id": "stripe", "name": "Stripe", "state": "NOT BUILT", "pickable": False,
         "what": "Jackson has no Stripe connection. Pick Whop or Shopify instead."},
    ]


def company_rows(db, tenant_id) -> list[dict]:
    from .models import Business

    rows = []
    for b in db.scalars(select(Business).where(Business.tenant_id == tenant_id,
                                               Business.status == "active")
                        .order_by(Business.name)):
        c = checkout_for(db, tenant_id, b)
        rows.append({"business_id": str(b.id), "name": b.name, "sells_on": c["sells_on"],
                     "inferred": c["inferred"], "set": b.sells_on is not None,
                     "checkout": c.get("url"), "source": c.get("source"),
                     "problem": c.get("error"), "admin_url": c.get("admin_url")})
    return rows


def payments(db, tenant_id) -> dict:
    return {"providers": providers(db, tenant_id), "companies": company_rows(db, tenant_id),
            "note": "Drafts carry the company's checkout link. With no link they carry a "
                    "marked PLACEHOLDER and can't be posted."}

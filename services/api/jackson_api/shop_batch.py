"""Shopify drafts, ready to approve (ADR-094).

From STU's real offers (the products and prices of its paid Whop sales, read live from
Whop), Jackson writes each product's copy (Claude when LIVE, ADR-090) and asks Steady ONCE
with the whole batch. That one yes creates every product as a Shopify DRAFT: never active,
never published (publishing stays its own production change). Each product is checked to
have come back as DRAFT; anything else stops the batch.

Rule Zero: no paid Whop sale for a product, no draft. Prices are the real Whop price
(the most common paid total for that product).
"""

import uuid
from collections import Counter

from .worker_errors import NonRetryableError

MAX_PRODUCTS = 10


def whop_offers(api, max_pages: int = 5) -> list[dict]:
    """Distinct products from paid Whop payments: title, product id, real price, sales."""
    seen: dict[str, dict] = {}
    for i, p in enumerate(api.payments()):
        if i >= max_pages * 100:
            break
        if p.get("status") != "paid":
            continue
        from .connectors import whop as W
        from .sales_loop import _product

        title = _product(p).strip()
        cents = W.money_cents(p.get("total"))
        if not title or cents <= 0:
            continue
        pid = str((p.get("product") or {}).get("id") or p.get("product_id") or title)
        o = seen.setdefault(pid, {"product_id": pid, "title": title, "prices": Counter()})
        o["prices"][cents] += 1
    out = []
    for o in seen.values():
        cents, _ = o["prices"].most_common(1)[0]
        out.append({"product_id": o["product_id"], "title": o["title"][:200],
                    "price_cents": cents, "paid_sales": sum(o["prices"].values())})
    return sorted(out, key=lambda x: -x["paid_sales"])[:MAX_PRODUCTS]


def _html(text: str) -> str:
    import html

    return "".join(f"<p>{html.escape(p.strip())}</p>" for p in text.split("\n") if p.strip())


def batch_handler(ctx):
    """CMO · Store (drafts): stage real STU offers as Shopify drafts behind one yes."""
    from sqlalchemy import select

    from .connectors import whop as W
    from .connectors.claims import check_claims
    from .drafting import label, write
    from .models import Business
    from .policy import Action, Category
    from .worker import TaskResult

    if not W.configured():
        raise NonRetryableError("Whop isn't connected (WHOP_API_KEY): no real offers to "
                                "stage, so no drafts (Rule Zero)")
    offers = whop_offers(W.client())
    if not offers:
        return TaskResult({"staged": 0, "summary": "no paid Whop sales yet: nothing to stage "
                                                  "(Rule Zero)"})
    bid = uuid.UUID(ctx.input["business_id"]) if (ctx.input or {}).get("business_id") else None
    with ctx.db_session() as db:
        brand = (db.scalar(select(Business.name).where(Business.id == bid)) if bid else None) \
            or "Steady Trades University"
        db.rollback()
    items = []
    for o in offers:
        base = (f"{o['title']} from {brand}.\nJoin on Whop; access is given right after "
                "checkout. Questions? Reply to your receipt and a person will help.")
        d = write(ctx, f"shop:{o['product_id']}", purpose="Shopify product description, 2-3 "
                  "short plain paragraphs, no prices, no claims", template=base, limit=700,
                  facts={"product": o["title"], "brand": brand, "paid_sales": o["paid_sales"]},
                  must_keep=[o["title"]])
        text = d["text"] if not check_claims(d["text"]) else base
        items.append({**o, "description": text, "written_by": d["by"], "label": label(d)})
    desc = (f"Create {len(items)} Shopify DRAFT product(s) for {brand} from its real Whop "
            "offers. Drafts only: nothing is published or made active.\n\n" + "\n\n".join(
                f"{i + 1}. {x['title']} · ${x['price_cents'] / 100:.2f} (real Whop price, "
                f"{x['paid_sales']} paid sale(s))\n{x['description']}\n({x['label']})"
                for i, x in enumerate(items)))[:4900]
    ctx.authorize(Action(Category.SANDBOX_CHANGE, desc, channel="shopify",
                         target="shopify_drafts", always_ask=True))
    shop = ctx.shopify()
    made = []
    for x in items:
        r = shop.create_draft(_action_desc=desc, title=x["title"],
                              description_html=_html(x["description"]),
                              price=x["price_cents"] / 100, product_type="Course",
                              vendor=brand, tags=["jackson-draft", "whop"])
        if str(r.get("status")).upper() != "DRAFT" or not r.get("verified"):
            raise NonRetryableError(f"'{x['title']}' came back {r.get('status')}, not a "
                                    "verified DRAFT: stopped")
        made.append({"title": x["title"], "status": "DRAFT", "id": r.get("product_id"),
                     "admin_url": r.get("admin_url"), "backend": r.get("backend"),
                     "price_cents": r.get("price_cents")})
        ctx.log(f"Shopify DRAFT: {x['title']} (${x['price_cents'] / 100:.2f})")
    return TaskResult({"staged": len(made), "products": made, "published": False,
                       "backend": made[0]["backend"] if made else None,
                       "summary": f"{len(made)} Shopify draft product(s) created from real "
                                  "Whop offers; nothing published"})

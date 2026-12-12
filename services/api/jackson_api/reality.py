"""The Reality Test (ADR-126): can Jackson find an opportunity, build it and sell it, with
real money coming in? Two tracks, real rows only.

Track A, Steady Trades University: a week of real post drafts, the Post button, and lead /
sale counters that count only verified events. STU is sold on Whop: the checkout link is
the real purchase link of STU's Whop plan, read from the Whop plans API (never invented).
If Whop gives none, the posts carry a clearly marked PLACEHOLDER and can't be posted until
Steady sets the link.

Track B, one NEW business Jackson picks himself from the sourced ideas on the Opportunity
Board: the one best suited to be found, built and sold end to end with the hands that are
LIVE now, as a digital product or simple offer, under a $20 cap and no ad spend. Jackson
prepares everything as drafts: a Shopify DRAFT product, an unpublished (draft deploy)
Netlify landing page preview, 3 post drafts, the checkout path and a one-page plan with how
we know it worked (1 real sale in 14 days) and the stop rule. Nothing goes public, is
posted or charges anyone until Steady presses Approve / Post.
"""

import json
import os
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from .worker_errors import NonRetryableError

STU = "Steady Trades University"
PLACEHOLDER = "[CHECKOUT LINK: PLACEHOLDER until Steady says where people buy]"
CAP_CENTS = 2000  # Track B: under $20 in total
DAYS = 14  # Track B: how long the test runs
GOAL = "1 real sale in 14 days"
STOP = ("Stop if there is no real sale after 14 days, or if real spend reaches $20 first: "
        "pause the posts, leave the Shopify product as a draft (unpublish it if it was "
        "published) and take the landing page down. Then pick the next idea.")
# The hands Track B builds and sells with (LIVE ones only count)
HANDS = {"shopify": "Shopify (the product and its checkout)",
         "hosting": "Netlify (the landing page)", "social": "Upload-Post (the posts)",
         "models": "Claude (the writing)"}
EXTRA_HANDS = {"video": "fal.ai (a short clip, if approved)",
               "voice": "ElevenLabs (a voice-over, if approved)",
               "youtube": "YouTube (finding the audience)"}
DIGITAL_LINES = {"courses": 3, "factory": 2, "clips": 1, "creators": 1, "influencers": 1,
                 "ecommerce": 1, "community": 1, "marketing": 1}
TEXT_CHANNEL = "facebook"  # Upload-Post posts text here; Instagram needs an image or video


def _live(cids) -> dict:
    from . import connections as C

    return {c: not C.missing(C.BY_ID[c]) for c in cids if c in C.BY_ID}


# --- Track B: pick the idea -------------------------------------------------------------

def score_idea(o, live: dict) -> dict | None:
    """One sourced idea scored the Track B way (ADR-126): reasons, blockers and a fit
    number. None when it can't be tested for a sale (no cited source, or real estate)."""
    sources = [s for s in (o.sources or []) if isinstance(s, dict) and s.get("url")]
    if not sources or o.category == "realestate":
        return None  # only sourced ideas that can be sold
    sc = o.scores or {}
    plan = sc.get("plan") or {}
    steps = plan.get("steps") or []
    econ = o.economics or {}
    price = econ.get("price_usd")
    budget = plan.get("budget_usd")
    why, blockers, points = [], [], 0.0
    d = DIGITAL_LINES.get(o.category or "", 0)
    points += d
    if d >= 2:
        why.append(f"a digital product ({o.category}): nothing to ship, sells through a "
                   "checkout")
    elif d:
        why.append(f"can be sold as a simple digital offer ({o.category})")
    else:
        blockers.append(f"{o.category or 'this line'} isn't a digital product or simple "
                        "offer")
    if isinstance(price, int | float) and price > 0:
        points += 2
        why.append(f"a price to sell at: ${price:g} (from its economics)")
    else:
        blockers.append("no price in its economics yet")
    if budget is None or (isinstance(budget, int | float) and budget <= CAP_CENTS / 100):
        points += 1
        why.append(f"fits the $20 cap (plan budget ${budget or 0:g})")
    else:
        points += 0.25
        why.append(f"its plan asks ${budget:g}; the test caps it at $20")
    if any(s.get("kind") == "ad_draft" for s in steps):
        why.append("its ad steps are left out (no ad spend in this test)")
    else:
        points += 0.5
    ready = [h for h in HANDS if live.get(h)]
    points += 3 * len(ready) / len(HANDS)
    missing = [HANDS[h] for h in HANDS if not live.get(h)]
    if missing:
        blockers.append("not LIVE yet: " + ", ".join(missing))
    else:
        why.append("every hand it needs is LIVE: " + ", ".join(HANDS.values()))
    p = float(sc.get("probability") or 0)
    points += 2 * p + min(len(sources), 3) / 3
    why.append(f"{len(sources)} cited source(s), Jackson's odds {round(p * 100)}%")
    return {"id": str(o.id), "title": o.title, "line": o.category,
            "summary": (o.summary or "")[:400], "price_usd": price,
            "plan_budget_usd": budget, "probability": p,
            "sources": sources[:3], "fit": round(points, 2), "why": why,
            "blockers": blockers}


def ordered(items: list[dict]) -> list[dict]:
    """An idea with a blocker ranks below every idea without one; then by fit."""
    return sorted(items, key=lambda x: (len(x["blockers"]) > 0, -x["fit"]))


def rank(db, tenant_id) -> dict:
    """The sourced ideas, best suited first, each with the reasons and any blockers."""
    from .models import Business, Opportunity

    live = _live([*HANDS, *EXTRA_HANDS])
    rows = db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"),
        Opportunity.status.not_in(("rejected",)))
        .order_by(Opportunity.score.desc()).limit(50)).all()
    stopped = set(db.scalars(select(Business.source_id).where(  # ADR-153
        Business.tenant_id == tenant_id, Business.source_system == "reality_test",
        Business.status == "stopped")))
    out = ordered([x for x in (score_idea(o, live) for o in rows if str(o.id) not in stopped)
                   if x])
    pick = out[0] if out else None
    return {"considered": len(out), "top3": out[:3], "pick": pick,
            "hands": [{"id": h, "name": n, "live": bool(live.get(h))}
                      for h, n in {**HANDS, **EXTRA_HANDS}.items()],
            "how": HOW}


HOW = ("Scored on: a digital product or simple offer, a price to sell at, fits the $20 cap, "
       "no ad spend, the hands it needs are LIVE, cited sources and Jackson's odds. An idea "
       "with a blocker ranks below every idea without one.")


# --- the drafts --------------------------------------------------------------------------

COPY_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"}, "subhead": {"type": "string"},
        "bullets": {"type": "array", "items": {"type": "string"}},
        "offer": {"type": "string"},
        "posts": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "subhead", "bullets", "offer", "posts"],
    "additionalProperties": False,
}
RULES = """You write launch copy for a small digital product. Use only the facts given.
No income claims, guarantees, ratings, review counts, "best", medical or financial-results
claims, no fake scarcity, no invented features. Plain and specific. Each post is a short
social post (under 400 characters) that says what it is and who it is for, and ends with
the exact checkout text given."""


def _esc(s) -> str:
    import html

    return html.escape(str(s or ""), quote=True)


def landing_html(title: str, copy: dict, price, checkout: str | None, mock: bool) -> str:
    bullets = "".join(f"<li>{_esc(b)}</li>" for b in (copy.get("bullets") or [])[:6])
    buy = (f'<a class="buy" href="{_esc(checkout)}">Buy now{f" · ${price:g}" if price else ""}</a>'
           if checkout else
           '<p class="buy placeholder">CHECKOUT: PLACEHOLDER. The buy button goes live when '
           'Steady publishes the Shopify product.</p>')
    banner = ('<p class="banner">PREVIEW (draft, unpublished)' +
              (' · MOCK copy: connect Claude to write it' if mock else '') + '</p>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{_esc(title)}</title>
<style>body{{margin:0;font:17px/1.5 system-ui,sans-serif;background:#0b1220;color:#e8eef8}}
main{{max-width:680px;margin:0 auto;padding:32px 20px}}h1{{font-size:2rem;line-height:1.2}}
.banner{{background:#ffd24a;color:#1a1300;padding:8px 12px;border-radius:8px;font-weight:700}}
.buy{{display:inline-block;margin-top:16px;padding:14px 22px;border-radius:12px;background:#38e8ff;
color:#04121c;font-weight:800;text-decoration:none}}.placeholder{{background:#2a1015;color:#ffd0d4;
border:2px dashed #ff8b8b}}li{{margin:6px 0}}</style></head><body><main>
{banner}<h1>{_esc(copy.get("headline") or title)}</h1><p>{_esc(copy.get("subhead"))}</p>
<ul>{bullets}</ul><p><b>{_esc(copy.get("offer"))}</b></p>{buy}
</main></body></html>"""


def plan_text(pick: dict, price, preview: str | None, product: dict | None,
              channel: str) -> str:
    p = f"${price:g}" if isinstance(price, int | float) else "no price yet"
    shop = (product or {}).get("admin_url") or "waiting for your approval to create the draft"
    prev = preview or "not made yet"
    return f"""# Reality test, Track B: {pick['title']}

**What:** {pick.get('summary') or pick['title']}
**Line:** {pick.get('line')} · **Price:** {p} · **Cap:** $20 in total, no ad spend.

## Why this one
{chr(10).join('- ' + w for w in pick['why'])}

## What's ready (all drafts, nothing public)
- Shopify DRAFT product: {shop}
- Landing page preview (Netlify draft deploy, unlisted, not the live site): {prev}
- 3 post drafts ({channel}), each waiting for your Post press
- This plan

## Checkout path
Post → landing page → Buy button → the Shopify product's checkout. Until you publish the
Shopify product, the Buy button is a marked PLACEHOLDER and nobody can pay.

## What you press, in order
1. Approve the Shopify draft product (if it is still waiting) and check it in Shopify.
2. Publish the product (its own approval) so checkout works.
3. Publish the landing page (its own approval), then press Post on each post.

## How we'll know it worked
{GOAL}: a paid Shopify order for this product, read from Shopify itself. Leads and sales
on the Home card count only verified events.

## Stop rule
{STOP}
"""


def prepare_handler(ctx):
    """Track B: copy, the landing page preview, 3 post drafts and the plan. The Shopify
    draft product is its own task (it waits for Steady's approval at autonomy 1)."""
    from .connectors import hosting
    from .connectors.claims import check_claims
    from .content import review
    from .models import Artifact, ContentItem, Opportunity, RunEvent
    from .models_ai import ModelRequest
    from .policy import Action, Category
    from .worker import TaskResult

    oid = uuid.UUID(str((ctx.input or {})["opportunity_id"]))
    with ctx.db_session() as db:
        o = db.get(Opportunity, oid)
        if o is None or o.tenant_id != ctx.tenant_id:
            raise NonRetryableError("idea not found")
        pick = next((x for x in rank(db, ctx.tenant_id)["top3"] if x["id"] == str(oid)),
                    None) or {"id": str(oid), "title": o.title, "line": o.category,
                              "summary": o.summary, "why": ["picked earlier"]}
        price = (o.economics or {}).get("price_usd")
        idea_test = dict((o.scores or {}).get("test") or {})  # ADR-146
        db.rollback()
    resp = ctx.call_model("standard", ModelRequest(
        system=RULES, effort="low", max_tokens=3000, json_schema=COPY_SCHEMA,
        user=json.dumps({"product": pick["title"], "summary": pick.get("summary"),
                         "price_usd": price, "posts_wanted": 3,
                         "checkout_text": "Link in the page."})))
    mock = resp.mode == "mock"
    copy = json.loads(resp.text)
    if mock:
        copy = {"headline": f"[MOCK] {pick['title']}", "subhead": "[MOCK] placeholder copy",
                "bullets": ["[MOCK] connect ANTHROPIC_API_KEY so Jackson writes this"],
                "offer": "[MOCK]", "posts": [f"[MOCK] post {i + 1}: {pick['title']}"
                                             for i in range(3)]}
    problems = check_claims(" ".join([copy["headline"], copy["subhead"], copy["offer"],
                                      *copy["bullets"], *copy["posts"]]))
    if problems:
        raise NonRetryableError("QA rejected the copy: " + "; ".join(problems))
    # an unpublished preview: a Netlify DRAFT deploy (unlisted URL, the live site is untouched)
    ctx.authorize(Action(Category.DRAFT, f"Netlify draft preview for {pick['title']}",
                         channel="site_preview"))
    files = {"index.html": landing_html(pick["title"], copy, price, None, mock)}
    h = hosting.host()
    prev = h.preview(hosting.site_name(f"rt-{str(oid)[:8]}"), files)
    made = []
    # ADR-147: the 3 posts get a hook, one call to action, an A/B variant and the real
    # checkout link when the business already has one (else the marked PLACEHOLDER)
    from . import copywriting as W

    with ctx.db_session() as db:
        link = (checkout_link(db, ctx.tenant_id, ctx.business_id) if ctx.business_id
                else None) or PLACEHOLDER
        db.rollback()
    test = idea_test if not mock else {}
    if mock:
        made_posts = [{"a": {"text": f"{t}\n\n{link}"}, "b": None}
                      for t in (copy["posts"] or [])[:3]]
    else:
        r2 = ctx.call_model("standard", ModelRequest(
            system=W.RULES, effort="low", max_tokens=3000, json_schema=W.POST_SCHEMA,
            user=json.dumps({"product": pick["title"], "summary": pick.get("summary"),
                             "offer": test.get("offer") or copy.get("offer"),
                             "price_usd": price, "posts_wanted": 3})))
        made_posts = W.posts(json.loads(r2.text).get("posts") or [], link) \
            if r2.mode == "live" else []
        if not made_posts:  # the first call's posts still stand, with the link added
            made_posts = [{"a": {"text": f"{t}\n\n{link}"}, "b": None}
                          for t in (copy["posts"] or [])[:3]]
        bad = check_claims(" ".join(v["text"] for p in made_posts
                                    for v in (p["a"], p.get("b")) if v))
        if bad:
            raise NonRetryableError("QA rejected the posts: " + "; ".join(bad))
    with ctx.db_session() as db:
        for post in made_posts[:3]:
            item = {"channel": TEXT_CHANNEL, "title": f"{pick['title']}"[:300],
                    "body": post["a"]["text"], "hashtags": [], "sponsored": False,
                    "assets": []}
            rv = review(item, None)
            ab = (W.ab_record(post, link, PLACEHOLDER, [w for w in pick["title"].lower()
                                                        .split() if len(w) > 3][:3], price)
                  if post.get("b") else None)
            c = ContentItem(tenant_id=ctx.tenant_id, business_id=ctx.business_id,
                            run_id=ctx.run_id, kind="post", ab=ab,
                            status="in_review" if rv["passed"] else "draft", review=rv, **item)
            db.add(c)
            db.flush()
            made.append(str(c.id))
        text = plan_text(pick, price, prev["url"], None, TEXT_CHANNEL)
        key, sha, size = ctx.artifacts.put(ctx.tenant_id, text.encode())
        art = Artifact(tenant_id=ctx.tenant_id, run_id=ctx.run_id, task_id=ctx.task_id,
                       kind="report", content_type="text/markdown", size_bytes=size,
                       sha256=sha, storage_key=key, meta={"type": "reality_plan"})
        db.add(art)
        db.flush()
        db.add(RunEvent(tenant_id=ctx.tenant_id, run_id=ctx.run_id, type="reality.prepared",
                        data={"opportunity_id": str(oid), "title": pick["title"],
                              "preview_url": prev["url"], "preview_backend": prev["backend"],
                              "content_ids": made, "plan_artifact_id": str(art.id),
                              "plan": text, "copy_mode": resp.mode, "price_usd": price}))
        db.commit()
    return TaskResult({"opportunity_id": str(oid), "preview_url": prev["url"],
                       "posts": made, "plan_artifact_id": str(art.id), "mock": mock,
                       "summary": f"Reality test drafts ready for {pick['title']}: preview, "
                                  "3 posts, plan (nothing public)"},
                      follow_ups=[("reality_shopify", "Shopify DRAFT product for the test",
                                   {"opportunity_id": str(oid)},
                                   {"tool_scope": ["shopify.drafts"]})])


def shopify_handler(ctx):
    """Track B: the product as a Shopify DRAFT (never published from here)."""
    from .models import Opportunity
    from .worker import TaskResult

    oid = uuid.UUID(str((ctx.input or {})["opportunity_id"]))
    with ctx.db_session() as db:
        o = db.get(Opportunity, oid)
        title, summary = o.title, o.summary or ""
        price = (o.economics or {}).get("price_usd")
        db.rollback()
    if not isinstance(price, int | float) or price <= 0:
        raise NonRetryableError("the idea has no price: set one before the Shopify draft")
    d = ctx.shopify().create_draft(
        _action_desc=f"Create a Shopify DRAFT product for the reality test: {title} "
                     f"(${price:g}). It stays a draft: nobody can buy it until you publish it.",
        title=title[:255], price=price, product_type="Digital product",
        description_html=f"<p>{_esc(summary[:1500])}</p>", tags=["jackson-reality-test"],
        opportunity_id=str(oid))
    return TaskResult({**d, "summary": f"Shopify DRAFT product ready: {title}"})


def whop_checkout(db, tenant_id, business_id) -> dict:
    """ADR-127: the real checkout for a business on Whop: a visible plan of its Whop product
    with a purchase link, read from the Whop API. The cheapest paid one when there are
    several. Never invented: {"error": why} when there is none."""
    from .connectors import whop as W
    from .whop_sync import _id, product_map

    if not W.configured():
        return {"error": "Whop isn't connected (WHOP_API_KEY)"}
    try:
        api = W.client()
        pmap = product_map(db, tenant_id, list(api.products()))
        mine = {pid for pid, bid in pmap.items() if bid == business_id}
        if not mine:
            return {"error": "no Whop product is named like this business"}
        plans = []
        for p in api.plans():
            url = str(p.get("purchase_url") or "")
            if (_id(p, "product") in mine and url.startswith("https://")
                    and str(p.get("visibility") or "visible") == "visible"):
                plans.append(p)
    except NonRetryableError as e:
        return {"error": str(e)}
    except Exception as e:  # noqa: BLE001 - a timeout or 5xx: say so, never crash the caller
        return {"error": f"Whop didn't answer ({type(e).__name__}); try Re-check later"}
    if not plans:
        return {"error": "Whop lists no visible plan with a purchase link for it"}

    def price(p):
        v = p.get("initial_price")
        return float(v) if isinstance(v, int | float) and v > 0 else float("inf")
    best = sorted(plans, key=price)[0]
    return {"url": best["purchase_url"], "plan_id": best.get("id"),
            "price": best.get("initial_price"), "currency": best.get("currency"),
            "source": "Whop plans API"}


NO_PRODUCT = ("No Whop product for Steady Trades University yet: create the product and a plan "
              "in Whop first, then press Re-check")
NO_PLAN = ("No plan for Steady Trades University in Whop yet: create the plan in Whop first "
           "(visible, with a price), then press Re-check")


def plain_checkout_error(err: str) -> str:
    """What a checkout lookup problem means, in plain words (never a raw API error alone)."""
    if "no Whop product" in err:
        return NO_PRODUCT
    if "no visible plan" in err:
        return NO_PLAN
    if "isn't connected" in err:
        return "Whop isn't connected: set WHOP_API_KEY in Railway"
    if err.startswith("Whop didn't answer"):
        return err
    return f"Whop answered: {err.removeprefix('Whop refused the ')}"


def _doc(db, tenant_id, bid, title):
    from .models import KnowledgeDoc

    return db.scalar(select(KnowledgeDoc).where(
        KnowledgeDoc.tenant_id == tenant_id, KnowledgeDoc.business_id == bid,
        KnowledgeDoc.folder == "offer", KnowledgeDoc.title == title))


def apply_checkout(db, tenant_id, bid, url: str) -> int:
    """Put a real checkout link into the business's unposted drafts (in place of the
    PLACEHOLDER); each edited draft is reviewed again. Returns how many changed."""
    from .content import review
    from .models import ContentItem

    n = 0
    for c in db.scalars(select(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == bid,
            ContentItem.status.in_(("draft", "in_review", "approved")))):
        if PLACEHOLDER in (c.body or ""):
            from .copywriting import relink

            c.body = c.body.replace(PLACEHOLDER, url)
            c.ab = relink(c.ab, PLACEHOLDER, url, PLACEHOLDER)  # ADR-147: version B too
            rv = review({"channel": c.channel, "title": c.title, "body": c.body,
                         "hashtags": c.hashtags, "sponsored": c.sponsored,
                         "assets": c.assets}, None)
            c.review, c.approved_by, c.approved_at = rv, None, None
            c.status = "in_review" if rv["passed"] else "draft"
            n += 1
    return n


def refresh_checkout(db, tenant_id, user_id=None) -> dict:
    """ADR-133: read STU's checkout from Whop now. A link Steady set himself always wins;
    otherwise Whop's real plan link is saved and put into the drafts. The outcome (link or
    plain-words reason, and when) is kept for the card."""
    import json as _json

    from .models import KnowledgeDoc
    from .payments import NAMES, sells_on

    s = stu(db, tenant_id)
    if s is None:
        return {"ok": False, "note": f"{STU} isn't set up as a company"}
    where = sells_on(s)[0]
    if where != "whop":  # ADR-141: Steady said STU sells somewhere else
        return {"ok": False, "note": f"{STU} is set to sell on {NAMES.get(where, 'nothing yet')}"
                                     ", not Whop: change it on Connections → Payments"}
    found = whop_checkout(db, tenant_id, s.id)
    now = datetime.now(UTC).isoformat()
    out = {"at": now, **({"url": found["url"], "plan_id": found.get("plan_id"),
                          "price": found.get("price"), "currency": found.get("currency")}
                         if found.get("url") else {"note": plain_checkout_error(found["error"])})}
    check = _doc(db, tenant_id, s.id, "Whop checkout check")
    if check is None:
        check = KnowledgeDoc(tenant_id=tenant_id, business_id=s.id, folder="offer",
                             title="Whop checkout check", body="", written_by="jackson",
                             updated_by=user_id)
        db.add(check)
    check.body = _json.dumps(out)
    changed = 0
    link = _doc(db, tenant_id, s.id, "Checkout link")
    if found.get("url") and (link is None or link.written_by == "whop"):
        if link is None:
            link = KnowledgeDoc(tenant_id=tenant_id, business_id=s.id, folder="offer",
                                title="Checkout link", body=found["url"], written_by="whop",
                                updated_by=user_id)
            db.add(link)
        else:
            link.body = found["url"]
        changed = apply_checkout(db, tenant_id, s.id, found["url"])
    return {"ok": bool(found.get("url")), "drafts_updated": changed, **out}


def last_check(db, tenant_id, bid) -> dict:
    import json as _json

    d = _doc(db, tenant_id, bid, "Whop checkout check")
    try:
        return _json.loads(d.body) if d is not None and d.body else {}
    except ValueError:
        return {}


def stu_week_handler(ctx):
    """Track A: a week of STU posts (one a day), each ending with the marked checkout
    placeholder, waiting for Post. Nothing is posted here."""
    from .connectors.claims import check_claims
    from .content import review
    from .models import Business, ContentItem, RunEvent
    from .models_ai import ModelRequest
    from .worker import TaskResult

    with ctx.db_session() as db:
        b = db.get(Business, ctx.business_id) if ctx.business_id else None
        if b is None:
            raise NonRetryableError(f"{STU} isn't set up as a company")
        about = b.description or ""
        from .payments import checkout_for  # ADR-141: where STU sells decides the link
        c = checkout_for(db, ctx.tenant_id, b, live=True)
        checkout = ({k: c[k] for k in ("url", "plan_id", "price", "currency", "source")
                     if c.get(k) is not None} if c.get("url") else {"note": c.get("error")})
        db.rollback()
    link = checkout.get("url") or PLACEHOLDER
    price = checkout.get("price")
    # ADR-147: hook, body, one call to action, the real link (added by code), A and B
    from . import copywriting as W
    from . import house_rules as H

    resp = ctx.call_model("standard", ModelRequest(
        system=W.RULES + "\n" + H.VOICE, effort="low", max_tokens=6000,
        json_schema=W.POST_SCHEMA,
        user=json.dumps({"business": STU, "what_it_is": H.STU_WHAT, "about": about,
                         "audience": H.STU_AUDIENCE, "posts_wanted": 7,
                         "posts_are": "one a day for a week, each a different useful lesson "
                                      "(read price action, plan an entry or exit, size the "
                                      "risk, stick to the plan, review on replay), then the "
                                      "invitation to join. Education only.",
                         "offer": f"{STU} ({H.STU_OFFER})",
                         "price_usd": price})))
    if resp.mode == "mock":
        made_posts = [{"a": {"angle": "MOCK", "hook": "[MOCK]", "body": "",
                             "text": f"[MOCK] {STU} post for day {i + 1}: connect "
                                     f"ANTHROPIC_API_KEY so Jackson writes it\n\n{link}"
                                     f"\n\n{H.DISCLAIMER}"},
                       "b": None, "cta": ""} for i in range(7)]
    else:
        made_posts = W.posts(json.loads(resp.text).get("posts") or [], link, H.DISCLAIMER)
    problems = check_claims(" ".join(v["text"] for p in made_posts
                                     for v in (p["a"], p.get("b")) if v))
    if problems:
        raise NonRetryableError("QA rejected the posts: " + "; ".join(problems))
    start = datetime.now(UTC).date() + timedelta(days=1)
    made = []
    with ctx.db_session() as db:
        for i, post in enumerate(made_posts[:7]):
            day = start + timedelta(days=i)
            item = {"channel": TEXT_CHANNEL, "title": f"{STU}: {day:%a %b %d}"[:300],
                    "body": post["a"]["text"], "hashtags": [], "sponsored": False,
                    "assets": []}
            rv = review(item, None)
            c = ContentItem(tenant_id=ctx.tenant_id, business_id=ctx.business_id,
                            run_id=ctx.run_id, kind="post",
                            ab=None if resp.mode == "mock" else W.ab_record(
                                post, link, PLACEHOLDER, ["trade", STU.lower()], price),
                            status="in_review" if rv["passed"] else "draft", review=rv, **item)
            db.add(c)
            db.flush()
            made.append(str(c.id))
        db.add(RunEvent(tenant_id=ctx.tenant_id, run_id=ctx.run_id, type="reality.stu_week",
                        data={"content_ids": made, "mode": resp.mode, "checkout": checkout}))
        db.commit()
    return TaskResult({"posts": made, "mock": resp.mode == "mock",
                       "summary": f"{len(made)} {STU} post drafts for the week (not posted)"})


# --- starting it -------------------------------------------------------------------------

def stu(db, tenant_id):
    from .models import Business

    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == STU.lower(),
                                            Business.status == "active"))


def track_b_business(db, tenant_id):
    from .models import Business

    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            Business.source_system == "reality_test")
                     .order_by(Business.created_at.desc()).limit(1))


def start(db, tenant_id, user_id) -> list[str]:
    """Queue what isn't done yet (idempotent). Drafts only; nothing public."""
    from .models import Business, WorkflowRun
    from .runs import create_run

    done = []
    s = stu(db, tenant_id)
    if s is not None:
        done += rewrite_stu(db, tenant_id, user_id, s)
    if s is not None and db.scalar(select(WorkflowRun.id).where(
            WorkflowRun.tenant_id == tenant_id,
            WorkflowRun.idempotency_key == f"reality-a-{s.id}")) is None:
        create_run(db, tenant_id, user_id, {
            "type": "EXECUTE", "objective": f"Reality test A: a week of {STU} post drafts",
            "idempotency_key": f"reality-a-{s.id}", "business_id": s.id},
            first_task={"kind": "reality_stu_week", "title": f"Draft a week of {STU} posts",
                        "tool_scope": [], "input": {"rules": 160}})  # ADR-160 rules
        done.append("Track A: a week of STU post drafts queued")
    b = track_b_business(db, tenant_id)
    if b is not None and b.status == "stopped":  # ADR-153: the stop rule: next idea
        b = None
    if b is None:
        r = rank(db, tenant_id)
        pick = r["pick"]
        if pick is None:
            done.append("Track B: no sourced idea to pick yet (run a scan)")
            return done
        b = Business(tenant_id=tenant_id, name=pick["title"][:200], kind="digital_product",
                     description=pick["summary"], line=pick["line"]
                     if pick["line"] in DIGITAL_LINES else None, autonomy_level=1,
                     source_system="reality_test", source_id=pick["id"])
        db.add(b)
        db.flush()
        done.append(f"Track B: picked '{pick['title']}'")
    if db.scalar(select(WorkflowRun.id).where(
            WorkflowRun.tenant_id == tenant_id,
            WorkflowRun.idempotency_key == f"reality-b-{b.source_id}")) is None:
        create_run(db, tenant_id, user_id, {
            "type": "EXECUTE", "objective": f"Reality test B: drafts for {b.name}",
            "idempotency_key": f"reality-b-{b.source_id}", "business_id": b.id},
            first_task={"kind": "reality_prepare", "title": f"Prepare the drafts for {b.name}",
                        "tool_scope": [], "input": {"opportunity_id": b.source_id}})
        done.append("Track B: drafts queued (preview, 3 posts, plan, Shopify draft)")
    return done


WRONG_AUDIENCE = ("held: written before ADR-160 for the wrong audience (construction "
                  "trades, not stock trading). The rewrite is in the new drafts.")


def rewrite_stu(db, tenant_id, user_id, s) -> list[str]:
    """ADR-160, once: the first Track A week was written for tradespeople. Its unposted
    drafts are held (nothing was posted) and a new week is drafted with the right audience,
    Steady's voice and the risk line. Drafts only; Steady still presses Post."""
    from .models import ContentItem, WorkflowRun
    from .runs import create_run

    old = db.scalar(select(WorkflowRun.id).where(
        WorkflowRun.tenant_id == tenant_id, WorkflowRun.idempotency_key == f"reality-a-{s.id}"))
    key = f"reality-a160-{s.id}"
    if old is None or db.scalar(select(WorkflowRun.id).where(
            WorkflowRun.tenant_id == tenant_id, WorkflowRun.idempotency_key == key)):
        return []
    from .models import Task

    if db.scalar(select(Task.id).where(  # written with these rules already: nothing to redo
            Task.run_id == old, Task.kind == "reality_stu_week",
            Task.input["rules"].as_integer() >= 160)):
        return []
    held = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.run_id == old,
        ContentItem.status.in_(("draft", "in_review", "approved", "scheduled")))).all()
    for c in held:
        c.status = "draft"
        c.review = {**(c.review or {}), "held": WRONG_AUDIENCE}
    create_run(db, tenant_id, user_id, {
        "type": "EXECUTE", "objective": f"Reality test A: {STU} drafts rewritten (ADR-160)",
        "idempotency_key": key, "business_id": s.id},
        first_task={"kind": "reality_stu_week", "title": f"Redraft a week of {STU} posts",
                    "tool_scope": [], "input": {"rewrite": True, "rules": 160}})
    return [f"Track A: {len(held)} old drafts held (wrong audience); a new week is queued"]


def ensure(session, tenant_id, user_id, env=os.environ) -> list[str]:
    """On deploy: start the Reality Test once (REALITY_TEST=0 turns it off)."""
    from .db import bind_tenant

    if env.get("REALITY_TEST", "1") == "0":
        return []
    bind_tenant(session, tenant_id)
    out = start(session, tenant_id, user_id)
    if track_b_business(session, tenant_id) is not None:
        out += ensure_sales(session, tenant_id, user_id)
    if stu(session, tenant_id) is not None and os.environ.get("WHOP_API_KEY"):
        r = refresh_checkout(session, tenant_id, user_id)  # ADR-133: never a stale answer
        out.append("Track A checkout: " + (r.get("url") or r.get("note") or "checked"))
    session.commit()
    return out


# --- the scoreboard ----------------------------------------------------------------------

def _money_out_parts(db, tenant_id, bid) -> tuple[int, int]:
    """(spend cents, live AI cents) for this business's runs."""
    from .models import LedgerEntry, ModelUsage, WorkflowRun

    runs = select(WorkflowRun.id).where(WorkflowRun.tenant_id == tenant_id,
                                        WorkflowRun.business_id == bid)
    spend = int(db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount_cents), 0)).where(
        LedgerEntry.tenant_id == tenant_id, LedgerEntry.kind == "commit",
        LedgerEntry.run_id.in_(runs))) or 0)
    micros = int(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
        ModelUsage.tenant_id == tenant_id, ModelUsage.mode == "live",
        ModelUsage.run_id.in_(runs))) or 0)
    return spend, round(micros / 10_000)


def _money_out(db, tenant_id, bid) -> int:
    """Real money out for this business: committed spend plus live model cost (cents)."""
    spend, ai = _money_out_parts(db, tenant_id, bid)
    return spend + ai


def _money_in(db, tenant_id, bid, since=None, before=None) -> tuple[int, int]:
    """(verified sales, cents in) from webhook/API-verified revenue rows (never manual),
    recorded after `since` (the test's start) or before `before` (history)."""
    from .models import RevenueEntry

    def q(kind):
        w = [RevenueEntry.tenant_id == tenant_id, RevenueEntry.business_id == bid,
             RevenueEntry.kind == kind,
             RevenueEntry.source.in_(("whop", "shopify", "stripe")),
             RevenueEntry.reference != ""]
        if since is not None:
            w.append(RevenueEntry.created_at >= since)
        if before is not None:
            w.append(RevenueEntry.created_at < before)
        return db.execute(select(func.count(), func.coalesce(func.sum(
            RevenueEntry.amount_cents), 0)).where(*w)).one()
    n, cents = q("actual")
    _, refunds = q("refund")
    return int(n), int(cents) - int(refunds)


def _leads(db, tenant_id, bid) -> int:
    """Verified leads only: inbound contacts with a source reference."""
    from .models import Contact

    return int(db.scalar(select(func.count()).select_from(Contact).where(
        Contact.tenant_id == tenant_id, Contact.business_id == bid,
        Contact.source_type == "inbound", Contact.source_ref != "")) or 0)


def _posts(db, tenant_id, bid) -> dict:
    from .connectors import social
    from .posts import summary

    return summary(db, tenant_id, social.configured(), business_id=bid)["total"]


def checkout_link(db, tenant_id, bid) -> str | None:
    from .models import KnowledgeDoc

    return db.scalar(select(KnowledgeDoc.body).where(
        KnowledgeDoc.tenant_id == tenant_id, KnowledgeDoc.business_id == bid,
        KnowledgeDoc.folder == "offer", KnowledgeDoc.title == "Checkout link")) or None


def whop_webhook_state(db, tenant_id) -> dict:
    """The first-run step for selling on Whop: WHOP_WEBHOOK_SECRET set and one verified call
    (the "Send a test event" button counts) so the first real sale shows within seconds."""
    from .models import WebhookReceipt

    secret = bool(os.environ.get("WHOP_WEBHOOK_SECRET"))
    ok = db.scalar(select(func.max(WebhookReceipt.received_at)).where(
        WebhookReceipt.tenant_id == tenant_id, WebhookReceipt.source == "whop",
        WebhookReceipt.signature_ok.is_(True)))
    if not secret:
        note = ("Step 1: in Whop, add a webhook to this app's Whop URL (Connections shows it), "
                "copy its secret, and set WHOP_WEBHOOK_SECRET in Railway. Then press "
                "\"Send a test event\" under Live data.")
    elif ok is None:
        note = ("WHOP_WEBHOOK_SECRET is set. Press \"Send a test event\" under Live data to "
                "prove it works.")
    else:
        note = f"verified call received {ok:%b %d %H:%M} UTC"
    return {"secret_set": secret, "verified": bool(secret and ok is not None), "note": note}


def board(db, tenant_id) -> dict:
    """Both tracks for the Home card: steps done, posted, leads, real sales, $ in, $ out."""
    from .models import RunEvent, ShopProduct, Task, WorkflowRun

    def track(bid, steps, since=None):
        p = _posts(db, tenant_id, bid) if bid else {"posted": 0, "drafts": 0,
                                                     "approved_not_posted": 0}
        sales, cents_in = _money_in(db, tenant_id, bid, since) if bid else (0, 0)
        spend, ai = _money_out_parts(db, tenant_id, bid) if bid else (0, 0)
        return {"steps": steps, "done": sum(1 for s in steps if s["done"]),
                "cents_out_spend": spend, "cents_out_ai": ai,
                "out_note": (f"Real $ out is what was really paid: ${ai / 100:.2f} for Claude "
                             f"writing this track's drafts (live AI cost) + ${spend / 100:.2f} "
                             "spent on tools or ads" + (" (none yet)" if not spend else "")),
                "posted": p["posted"], "drafts": p["drafts"] + p["approved_not_posted"],
                "leads": _leads(db, tenant_id, bid) if bid else 0,
                "sales": sales, "cents_in": cents_in,
                "cents_out": _money_out(db, tenant_id, bid) if bid else 0}

    s = stu(db, tenant_id)
    a = None
    if s is not None:
        start_at = db.scalar(select(WorkflowRun.created_at).where(
            WorkflowRun.tenant_id == tenant_id, WorkflowRun.idempotency_key == f"reality-a-{s.id}"))
        week = db.scalar(select(RunEvent.data).where(
            RunEvent.tenant_id == tenant_id, RunEvent.type == "reality.stu_week",
            RunEvent.run_id.in_(select(WorkflowRun.id).where(
                WorkflowRun.business_id == s.id))).order_by(RunEvent.created_at.desc())
            .limit(1))
        check = last_check(db, tenant_id, s.id)
        found = check or (week or {}).get("checkout") or {}
        link = checkout_link(db, tenant_id, s.id) or found.get("url")
        doc = _doc(db, tenant_id, s.id, "Checkout link")
        t = track(s.id, [], since=start_at)
        hook = whop_webhook_state(db, tenant_id)
        t["steps"] = [
            {"key": "webhook", "label": "Whop webhook ready (first sale shows in seconds)",
             "done": hook["verified"], "note": hook["note"]},
            {"key": "posts", "label": "A week of posts drafted", "done": bool(week),
             "note": f"{len((week or {}).get('content_ids') or [])} drafts" if week else
             "queued"},
            {"key": "checkout", "label": "Real Whop checkout link in the posts",
             "done": bool(link),
             "note": link or (found.get("note") or (plain_checkout_error(found["error"])
                                                   if found.get("error") else
                                                   "not checked yet: press Re-check"))},
            {"key": "posted", "label": "First post really posted", "done": t["posted"] > 0},
            {"key": "lead", "label": "First verified lead", "done": t["leads"] > 0},
            {"key": "sale", "label": "First verified sale", "done": t["sales"] > 0}]
        t["done"] = sum(1 for x in t["steps"] if x["done"])
        a = {"name": STU, "business_id": str(s.id), "checkout_link": link,
             "checkout_source": ("set by Steady" if doc is not None and doc.written_by == "steady"
                                 else (found.get("source") or "Whop plans API") if link
                                 else None),
             "checkout_checked_at": check.get("at"), "webhook": hook, **t,
             "note": "STU is starting to sell on Whop now: no sales before the test. Sales and "
                     "$ in count verified Whop/Shopify/Stripe rows since the test started; "
                     "leads count only inbound sources."}
    b = track_b_business(db, tenant_id)
    bt = None
    if b is not None:
        prep = db.scalar(select(RunEvent.data).where(
            RunEvent.tenant_id == tenant_id, RunEvent.type == "reality.prepared",
            RunEvent.data["opportunity_id"].as_string() == b.source_id)
            .order_by(RunEvent.created_at.desc()).limit(1)) or {}
        prod = db.scalar(select(ShopProduct).where(
            ShopProduct.tenant_id == tenant_id,
            ShopProduct.opportunity_id == uuid.UUID(b.source_id))
            .order_by(ShopProduct.created_at.desc()).limit(1))
        st = db.execute(select(Task.status, Task.error).where(
            Task.tenant_id == tenant_id, Task.kind == "reality_shopify",
            Task.run_id.in_(select(WorkflowRun.id).where(WorkflowRun.business_id == b.id)))
            .order_by(Task.created_at.desc()).limit(1)).first()
        shop_note = (prod.admin_url if prod else
                     f"couldn't create it: {st.error}" if st and st.status == "failed" else
                     "waiting for your approval in Approvals" if st and
                     st.status == "waiting_approval" else "queued")
        t = track(b.id, [])
        day = (datetime.now(UTC) - b.created_at).days + 1 if b.created_at else 1
        t["steps"] = [
            {"key": "pick", "label": "Idea picked", "done": True, "note": b.name},
            {"key": "preview", "label": "Landing page preview (unpublished)",
             "done": bool(prep.get("preview_url")), "note": prep.get("preview_url"),
             "mock": prep.get("preview_backend") == "mock"},
            {"key": "posts", "label": "3 posts drafted",
             "done": len(prep.get("content_ids") or []) >= 3},
            {"key": "plan", "label": "One-page plan + stop rule", "done": bool(prep.get("plan"))},
            {"key": "shopify", "label": "Shopify DRAFT product",
             "done": bool(prod and prod.verified),
             "note": shop_note},
            {"key": "published", "label": "You published the product (checkout live)",
             "done": bool(prod and prod.status == "ACTIVE")},
            {"key": "posted", "label": "First post really posted", "done": t["posted"] > 0},
            {"key": "sale", "label": "First real sale (read from Shopify's paid orders)",
             "done": t["sales"] > 0, "note": sales_check(db, tenant_id)["note"]}]
        t["done"] = sum(1 for x in t["steps"] if x["done"])
        over = t["cents_out"] >= CAP_CENTS
        bt = {"name": b.name, "business_id": str(b.id), "opportunity_id": b.source_id,
              "preview_url": prep.get("preview_url"), "plan": prep.get("plan"),
              "content_ids": prep.get("content_ids") or [],
              "day": min(day, DAYS), "days": DAYS, "cap_cents": CAP_CENTS, "goal": GOAL,
              "stop_rule": STOP,
              "stop_now": bool(t["sales"] == 0 and (day > DAYS or over)),
              "stopped": b.status == "stopped",
              "note": "Sales count only verified rows: Jackson reads the product's paid "
                      "orders from Shopify every hour (read only).", **t}
    return {"track_a": a, "track_b": bt}



# --- Track B's real sales, read from Shopify (ADR-134) ------------------------------------

SALES_EVERY = timedelta(hours=1)


def sales_handler(ctx):
    """Read-only: Shopify's paid orders for the Track B product. Each new paid order is one
    verified sale (a revenue row, kind actual, source shopify), recorded once, and lights up
    Home and the City. Repeats hourly. Nothing is changed in Shopify."""
    from sqlalchemy import select as _sel

    from .city import sale
    from .connectors.shopify import live_config
    from .models import Business, RevenueEntry, ShopProduct
    from .worker import TaskResult

    follow = [("reality_sales", "Check Track B's Shopify sales", {},
               {"next_attempt_at": datetime.now(UTC) + SALES_EVERY})]
    from .db import bind_tenant
    from .weekly_review import enforce

    with ctx.db_session() as db:  # ADR-153: the stop rule is enforced, not just shown
        bind_tenant(db, ctx.tenant_id)
        enforce(db, ctx.tenant_id)
        from .pivot import ensure as pivot  # ADR-158: day 8, no sale: a pivot proposal

        pivot(db, ctx.tenant_id, ctx.run_id)
        db.commit()
    with ctx.db_session() as db:
        b = db.scalar(_sel(Business).where(Business.tenant_id == ctx.tenant_id,
                                           Business.source_system == "reality_test")
                      .order_by(Business.created_at.desc()).limit(1))
        prod = db.scalar(_sel(ShopProduct).where(
            ShopProduct.tenant_id == ctx.tenant_id, ShopProduct.backend == "shopify",
            ShopProduct.opportunity_id == (uuid.UUID(b.source_id) if b else None))
            .order_by(ShopProduct.created_at.desc()).limit(1)) if b else None
        bid, since = (b.id, b.created_at) if b else (None, None)
        pid = prod.external_id if prod else None
        db.rollback()
    if bid is None or pid is None:
        return TaskResult({"checked": False, "note": "no Track B Shopify product yet",
                           "summary": "Track B sales: no Shopify product yet"},
                          follow_ups=follow)
    if live_config() is None:
        return TaskResult({"checked": False, "note": "Shopify isn't connected"},
                          follow_ups=follow)
    from .live_tiles import _shopify

    try:
        orders = _shopify().paid_orders_for(pid, since.isoformat())
    except NonRetryableError as e:  # e.g. no read_orders scope: said plainly on the card
        return TaskResult({"checked": False, "note": f"Shopify didn't share orders: {e}"[:300],
                           "summary": "Track B sales: Shopify orders not readable"},
                          follow_ups=follow)
    new = 0
    with ctx.db_session() as db:
        for o in orders:
            ref = f"shopify:{o['order_id']}:{pid}"[:300]
            if db.scalar(_sel(RevenueEntry.id).where(RevenueEntry.tenant_id == ctx.tenant_id,
                                                     RevenueEntry.reference == ref)):
                continue
            db.add(RevenueEntry(tenant_id=ctx.tenant_id, business_id=bid, kind="actual",
                                amount_cents=o["cents"], currency=o["currency"],
                                period=str(o["created_at"] or "")[:7] or
                                datetime.now(UTC).strftime("%Y-%m"),
                                source="shopify", reference=ref))
            sale(db, ctx.tenant_id, from_=("ceo", "steady"), payload={
                "amount_cents": o["cents"], "source": "shopify", "reference": ref,
                "business_id": str(bid)})
            new += 1
        db.commit()
    return TaskResult({"checked": True, "orders": len(orders), "new_sales": new,
                       "summary": f"Track B sales: {len(orders)} paid order(s) for the product, "
                                  f"{new} new"}, follow_ups=follow)


def ensure_sales(session, tenant_id, user_id) -> list[str]:
    """Queue the hourly read of Track B's Shopify sales (once)."""
    from .models import Task
    from .runs import create_run

    if session.scalar(select(Task.id).where(
            Task.tenant_id == tenant_id, Task.kind == "reality_sales",
            Task.status.in_(("queued", "running"))).limit(1)) is not None:
        return []
    create_run(session, tenant_id, user_id, {
        "type": "REPORT", "objective": "Reality test: read Track B's real Shopify sales (hourly)",
        "idempotency_key": f"reality-sales-{uuid.uuid4().hex}"},
        first_task={"kind": "reality_sales", "title": "Check Track B's Shopify sales",
                    "tool_scope": [], "input": {}})
    return ["Track B: hourly Shopify sales check queued (read only)"]


def sales_check(db, tenant_id) -> dict:
    """The latest sales check's outcome, for the card."""
    from .models import Task

    row = db.execute(select(Task.status, Task.output, Task.error, Task.finished_at).where(
        Task.tenant_id == tenant_id, Task.kind == "reality_sales",
        Task.status.in_(("succeeded", "failed"))).order_by(Task.finished_at.desc()).limit(1)
    ).first()
    if row is None:
        return {"note": "not checked yet"}
    o = row.output or {}
    note = (row.error or o.get("note") or
            f"{o.get('orders', 0)} paid order(s) read from Shopify")
    return {"at": row.finished_at.isoformat() if row.finished_at else None,
            "checked": bool(o.get("checked")), "note": note}


# --- ADR-140: ONE next action for Steady ------------------------------------------------

WHERE = {"reality": {"tab": "home", "anchor": "reality44", "label": "Reality Test card (Home)"},
         "posts": {"tab": "home", "anchor": "posts44", "label": "Posts (Home)"},
         "connections": {"tab": "more", "anchor": "cx-h", "label": "Connections (More)"},
         "livedata": {"tab": "more", "anchor": "wh", "label": "Whop webhook (More > Live data)"},
         "approvals": {"tab": "more", "anchor": "ap-h", "label": "Approvals (More)"},
         "safety": {"tab": "more", "anchor": "safety", "label": "Global Stop (More)"},
         "payments": {"tab": "more", "anchor": "pay-h", "label": "Payments (More)"},
         "ready": {"tab": "more", "anchor": "ready44", "label": "First-sale check (More)"}}
# ADR-142: the short name of each step on the first-sale self-check
LABELS = {"stop": "Global Stop is off", "start": "Reality Test started",
          "claude": "Claude connected (real writing, not MOCK)",
          "webhook_secret": "Whop webhook secret set", "webhook_test": "Whop test event received",
          "pay": "STU's way to get paid is set", "plan": "Real checkout link in STU's drafts",
          "drafts": "STU's week of posts drafted",
          "channel": "Post channel connected (Upload-Post + Facebook)",
          "post": "You approved and posted one (Post now)", "sale": "First real STU sale",
          "b_shopify": "Track B Shopify draft approved", "b_publish": "Track B product published",
          "b_post": "Track B post posted", "b_sale": "First real Track B sale"}


def _step(key, done, who, text, where=None, track=None, link=None, note=None) -> dict:
    """One step on the road to the first real sale. who: steady (only he can do it),
    jackson (Jackson is on it), wait (nothing to do but wait for a buyer)."""
    return {"key": key, "label": LABELS.get(key, key), "done": bool(done), "who": who,
            "text": text, "track": track, "where": WHERE.get(where) if where else None,
            "link": link, "note": note}


def first_sale_steps(db, tenant_id, b: dict | None = None) -> list[dict]:
    """Every step to the first real sale, in order, each done or not from real rows."""
    from .connectors import social
    from .models import Tenant

    b = b if b is not None else board(db, tenant_id)
    t = db.get(Tenant, tenant_id)
    out = [_step("stop", not (t and t.stopped_at), "steady",
                 "Global Stop is on, so nothing runs. Resume in the Console when you're ready.",
                 "safety")]
    a, tb = b.get("track_a"), b.get("track_b")
    if a is None and tb is None:
        out.append(_step("start", False, "steady",
                         "Press \"Start the reality test\" on Home so Jackson starts working "
                         "towards a first sale.", "reality"))
        return out
    posting = social.configured()
    out.append(_step("claude", _live(["models"]).get("models"), "steady",
                     "Set ANTHROPIC_API_KEY in Railway so Jackson writes real posts and plans "
                     "(without it every draft is a marked MOCK and must not be posted).",
                     "connections"))
    if a is not None:
        from .payments import NAMES, sells_on

        st = {s["key"]: s for s in a["steps"]}
        hook = a.get("webhook") or {}
        s_biz = stu(db, tenant_id)
        where_, guessed = sells_on(s_biz) if s_biz is not None else (None, True)
        out.append(_step("webhook_secret", hook.get("secret_set"), "steady",
                         "In Whop, add a webhook pointing at the Whop URL shown on Connections, "
                         "copy its secret, and paste it into Railway as WHOP_WEBHOOK_SECRET.",
                         "connections", "A"))
        out.append(_step("webhook_test", hook.get("verified"), "steady",
                         "Press \"Send a test event\" under Whop webhook to prove Whop reaches "
                         "Jackson (then the first sale shows within seconds).", "livedata", "A"))
        out.append(_step("pay", where_ in ("whop", "shopify"), "steady",
                         "Pick where STU sells under Payments (Whop or Shopify; Stripe isn't "
                         "built)." if where_ not in ("whop", "shopify") else
                         f"STU sells on {NAMES[where_]}"
                         + (" (Jackson's guess: change it under Payments if that's wrong)."
                            if guessed else "."), "payments", "A",
                         note=(f"{NAMES[where_]}" + (" (Jackson's guess)" if guessed else ""))
                         if where_ in NAMES else None))
        out.append(_step("plan", st.get("checkout", {}).get("done"), "steady",
                         "Create STU's plan in Whop (visible, with a price), then press "
                         "\"Re-check Whop\" on the Reality Test card." if where_ != "shopify"
                         else "Publish STU's Shopify product so its checkout link goes into "
                         "the drafts.", "reality", "A"))
        out.append(_step("drafts", st.get("posts", {}).get("done"), "jackson",
                         "Nothing for you: Jackson is drafting STU's week of posts.",
                         "posts", "A"))
        out.append(_step("channel", posting, "steady",
                         "Set UPLOADPOST_API_KEY and UPLOADPOST_USER in Railway and connect "
                         "Facebook inside Upload-Post, so an approved post really goes out.",
                         "connections", "A"))
        out.append(_step("post", a.get("posted", 0) > 0, "steady",
                         "Open Posts, read one STU draft and press \"Post now\" (that is your "
                         "approval).", "posts", "A"))
        out.append(_step("sale", a.get("sales", 0) > 0, "wait",
                         ("Nothing to do: the posts are out. The first Whop sale shows on "
                          "Home and in the City within seconds." if a.get("posted", 0) > 0
                          else "Waits for the step above: once a post is out, the first Whop "
                          "sale shows on Home and in the City within seconds."),
                         "reality", "A"))
    if tb is not None:
        st = {s["key"]: s for s in tb["steps"]}
        shop = st.get("shopify", {})
        waiting = "approval" in str(shop.get("note") or "")
        out.append(_step("b_shopify", shop.get("done"), "steady" if waiting else "jackson",
                         f"Approve Track B's Shopify DRAFT product ({tb['name']}) in Approvals."
                         if waiting else f"Nothing for you: Jackson is preparing {tb['name']}'s "
                         "Shopify draft.", "approvals" if waiting else "reality", "B"))
        out.append(_step("b_publish", st.get("published", {}).get("done"), "steady",
                         f"Publish {tb['name']}'s product in Shopify (it is still a draft), so "
                         "its checkout works.", "reality", "B",
                         link=shop.get("note") if str(shop.get("note") or "").startswith(
                             "https://") else None))
        out.append(_step("b_post", tb.get("posted", 0) > 0, "steady",
                         f"Open Posts and press \"Post now\" on one of {tb['name']}'s drafts.",
                         "posts", "B"))
        out.append(_step("b_sale", tb.get("sales", 0) > 0, "wait",
                         "Nothing to do: Jackson reads Shopify's paid orders every hour.",
                         "reality", "B"))
    return out


def next_action(db, tenant_id, b: dict | None = None) -> dict:
    """The ONE thing for Steady to do next, in plain words. A step only Steady can do comes
    first (in road order); if none is left, what Jackson is doing or that it's a wait."""
    steps = first_sale_steps(db, tenant_id, b)
    open_ = [s for s in steps if not s["done"]]
    total = len([s for s in steps if s["key"] != "stop"])
    done = sum(1 for s in steps if s["done"] and s["key"] != "stop")
    if any(s["track"] == "A" and s["key"] == "sale" and s["done"] for s in steps) or any(
            s["key"] == "b_sale" and s["done"] for s in steps):
        return {"text": "First real sale is in. Nothing to do: Jackson keeps the posts going.",
                "who": "wait", "key": "sold", "where": WHERE["reality"], "track": None,
                "done": done, "total": total, "link": None}
    pick = (next((s for s in open_ if s["who"] == "steady"), None)
            or next(iter(open_), None))
    if pick is None:
        return {"text": "Nothing to do right now.", "who": "wait", "key": "none",
                "where": None, "track": None, "done": done, "total": total, "link": None}
    return {**pick, "done": done, "total": total}

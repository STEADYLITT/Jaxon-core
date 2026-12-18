"""ADR-250: the Offers team (the Offers leg), every piece switched off.

Jackson's Offers leg as four named agents over the offer machinery that already exists:
the website factory (`sites.build_site` and its checks, ADR-027; publishing through Netlify
only after the owner approves a launch, ADR-045), Whop checkout links (ADR-041), Shopify
drafts that only go live through an approval (ADR-025), Preview's held drafts (ADR-161) and
the copy checks (`connectors.claims`, `house_rules`). It serves the three live offers of
Jackson's first goal: Make It Command, Steady Trades University and the Replay Trainer.
Offers is on demand, not daily: new offers wait until one of these sells steadily.

What it does:
- `live_offers()` is the Offer Lead: the list of live offers with their page, their call to
  action and the checkouts Jackson knows about (Whop checkout links, Shopify products by
  status, sites built in Jackson). Read-only.
- `write_offers()` is the Offer Writer: one offer sheet per offer into Preview, held (copy
  for a page, not a post). Who it's for, what they get, the call to action and the page
  words, from the facts in this file. Bonus, guarantee and price are left for Steady: none
  is invented. Claude rewrites a sheet when Steady presses Improve in Preview.
- `draft_pages()` is the Page Builder: renders an offer page with the website factory's own
  build and runs its own checks (HTML, accessibility, no invented claims), then keeps the
  result held in Preview with the page's settings. Nothing goes live: a page is published
  only through Sites > Launch, which always asks the owner (production_change).
- `checkout_plans()` is the Checkout Builder: for an offer that takes money and has no
  checkout link in Jackson, a held checkout plan in Preview (which Whop plan to link, where).
  It never creates a product or a payment link. Make It Command has no checkout by Steady's
  rule (Dec 16): its site says "Book a call" and shows no prices.

Nothing here creates an Approval, starts a run, calls Whop, Shopify or Netlify, or approves
anything: the approval flow (governance.decide_approval) re-queues a task to do its action
only after a person approves it, and this module starts no such task.

Switches (MemoryRecord `offers_team:switch:<agent>`) are OFF until Steady turns one on. A
switch only decides what runs by itself: the weekly n8n check (`offers-run`, event
`offers.run`) drafts nothing unless the Offer Lead is on, and then only the pieces whose
agents are on. The "Run once now" button runs every piece once, on his press.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from sqlalchemy import func, select

from .house_rules import DISCLAIMER
from .models import Business, ContentItem, MemoryRecord, ShopProduct, SiteProject, WhopLink

TAG = "ADR-250"
PREFIX = "Offers team"
SWITCH = "offers_team:switch:"

# --- the offers ---------------------------------------------------------------------------
# Facts only, the same facts the Marketing team sells with. No prices, results, income,
# win-rate claims, bonuses or guarantees. SU copy uses Steady's own pitch.

SU_PITCH = ("A university built for traders: from nothing to something. Not just some Zoom "
            "one-on-one session: you learn, get graded as if you were a real student, and "
            "earn certificates. Read charts, entries and exits the Steady way.")

OFFERS = [
    {"key": "make-it", "name": "Make It Command", "business": "Steady Ventures",
     "trading": False, "page": "https://www.makeitcommand.com",
     "cta": "Book a call", "cta_link": "https://www.makeitcommand.com",
     "checkout": None,
     "no_checkout": "No checkout and no prices on Make It's site: it sells through Book a "
                    "call (Steady, Dec 16).",
     "who": "Local business owners (contractors, salons, shops, clinics) whose website "
            "doesn't bring them work.",
     "headline": "Websites, apps and simple AI tools for local businesses.",
     "intro": "Make It Command builds websites, apps and simple AI tools for local "
              "businesses. Book a call and talk through what your business needs first.",
     "gets": [("A website", "A site customers can find and book you from on their phone."),
              ("An app", "A simple app built around how your business works."),
              ("Simple AI tools", "Small AI helpers where they save you time.")]},
    {"key": "steady-university", "name": "Steady Trades University",
     "business": "Steady Trades University", "trading": True,
     "page": "https://steadytradesuniversity.com",
     "cta": "Book a free 15-minute call",
     "cta_link": "https://steadytradesuniversity.com/apply?offer=one_on_one",
     "checkout": "whop", "no_checkout": "",
     "who": "People learning to trade (18+) who want a real course, not another video "
            "playlist.",
     "headline": "A university built for traders.",
     "intro": SU_PITCH,
     "gets": [("Classes 1 to 5", "Learn to read charts, entries and exits step by step."),
              ("Graded quizzes", "Get graded as if you were a real student."),
              ("Practice cards and the Replay Trainer", "Drill what you learned."),
              ("Certificates", "Earn one as you finish.")]},
    {"key": "replay", "name": "Replay Trainer", "business": "Steady Trades University",
     "trading": True, "page": "https://steadytradesuniversity.com",
     "cta": "Try a replay day free", "cta_link": "https://steadytradesuniversity.com",
     "checkout": "whop", "no_checkout": "",
     "who": "Traders who want reps on their entries and exits before real money is on the "
            "line.",
     "headline": "Practise entries and exits on market replay.",
     "intro": "The Replay Trainer at Steady Trades University lets you practise entries and "
              "exits on market replay, scored on execution, not profit.",
     "gets": [("Market replay", "Replay the open, pause, make your plan, play it."),
              ("Execution score", "Scored on how you followed your plan, not on profit."),
              ("A free replay day", "Free members get one replay day a day.")]},
]
BY_OFFER = {o["key"]: o for o in OFFERS}

# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = nothing runs by itself).

AGENTS = [
    {"key": "lead", "name": "Offer Lead", "brain": "AI",
     "job": "Keeps the list of live offers: each one's page, its call to action and the "
            "checkouts Jackson knows about (Whop links, Shopify products, Jackson sites). "
            "Read-only.",
     "auto": "Once a week (n8n workflow offers-run) checks the list and has the workers that "
             "are on draft what's missing.",
     "keys": [], "needs": ["the n8n workflow offers-run installed and turned on"]},
    {"key": "offer_writer", "name": "Offer Writer", "brain": "AI",
     "job": "One offer sheet per offer into Preview: who it's for, what they get, the call "
            "to action and the page words. Bonus, guarantee and price stay blank for you. "
            "Press Improve in Preview to have Claude rewrite one.",
     "auto": "Writes the week's offer sheets (held, never posted).",
     "keys": ["ANTHROPIC_API_KEY"], "needs": []},
    {"key": "page_builder", "name": "Page Builder", "brain": "Automation",
     "job": "Drafts an offer page with Jackson's website factory and its checks (HTML, "
            "accessibility, no invented claims) and holds it in Preview. Putting a page up "
            "stays in Sites: Build, then Launch, which asks your approval.",
     "auto": "Drafts the week's offer pages (nothing goes live).",
     "keys": ["NETLIFY_AUTH_TOKEN"],
     "needs": ["your approval at Sites > Launch before any page goes live"]},
    {"key": "checkout_builder", "name": "Checkout Builder", "brain": "Automation",
     "job": "Checks each offer's checkout and drafts a plan for an offer with none (which "
            "Whop plan to link, where). It never creates a product or a payment link.",
     "auto": "Drafts the week's checkout plans (creates nothing).",
     "keys": ["WHOP_API_KEY", "SHOPIFY_STORE_DOMAIN"],
     "needs": ["your press to link a Whop plan, and your approval to publish a Shopify "
               "product"]},
]
BY_KEY = {a["key"]: a for a in AGENTS}
PIECES = {"offer_writer": "sheet", "page_builder": "page", "checkout_builder": "checkout"}
PIECE_TITLE = {"sheet": "offer sheet", "page": "page draft", "checkout": "checkout plan"}

HELD = {
    "sheet": "an offer sheet: copy for a page, not a post",
    "page": "a page draft: it goes live only through Sites > Launch, with your approval",
    "checkout": "a checkout plan: Jackson creates no product or payment link",
}


class Refused(ValueError):
    pass


# --- switches -----------------------------------------------------------------------------

def _switch_rows(db, tenant_id) -> dict[str, MemoryRecord]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{SWITCH}%"),
        MemoryRecord.status == "active")).all()
    return {r.key.removeprefix(SWITCH): r for r in rows}


def switches(db, tenant_id) -> dict[str, bool]:
    """Every agent's switch; no row = OFF."""
    rows = _switch_rows(db, tenant_id)
    out = {}
    for a in AGENTS:
        r = rows.get(a["key"])
        try:
            out[a["key"]] = bool(r is not None and json.loads(r.content).get("on") is True)
        except (ValueError, AttributeError):
            out[a["key"]] = False
    return out


def can_switch(agent: dict) -> bool:
    return agent["auto"] is not None


def set_switch(db, tenant_id, user_id, key: str, on: bool) -> bool:
    agent = BY_KEY.get(key)
    if agent is None:
        raise Refused(f"no agent '{key[:40]}' on the Offers team")
    if on and not can_switch(agent):
        raise Refused(f"{agent['name']} has nothing to run by itself yet: "
                      + "; ".join(agent["needs"]))
    old = _switch_rows(db, tenant_id).get(key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{SWITCH}{key}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps({"on": bool(on)}),
                        supersedes_id=old.id if old is not None else None))
    return bool(on)


def keys(agent: dict) -> list[dict]:
    """Which keys this agent would use: present or missing. Never the values."""
    return [{"name": k, "set": bool(os.environ.get(k, "").strip())} for k in agent["keys"]]


# --- helpers ------------------------------------------------------------------------------

def week_label(now: datetime | None = None) -> str:
    y, w, _ = (now or datetime.now(UTC)).isocalendar()
    return f"{y}-W{w:02d}"


def _biz(db, tenant_id, name: str):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == name.lower()))


def title(week: str, offer: dict, piece: str) -> str:
    return f"{PREFIX} {week} · {offer['name']} · {PIECE_TITLE[piece]}"


def _tail(offer: dict) -> str:
    return f"\n\n{DISCLAIMER}" if offer["trading"] else ""


# --- the Offer Lead: the live offers (read-only) -----------------------------------------

def _checkouts(db, tenant_id, business_id) -> dict:
    links = db.scalars(select(WhopLink).where(
        WhopLink.tenant_id == tenant_id, WhopLink.business_id == business_id)
        .order_by(WhopLink.created_at.desc()).limit(20)).all()
    shop = dict(db.execute(select(ShopProduct.status, func.count()).where(
        ShopProduct.tenant_id == tenant_id, ShopProduct.business_id == business_id)
        .group_by(ShopProduct.status)).all())
    sites = db.scalars(select(SiteProject).where(
        SiteProject.tenant_id == tenant_id, SiteProject.business_id == business_id)
        .order_by(SiteProject.created_at.desc()).limit(10)).all()
    return {
        "whop": [{"product_id": x.product_id, "plan_id": x.variant_id,
                  "checkout_link": x.purchase_url} for x in links],
        "checkout_links": [x.purchase_url for x in links if x.purchase_url],
        "shopify": {s: int(n) for s, n in shop.items()},
        "sites": [{"name": s.name, "status": s.status, "live_url": s.live_url}
                  for s in sites],
    }


def live_offers(db, tenant_id) -> list[dict]:
    """The Offer Lead's list: each live offer, its page, its call to action and what Jackson
    knows of its checkout. Reads only."""
    cache: dict[str, dict | None] = {}
    out = []
    for o in OFFERS:
        if o["business"] not in cache:
            b = _biz(db, tenant_id, o["business"])
            cache[o["business"]] = (None if b is None else
                                    {"id": b.id, **_checkouts(db, tenant_id, b.id)})
        found = cache[o["business"]]
        row = {"key": o["key"], "name": o["name"], "business": o["business"],
               "business_found": found is not None, "page": o["page"], "cta": o["cta"],
               "cta_link": o["cta_link"], "takes_money": o["checkout"] is not None,
               "whop": [], "checkout_links": [], "shopify": {}, "sites": []}
        if found is not None:
            row.update({k: v for k, v in found.items() if k != "id"})
        if o["checkout"] is None:
            row["checkout"] = o["no_checkout"]
        elif row["checkout_links"]:
            row["checkout"] = f"Whop checkout: {row['checkout_links'][0]}"
        else:
            row["checkout"] = ("No checkout link in Jackson yet. People reach it through "
                               f"{o['cta']}: {o['cta_link']}")
        out.append(row)
    return out


# --- the Offer Writer ---------------------------------------------------------------------

def _price_line(offer: dict) -> str:
    if offer["checkout"] is None:
        return "Price: not shown. Make It's site shows no prices; it sells on the call."
    return "Price: yours to set in Whop. Jackson doesn't pick one."


def offer_sheet(offer: dict) -> str:
    gets = "\n".join(f"- {n}: {d}" for n, d in offer["gets"])
    return (f"OFFER SHEET ({offer['name']}): copy for a page, not a post\n\n"
            f"Who it's for: {offer['who']}\n\n"
            f"What they get:\n{gets}\n\n"
            "Bonus: none listed. Add one only if you really give it.\n"
            "Promise or refund terms: none listed. Jackson writes none; add your own terms "
            "only if you offer them.\n"
            f"{_price_line(offer)}\n"
            f"Call to action: {offer['cta']}: {offer['cta_link']}\n"
            f"Page: {offer['page']}\n\n"
            "PAGE WORDS\n\n"
            f"{offer['headline']}\n\n"
            f"{offer['intro']}\n\n"
            f"{offer['cta']}: {offer['cta_link']}"
            + _tail(offer))


# --- the Page Builder ---------------------------------------------------------------------

def page_requirements(offer: dict) -> dict:
    """Settings for the website factory (the same shape as Sites' requirements)."""
    intro = f"{offer['intro']}\n\n{offer['cta']}: {offer['cta_link']}"
    if offer["trading"]:
        intro += f"\n\n{DISCLAIMER}"
    return {"business_name": offer["name"], "tagline": offer["headline"], "intro": intro,
            "about": f"Who it's for: {offer['who']}",
            "services": [{"name": n, "description": d} for n, d in offer["gets"]],
            "pages": ["about", "services"], "contact_email": "", "language": "en",
            "brand": {}}


def page_draft(offer: dict) -> tuple[str, dict]:
    """Render the offer page with the website factory and run its checks. Returns the
    held draft's words and its review facts. Nothing is saved as a site or published."""
    from .sites import build_site, static_checks

    req = page_requirements(offer)
    files = build_site(req)
    checks = static_checks(files, req)
    verdict = ("passed" if checks["passed"] else
               "problems: " + "; ".join(checks["problems"])[:600])
    body = (f"PAGE DRAFT ({offer['name']}): nothing is live\n\n"
            f"Built with Jackson's website factory: {len(files)} pages "
            f"({', '.join(sorted(files))}). Checks (HTML, accessibility, no invented "
            f"claims): {verdict}.\n\n"
            f"Headline: {offer['headline']}\n\n"
            f"{req['intro']}\n\n"
            "Sections:\n" + "\n".join(f"- {s['name']}: {s['description']}"
                                      for s in req["services"]) + "\n\n"
            f"Today's page stays {offer['page']}. To put this one up: Sites > new site with "
            "these settings, Build (preview check on desktop and phone), then Launch. Launch "
            "asks your approval every time and needs a verified domain and Netlify.")
    return body, {"site_requirements": req,
                  "checks": {k: checks[k] for k in ("passed", "problems", "pages")}}


# --- the Checkout Builder -----------------------------------------------------------------

def checkout_plan(offer: dict, live: dict) -> str:
    whop = "connected" if os.environ.get("WHOP_API_KEY", "").strip() else "not connected"
    shop = live.get("shopify") or {}
    shop_line = (", ".join(f"{n} {s.lower()}" for s, n in sorted(shop.items()))
                 if shop else "none")
    return (f"CHECKOUT PLAN ({offer['name']}): nothing was created\n\n"
            f"Today: no Whop checkout link in Jackson for {offer['business']}. People reach "
            f"it through {offer['cta']}: {offer['cta_link']}\n"
            f"Whop: {whop}. Shopify products for this business: {shop_line}.\n"
            f"{_price_line(offer)}\n\n"
            "Your steps (nothing happens by itself):\n"
            "1. In Whop, pick the plan for this offer and copy its plan id (plan_...).\n"
            "2. In Jackson, link that plan to the business (the Whop links step). With a "
            "course, that asks Whop for a checkout link. Whop runs the checkout; Jackson "
            "only links to it.\n"
            "3. Put the link on the page before you launch the page.\n"
            "A Shopify product stays a draft until you approve Publish."
            + _tail(offer))


# --- running the pieces -------------------------------------------------------------------

def run(db, tenant_id, pieces: set[str] | None = None, week: str | None = None) -> dict:
    """Run the Offers team once: the Lead reads the live offers, then each piece in `pieces`
    (sheet, page, checkout; None = all) drafts into Preview, held, once per ISO week."""
    week = week or week_label()
    want = set(PIECES.values()) if pieces is None else set(pieces)
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id,
        ContentItem.title.like(f"{PREFIX} {week} %"))).all())
    live = {r["key"]: r for r in live_offers(db, tenant_id)}
    made, missing, skipped = [], [], []

    def add(b, offer, piece, kind, body, extra=None):
        t = title(week, offer, piece)
        if t in have:
            return
        from .connectors.claims import check_claims

        review = {"passed": False, "template": True, "team": "offers", "agent": piece,
                  "held": HELD[piece], "claims": check_claims(body),
                  "note": "Offers team draft: nothing goes public, no product or payment "
                          "link is made"}
        review.update(extra or {})
        db.add(ContentItem(tenant_id=tenant_id, business_id=b.id, channel="blog", kind=kind,
                           title=t, body=body, hashtags=[], assets=[], status="in_review",
                           review=review))
        have.add(t)
        made.append(t)

    for offer in OFFERS:
        b = _biz(db, tenant_id, offer["business"])
        if b is None:
            missing.append(offer["business"])
            continue
        if "sheet" in want:
            add(b, offer, "sheet", "offer_copy", offer_sheet(offer))
        if "page" in want:
            body, extra = page_draft(offer)
            add(b, offer, "page", "page_draft", body, extra)
        if "checkout" in want:
            row = live[offer["key"]]
            if offer["checkout"] is None:
                skipped.append(f"{offer['name']}: {offer['no_checkout']}")
            elif row["checkout_links"]:
                skipped.append(f"{offer['name']}: already has a Whop checkout link")
            else:
                add(b, offer, "checkout", "checkout_plan", checkout_plan(offer, row))
    if made:
        db.flush()
    return {"week": week, "drafted": len(made), "titles": made, "skipped": skipped,
            "missing_businesses": sorted(set(missing)),
            "live_offers": [{"name": r["name"], "page": r["page"], "checkout": r["checkout"]}
                            for r in live.values()]}


def weekly(db, tenant_id) -> dict:
    """The automatic run (n8n event offers.run): nothing unless the Offer Lead is on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Offer Lead is switched off: nothing drafted"}
    pieces = {p for agent, p in PIECES.items() if on.get(agent)}
    if not pieces:
        n = len(live_offers(db, tenant_id))
        return {"ok": True, "recorded": f"Offer Lead checked {n} live offers; no worker is "
                                        "on: nothing drafted"}
    out = run(db, tenant_id, pieces)
    return {"ok": True, "recorded": f"week {out['week']}: {out['drafted']} held drafts in "
            "Preview" + (f" (no business named {', '.join(out['missing_businesses'])})"
                         if out["missing_businesses"] else "")}


# --- the dashboard ------------------------------------------------------------------------

def board(db, tenant_id) -> dict:
    on = switches(db, tenant_id)
    items = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"{PREFIX} %"))).all()
    waiting: dict[str, int] = {}
    for c in items:
        if c.status not in ("draft", "in_review"):
            continue
        for piece, words in PIECE_TITLE.items():
            if c.title.endswith(f"· {words}"):
                waiting[piece] = waiting.get(piece, 0) + 1
    live = live_offers(db, tenant_id)
    agents = []
    for a in AGENTS:
        ks = keys(a)
        state = ("on" if on[a["key"]] else "off") if can_switch(a) else "manual"
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]], "state": state,
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"],
            "waiting": waiting.get(PIECES.get(a["key"], ""), 0),
        })
    return {"week": week_label(), "agents": agents,
            "offers": [{"key": r["key"], "name": r["name"], "page": r["page"],
                        "cta": r["cta"], "cta_link": r["cta_link"],
                        "checkout": r["checkout"], "business_found": r["business_found"]}
                       for r in live],
            "totals": {"on": sum(1 for v in on.values() if v),
                       "waiting": sum(waiting.values()), "offers": len(live),
                       "checkouts": sum(1 for r in live if r["checkout_links"])},
            "note": "Every switch starts off. A switch only decides what runs by itself each "
                    "week; nothing goes public and no product or payment link is made "
                    "without your yes."}

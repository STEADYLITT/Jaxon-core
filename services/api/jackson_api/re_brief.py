"""ADR-196: the Real Estate morning brief on Home. One look at: new leads, the best deals,
sheriff sales this week, the trace queue, drafts waiting, the deal pipeline, the investor
fund and the marketing budget, plus the next few things to do and what needs Steady's yes.

Rule Zero: every number comes from the hub, the deal desk and what Steady entered. The fund
and the marketing line show $0 until he enters them. Nothing here spends, sends or buys.
"""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from . import flip, re_deal, re_hub, re_market, re_skip, re_wholesale
from .models import ContentItem

NEEDS_YES = [  # paid services this would use; Jackson adds none without Steady's yes
    {"what": "Skip trace by API (BatchData)", "keys": "BATCHDATA_API_TOKEN, "
     "BATCHDATA_CENTS_PER_RECORD", "cost": "per matched record, by plan: check pricing",
     "why": "owner phones and emails in one step instead of the free manual checklist"},
    {"what": "Comps and property data outside Philadelphia (BatchData property search, "
             "or ATTOM)", "keys": "BATCHDATA_API_TOKEN (same key)",
     "cost": "per record, by plan: check pricing",
     "why": "ARV ranges with sold comps in every county, not only Philadelphia"},
    {"what": "Do-Not-Call registry access (FTC)", "keys": "none: an account at "
     "telemarketing.donotcall.gov", "cost": "the first few area codes are free; more cost "
     "per area code: check pricing", "why": "needed before any cold call"},
    {"what": "Texting (Twilio or another SMS provider)", "keys": "TWILIO_ACCOUNT_SID, "
     "TWILIO_AUTH_TOKEN", "cost": "per message plus 10DLC brand and campaign registration: "
     "check pricing", "why": "texts to people who gave written consent"},
    {"what": "Direct mail vendor (letters or postcards)", "keys": "the vendor's API key",
     "cost": "per piece mailed: check pricing", "why": "send the ADR-194 letters at volume"},
    {"what": "Ads, only from a marketing budget you enter (Google, Meta)",
     "keys": "existing ad connectors", "cost": "your test budgets from the funnel plan",
     "why": "the landing page needs traffic; every test needs your yes first"},
    {"what": "A PA real estate lawyer's review", "keys": "none",
     "cost": "their fee", "why": "Act 52 disclosures, the memo's guarantee wording, TCPA "
     "and the outreach brackets"},
]


def _drafts(db, tenant_id) -> dict:
    rows = db.execute(select(ContentItem.kind, func.count()).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status == "in_review",
        ContentItem.kind.in_(("seller_letter", "seller_text", "seller_call", "deal_packet",
                              "seller_email"))).group_by(
        ContentItem.kind)).all()
    return {k: n for k, n in rows}


def brief(db, tenant_id, today: date | None = None) -> dict:
    today = today or datetime.now(UTC).date()
    h = re_hub.hub(db, tenant_id, today)
    yday = (today - timedelta(days=1)).isoformat()
    new = [ld for ld in h["leads"] if (ld.get("added") or "") >= yday]
    best = [{"id": ld["id"], "address": ld["address"], "score": ld["score"],
             "sources": ld["sources"], "sale_date": ld.get("sale_date"),
             "county": ld["market"]["county"], "miles": ld["market"]["miles"],
             "band": ld["market"]["band"],
             "verdict": (ld.get("analysis") or {}).get("verdict"),
             "profit": (ld.get("analysis") or {}).get("profit"),
             "needs": None if ld.get("analysis") else "type ARV and rehab"}
            for ld in h["best"][:5]]
    sk = re_skip.board(db, tenant_id, today)
    b = flip.board(db, tenant_id)
    stages = [{"key": c["key"], "label": c["label"], "n": len(c["deals"])}
              for c in b["columns"]]
    lic = re_wholesale.license_info(db, tenant_id)
    drafts = _drafts(db, tenant_id)
    mk = h["market"]
    cl = re_market.checklist(db, tenant_id)
    near = sorted((ld for ld in h["leads"] if ld["market"]["in_target"]),
                  key=re_market.sort_key("distance"))[:3]
    nxt = []
    if not h["total"]:
        nxt.append(f"Import a list in the Lead Hub from your target counties "
                   f"({', '.join(mk['counties'])}): a sheriff-sale list, a tax claim "
                   "list or Akeem's MLS export.")
    if cl["confirmed"] < cl["links"]:
        nxt.append(f"Open and confirm the county source links in the Lead Hub: "
                   f"{cl['confirmed']} of {cl['links']} confirmed so far.")
    for s in h["sales_this_week"][:3]:
        nxt.append(f"Sheriff sale {s['sale_date']}: {s['address']}. Confirm it's still on "
                   "the county's list before anything else.")
    if best and best[0]["needs"]:
        nxt.append(f"Type ARV and rehab on the top lead ({best[0]['address']}) so Jackson "
                   "can run the numbers.")
    if sk["counts"]["queued"]:
        nxt.append(f"{sk['counts']['queued']} owner(s) waiting on the trace queue: start "
                   "with the checklist's first record.")
    if sum(drafts.values()):
        nxt.append(f"{sum(drafts.values())} outreach draft(s) or packet(s) waiting in "
                   "Preview: read, fill the brackets, send yourself.")
    if not b["fund"]["entered"]:
        nxt.append("When the investor's $250k arrives, type it once in the Deal Desk fund.")
    if not b["marketing"]["entered"]:
        nxt.append("Marketing is $0 until you enter a budget: use the free lead sources "
                   "first, or set a % of each Jackson sourcing service fee to fund it.")
    if not lic["licensed"]:
        nxt.append("Wholesale packets stay INTERNAL ONLY until you record the PA licensee "
                   "(Act 52).")
    return {
        "date": today.isoformat(),
        "leads": {"total": h["total"], "new": len(new), "counts": {
            k: v for k, v in h["counts"].items() if v}},
        "best": best, "sales_this_week": h["sales_this_week"],
        "new_deals": re_deal.latest(db, tenant_id),  # ADR-234: new BUYs, best first
        "market": {"counties": mk["counties"], "by_county": mk["by_county"],
                   "outside": mk["outside"], "unplaced": mk["unplaced"],
                   "nearest": [{"id": ld["id"], "address": ld["address"],
                                "miles": ld["market"]["miles"],
                                "county": ld["market"]["county"],
                                "band": ld["market"]["band"]} for ld in near],
                   "links": cl["links"], "confirmed": cl["confirmed"],
                   "dist_rule": mk["dist_rule"]},
        "trace": sk["counts"], "drafts": drafts,
        "pipeline": {"stages": stages, "deals": sum(s["n"] for s in stages)},
        "fund": {k: b["fund"][k] for k in ("total", "entered", "committed", "deployed",
                                           "available", "returned", "line", "over")},
        "marketing": {k: b["marketing"][k] for k in ("budget", "entered", "spent",
                                                     "remaining", "line", "over")},
        "licensed": lic["licensed"], "next": nxt[:6], "needs_yes": NEEDS_YES,
        "rule": "From your hub, deal desk and what you entered only. $0 until you enter it. "
                "Nothing is spent, sent or bought.",
    }

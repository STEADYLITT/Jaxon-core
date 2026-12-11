"""ADR-211/212: Jackson finds and analyzes the deals; Steady's investor LLC (buyer #1) buys
them herself and pays the Jackson sourcing service fee. No contract is assigned or sold to
her. Wholesaling a find to another buyer is a separate flow that goes through Akeem.

For every deal on the Flip Deal Desk:
- two price views: Jackson's (contract price to the seller, the fee: the Jackson sourcing
  service fee, or an assignment fee when Akeem wholesales it to another buyer; the spread)
  and the buyer's (all-in cost including the fee, ARV, rehab, profit, ROI, her return %);
- a thin-flip flag when the fee leaves the buyer too little;
- the BUY BOX: Steady's own criteria for buyer #1, editable, and the deal checked against
  it; other cash buyers on the buyers list (ADR-195) are matched too, so a deal Steady passes
  on can still go to another buyer (through Akeem) and the fund is never the limit;
- conflict and disclosure flags: the buyer is a related party, the fee, who receives it
  (Steady's service company), a related-party disclosure line marked LAWYER-VERIFY, and a
  small licensing note (not a gate). A fee split is never shown as agreed unless Steady
  recorded it (ADR-208).

Rule Zero: every number is the deal's own estimate. Nothing is sent, offered or assigned.
"""

from __future__ import annotations

import json

from sqlalchemy import select

from . import flip, re_wholesale
from .flip import Refused, _num
from .models import MemoryRecord

BUYBOX_KEY = "re:buybox"
LAWYER = "[LAWYER-VERIFY]"
TYPES = re_wholesale.TYPES
DEFAULT_BOX = {
    "name": "Investor LLC (buyer #1)", "related_party": True, "counties": [],
    "price_min": None, "price_max": None, "arv_min": None, "arv_max": None,
    "max_rehab": None, "min_roi_pct": None, "types": ["sfh"], "set_by_steady": False,
}
THIN_FEE_SHARE = 25  # % of the spread: a fee above this leaves the buyer thin
STAGES = [  # ADR-211: the wholesaler's pipeline, in order
    ("lead", "Lead"), ("analyzed", "Analyzed"), ("traced", "Skip traced"),
    ("contacted", "Contacted"), ("conversation", "Seller conversation"),
    ("offer", "Offer"), ("contract", "Under contract (right to assign)"),
    ("assigned", "Assigned / closed to a buyer"), ("rehab", "Rehab"), ("sold", "Sold"),
]
RELATED = (f"[RELATED-PARTY DISCLOSURE: the buyer (the investor LLC) pays the Jackson "
           f"sourcing service fee to Steady's service company; Steady and Akeem also manage "
           f"the rehab, and their company pays her fixed payout whatever the sale price. "
           f"She sees the fee in writing up front, before she decides. No contract is "
           f"assigned or sold to her. {LAWYER}]")
LICENSING = ("Licensing treatment of a per-deal sourcing fee depends on how it is "
             "structured; confirm with Akeem.")
ACT52 = (f"Wholesaling a deal to another buyer (assigning the contract) is a separate flow "
         f"that goes through Akeem, who holds a Pennsylvania real estate license; PA "
         f"licensing and disclosure rules (Act 52 of 2024) apply there. A note for your "
         f"lawyer, not legal advice. {LAWYER}")
ASSIGN = (f"[RIGHT-TO-ASSIGN: the purchase agreement says the buyer may close or assign the "
          f"agreement to another buyer, who may pay us a fee; the seller is told this in "
          f"writing before signing. {LAWYER}]")


def _r(x):
    return round(x) if x is not None else None


# --- the BUY BOX ---

def _row(db, tenant_id):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == BUYBOX_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def buybox(db, tenant_id) -> dict:
    r = _row(db, tenant_id)
    return {**DEFAULT_BOX, **(json.loads(r.content) if r is not None else {})}


def save_buybox(db, tenant_id, user_id, raw: dict) -> dict:
    cur = buybox(db, tenant_id)
    new = dict(cur)
    if "name" in raw:
        new["name"] = " ".join(str(raw.get("name") or "").split())[:80] or DEFAULT_BOX["name"]
    if "counties" in raw:
        new["counties"] = [c.title().removesuffix(" County")
                           for c in re_wholesale._list(raw, "counties")]
    if "types" in raw:
        t = [x.lower() for x in re_wholesale._list(raw, "types")]
        bad = [x for x in t if x not in TYPES]
        if bad:
            raise Refused("types: " + ", ".join(TYPES))
        new["types"] = t or ["any"]
    for k in ("price_min", "price_max", "arv_min", "arv_max", "max_rehab"):
        if k in raw:
            new[k] = _num(raw.get(k), k, 0, 50_000_000)
    if "min_roi_pct" in raw:
        new["min_roi_pct"] = _num(raw.get("min_roi_pct"), "min_roi_pct", 0, 500)
    for lo, hi in (("price_min", "price_max"), ("arv_min", "arv_max")):
        if new[lo] is not None and new[hi] is not None and new[lo] > new[hi]:
            raise Refused(f"{lo} is above {hi}")
    if "related_party" in raw:
        new["related_party"] = raw.get("related_party") is True
    new["set_by_steady"] = True
    old = _row(db, tenant_id)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=BUYBOX_KEY, content=json.dumps(new),
                        impact="low", source_type="owner", created_by_user=user_id,
                        supersedes_id=old.id if old else None))
    db.flush()
    return new


# --- the two price views ---

def views(d: dict, box: dict | None = None) -> dict:
    """The wholesaler's numbers and the buyer's numbers, side by side."""
    i, a = d["inputs"], d["analysis"]
    w = a.get("waterfall")
    contract = a["price_used"]
    arv, rehab = i["arv"], i["rehab"]
    fee = w["fee"]["amount"] if w else (i.get("assignment_fee") or 0)
    spread = arv - contract - rehab
    c = a["costs"]
    all_in = contract + fee + rehab + c["closing_buy"] + c["holding"] + c["selling"] + c[
        "extra"]
    profit = arv - all_in - c["financing"]
    cash = w["funds_required"] if w else contract + fee + rehab + c["closing_buy"]
    roi = round(profit / cash * 100, 1) if cash else None
    share = round(fee / spread * 100, 1) if spread > 0 else None
    thin, why = False, []
    if spread <= 0:
        thin = True
        why.append(f"No spread: ARV minus contract and rehab is ${_r(spread):,}.")
    elif share is not None and share > THIN_FEE_SHARE:
        thin = True
        why.append(f"The fee is {share:g}% of the spread (over {THIN_FEE_SHARE}%).")
    if profit <= 0:
        thin = True
        why.append(f"After the fee the buyer loses money (${_r(profit):,}).")
    if w and w["thin"]:
        thin = True
        why.append(f"Team profit ${w['team_profit']:,} is under the "
                   f"${w['solver']['min_team_profit']:,} minimum.")
    mr = (box or {}).get("min_roi_pct")
    if mr is not None and roi is not None and roi < mr:
        thin = True
        why.append(f"Buyer ROI {roi:g}% is under the buy box minimum {mr:g}%.")
    return {
        "wholesaler": {"contract_price": _r(contract), "fee": _r(fee),
                       "fee_kind": "Jackson sourcing service fee" if w else
                       "assignment fee (Akeem wholesales it to another buyer)",
                       "spread": _r(spread),
                       "fee_pct_of_spread": share,
                       "note": "Spread = ARV − contract price − rehab. Estimates."},
        "buyer": {"all_in": _r(all_in), "arv": _r(arv), "rehab": _r(rehab),
                  "profit": _r(profit), "cash_in": _r(cash), "roi_pct": roi,
                  "investor_return_pct": (w["return"]["pct"] if w else
                                          a["investor"]["return_pct"]),
                  "note": "All-in = contract + fee + rehab + closing + holding + selling."},
        "thin": thin, "thin_why": why,
    }


# --- buy box fit and other buyers ---

def fit(d: dict, box: dict) -> dict:
    i, a = d["inputs"], d["analysis"]
    v = views(d, box)
    price = v["buyer"]["all_in"]
    county = re_wholesale._county(i["address"], i.get("county"))
    ok, miss, unknown = [], [], []
    if box["counties"] and county is None:
        unknown.append("county not known: type it on the deal")
    elif box["counties"]:
        (ok if county in box["counties"] else miss).append(
            f"county {county or '?'} {'in' if county in box['counties'] else 'not in'} "
            f"{', '.join(box['counties'])}")
    for k, val, lab in (("price_min", a["price_used"], "contract price"),
                        ("arv_min", i["arv"], "ARV")):
        if box[k] is not None:
            (ok if val >= box[k] else miss).append(f"{lab} ${_r(val):,} vs min ${_r(box[k]):,}")
    for k, val, lab in (("price_max", a["price_used"], "contract price"),
                        ("arv_max", i["arv"], "ARV"), ("max_rehab", i["rehab"], "rehab")):
        if box[k] is not None:
            (ok if val <= box[k] else miss).append(f"{lab} ${_r(val):,} vs max ${_r(box[k]):,}")
    if box["min_roi_pct"] is not None:
        r = v["buyer"]["roi_pct"]
        (ok if r is not None and r >= box["min_roi_pct"] else miss).append(
            f"ROI {r if r is not None else '?'}% vs min {box['min_roi_pct']:g}%")
    t = i.get("property_type")
    if box["types"] and "any" not in box["types"]:
        if not t:
            unknown.append("property type not entered")
        else:
            (ok if t in box["types"] else miss).append(f"type {t}")
    return {"fits": not miss, "fit": ok, "miss": miss, "unknown": unknown,
            "all_in": price, "set_by_steady": box["set_by_steady"],
            "note": None if box["set_by_steady"] else
            "Your buy box is empty: set it so Jackson can check each deal."}


def other_buyers(db, tenant_id, d: dict) -> list[dict]:
    i = d["inputs"]
    v = views(d)
    deal = {"address": i["address"], "county": i.get("county"),
            "buyer_price": v["wholesaler"]["contract_price"] + v["wholesaler"]["fee"],
            "rehab": i["rehab"], "beds": i.get("beds")}
    return re_wholesale.match(deal, re_wholesale.buyers(db, tenant_id))


def flags(d: dict, box: dict, split_agreed: bool, payee: str = "") -> list[str]:
    """Conflict and disclosure flags. Shown on the deal, in the memo and in approvals."""
    v = views(d, box)
    fee = v["wholesaler"]["fee"]
    out = []
    if box["related_party"]:
        who = payee or "Steady's service company (payee not entered yet)"
        out.append(f"Related party: the buyer is {box['name']}. Fee ${fee:,} "
                   f"({v['wholesaler']['fee_kind']}) is received by {who}.")
        out.append(RELATED)
    out.append(LICENSING)
    if not d["analysis"].get("waterfall"):
        out.append(ACT52)
    out.append("Fee split: agreed in writing." if split_agreed else
               "Fee split: NOT AGREED. Only Steady can record it (Money, on the deal).")
    if v["thin"]:
        out.append("Thin flip: " + " ".join(v["thin_why"]))
    return out


def stages(pipeline_n: dict, desk: dict) -> list[dict]:
    """The wholesaler's stages, from real counts only (ADR-197 board + the Deal Desk)."""
    n = {"lead": pipeline_n.get("unique", 0), "analyzed": pipeline_n.get("analyzed", 0),
         "traced": pipeline_n.get("traced", 0), "contacted": pipeline_n.get("sent", 0),
         "conversation": pipeline_n.get("conversation", 0),
         "offer": pipeline_n.get("offer", 0), "contract": pipeline_n.get("contract", 0),
         "assigned": pipeline_n.get("assigned", 0), "rehab": desk.get("rehab", 0),
         "sold": desk.get("sold", 0)}
    return [{"key": k, "label": lab, "n": n[k]} for k, lab in STAGES]


def deal_view(db, tenant_id, deal_id: str) -> dict:
    from . import deal_money

    d = flip.get(db, tenant_id, deal_id)
    box = buybox(db, tenant_id)
    st = deal_money.settings(db, tenant_id, deal_id)
    agreed = bool(st.get("split_agreed"))
    return {"id": deal_id, "address": d["inputs"]["address"], **views(d, box),
            "buybox": fit(d, box), "buyer_1": box["name"],
            "other_buyers": other_buyers(db, tenant_id, d),
            "flags": flags(d, box, agreed, st["fee"]["payee"]),
            "assign_language": ASSIGN}

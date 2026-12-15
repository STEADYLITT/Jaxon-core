"""ADR-236: the profit guard. Before any money goes in, every deal gets one answer a
beginner can act on: GO, NO-GO, CHECK FIRST or NEED NUMBERS, with the reasons.

It counts every cost Jackson knows how to count, each with a plain-English line:
- the price, and buying closing costs (PA transfer-tax half + title, ADR-186 defaults)
- the rehab estimate plus a contingency (15% by default) because rehabs run over
- holding costs for the months the house is owned (insurance, utilities, property tax)
- the money's cost: the investor's return when it's her money (per deal or per year)
- selling costs (agent commission, the seller's transfer-tax half, seller closing)

Then it asks three questions at the price:
1. Does the expected profit clear the minimum profit and the minimum margin?
2. Worst case (ARV drops 10%, rehab runs 30% over, 3 extra months): is it still at least
   break-even?
3. Does the cash it needs fit what is left of the capital after other deals and the reserve?

The max offer is the highest price (in $500 steps) where all three still pass. "What has to
be true" lists the conditions the profit depends on, as numbers he can check.

No tool can promise a profit. The guard can only stop deals whose numbers don't work on
the estimates it was given. Every default is Steady's to change; every number says where it
came from. Nothing is bid, offered or bought from here.
"""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select

from .models import MemoryRecord

SETTINGS_KEY = "re:guard:settings"
DEFAULTS = {
    "capital_total": None,          # the cash available to buy and rehab (Steady: $250k)
    "capital_source": "own",        # own: his cash; investor: someone else's, paid a return
    "investor_return_pct": 10.0,    # her return, when the money is an investor's
    "investor_return_basis": "per_deal",  # per_deal (flat each deal) or per_year
    "reserve_pct": 10.0,            # of the capital, never committed to a deal
    "contingency_pct": 15.0,        # added to every rehab estimate
    "min_profit": 25_000,           # the least profit worth the risk and the work
    "min_margin_pct": 10.0,         # profit as a % of the sale price
    "months": 6,                    # buy to sold
    "worst_arv_drop_pct": 10.0,     # worst case: sells for this much less
    "worst_rehab_over_pct": 30.0,   # worst case: rehab runs this much over the estimate
    "worst_extra_months": 3,        # worst case: this many months longer
}
LIMITS = {  # (low, high) for each number Steady can set
    "capital_total": (1_000, 50_000_000), "investor_return_pct": (0, 50),
    "reserve_pct": (0, 50), "contingency_pct": (0, 100), "min_profit": (0, 1_000_000),
    "min_margin_pct": (0, 50), "months": (1, 36), "worst_arv_drop_pct": (0, 50),
    "worst_rehab_over_pct": (0, 200), "worst_extra_months": (0, 24),
}
EXPLAIN = {
    "capital_total": "All the cash you can put into deals: buying, closing and rehab.",
    "capital_source": "Your own cash, or an investor's. An investor's money costs her return "
                      "on every deal, so it is counted as a cost.",
    "investor_return_pct": "What the investor is owed for using her money.",
    "investor_return_basis": "Per deal: a flat % of the money used, however long it takes. "
                             "Per year: the % grows with the months the money is out.",
    "reserve_pct": "Kept back for surprises and never put into a deal. Running out of cash "
                   "mid-rehab is how flippers lose houses.",
    "contingency_pct": "Added to every rehab estimate, because rehabs nearly always cost more "
                       "than the first estimate.",
    "min_profit": "The least profit worth the risk and months of work. Below it, pass.",
    "min_margin_pct": "Profit as a share of the sale price. A thin margin is wiped out by one "
                      "surprise.",
    "months": "From buying to the sale closing. Every month costs holding and money.",
    "worst_arv_drop_pct": "Worst case: the house sells for this much less than the estimate.",
    "worst_rehab_over_pct": "Worst case: the rehab costs this much more than the estimate.",
    "worst_extra_months": "Worst case: it takes this many months longer.",
}
DECISIONS = {
    "GO": "The numbers work, even in the worst case, and the cash fits.",
    "CHECK FIRST": "The numbers work, but something they rest on isn't proven yet.",
    "NO-GO": "Pass. At this price the numbers don't protect you.",
    "NEED NUMBERS": "Jackson can't judge it yet: a sale price (ARV) or rehab is missing.",
}
NOT_A_PROMISE = ("No tool can promise a profit. This check stops deals whose numbers don't "
                 "work on these estimates; it can't see what the estimates miss. Confirm the "
                 "ARV with sold comps from an agent and the rehab with a contractor's bid.")
SHERIFF_TITLE = ("No lien or mortgage survives the sale. Jackson can't see that: get a title "
                 "search before you bid.")
STEP = 500


def _r(x: float) -> int:
    return int(round(x))


# --- settings (MemoryRecord versions; the newest active one counts) ---

def _row(db, tenant_id, key: str):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def _put(db, tenant_id, user_id, key: str, value: dict) -> None:
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=key, content=json.dumps(value), impact="low",
                        source_type="owner", created_by_user=user_id))
    db.flush()


def settings(db, tenant_id) -> dict:
    r = _row(db, tenant_id, SETTINGS_KEY)
    saved = json.loads(r.content) if r is not None else {}
    s = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    s["set"] = sorted(k for k in saved if k in DEFAULTS)
    return s


def save_settings(db, tenant_id, user_id, raw: dict) -> dict:
    """Only the keys sent change. Refuses a number outside its range."""
    from .flip import Refused

    r = _row(db, tenant_id, SETTINGS_KEY)
    saved = json.loads(r.content) if r is not None else {}
    for k, v in (raw or {}).items():
        if k not in DEFAULTS:
            continue
        if k == "capital_source":
            if v not in ("own", "investor"):
                raise Refused("capital_source: own or investor")
            saved[k] = v
        elif k == "investor_return_basis":
            if v not in ("per_deal", "per_year"):
                raise Refused("investor_return_basis: per_deal or per_year")
            saved[k] = v
        elif v is None or v == "":
            saved.pop(k, None)
        else:
            try:
                n = float(str(v).replace("$", "").replace(",", "").replace("%", ""))
            except ValueError:
                raise Refused(f"{k}: a number") from None
            lo, hi = LIMITS[k]
            if not lo <= n <= hi:
                raise Refused(f"{k}: between {lo:,} and {hi:,}")
            saved[k] = n
    _put(db, tenant_id, user_id, SETTINGS_KEY, saved)
    return settings(db, tenant_id)


# --- the capital: what's left to put into a new deal ---

def capital(db, tenant_id, s: dict | None = None) -> dict:
    """Total, what open deals already hold (the Flip Deal Desk's committed and deployed
    money, ADR-188), the reserve, and what's available for the next deal."""
    from . import flip

    s = s or settings(db, tenant_id)
    total = s["capital_total"]
    total_from = "your setting" if total is not None else None
    if total is None:
        total = flip.fund_total(db, tenant_id)
        total_from = "the investor fund on the Flip Deal Desk" if total is not None else None
    ds = flip.deals(db, tenant_id)
    open_ = [d for d in ds if d.get("stage") not in flip.CLOSED and (
        d.get("committed") or d.get("deployed"))]
    rows = [{"id": d["id"], "address": d["inputs"]["address"], "stage": d.get("stage"),
             "in_use": _r(max(d.get("committed") or 0, d.get("deployed") or 0))}
            for d in open_]
    in_use = sum(x["in_use"] for x in rows)
    if total is None:
        return {"set": False, "total": None, "in_use": in_use, "reserve": None,
                "available": None, "deals": rows, "source": s["capital_source"],
                "line": "Set how much cash you have to buy and rehab with, so Jackson can "
                        "stop you from overcommitting it.",
                "over": False}
    reserve = _r(total * s["reserve_pct"] / 100)
    available = _r(total - reserve - in_use)
    over = available < 0
    return {"set": True, "total": _r(total), "total_from": total_from, "in_use": in_use,
            "reserve": reserve, "available": available, "deals": rows,
            "source": s["capital_source"], "over": over,
            "line": (f"${available:,} available for a new deal: ${_r(total):,} total, "
                     f"${in_use:,} in open deals, ${reserve:,} kept in reserve."
                     + (" Over-committed: open deals hold more than you have." if over
                        else "")),
            "explain": [
                "Total: all the cash you can put into deals.",
                "In open deals: money already promised to or spent on deals that aren't sold.",
                f"Reserve: {s['reserve_pct']:g}% kept back for surprises, never committed.",
                "Available: what's left for the next deal. A deal that needs more is a NO-GO.",
            ]}


# --- the math at one price ---

def _pa(inp: dict, price: float) -> dict:
    from . import flip_research

    return flip_research.pa_defaults(inp.get("address") or "", inp.get("county"), price,
                                     inp.get("annual_tax"), None)


def _at(inp: dict, s: dict, price: float, arv: float, rehab: float, months: float) -> dict:
    """Every cost at this price, ARV, rehab and timeline, and what's left."""
    pa = _pa(inp, price)
    closing = price * pa["closing_buy_pct"] / 100
    cont = rehab * s["contingency_pct"] / 100
    holding = pa["holding_monthly"] * months
    selling = arv * pa["selling_pct"] / 100
    money = 0.0
    if s["capital_source"] == "investor":
        used = price + closing + rehab + cont + holding
        pct = s["investor_return_pct"] / 100
        money = used * pct * (months / 12 if s["investor_return_basis"] == "per_year" else 1)
    total = price + closing + rehab + cont + holding + money + selling
    return {"price": price, "closing": closing, "rehab": rehab, "contingency": cont,
            "holding": holding, "money": money, "selling": selling, "total": total,
            "profit": arv - total, "cash": price + closing + rehab + cont + holding,
            "pa": pa, "arv": arv, "months": months}


def _worst(inp: dict, s: dict, price: float) -> dict:
    """Sells lower, rehab (contingency included) ends at the estimate plus the overrun, and
    it takes longer."""
    rehab = inp["rehab"] * (1 + s["worst_rehab_over_pct"] / 100) / (
        1 + s["contingency_pct"] / 100)
    return _at(inp, s, price, inp["arv"] * (1 - s["worst_arv_drop_pct"] / 100), rehab,
               s["months"] + s["worst_extra_months"])


def _passes(inp: dict, s: dict, price: float, available: float | None) -> bool:
    e = _at(inp, s, price, inp["arv"], inp["rehab"], s["months"])
    if e["profit"] < s["min_profit"] or e["profit"] < inp["arv"] * s["min_margin_pct"] / 100:
        return False
    if _worst(inp, s, price)["profit"] < 0:
        return False
    return available is None or e["cash"] <= available


def max_offer(inp: dict, s: dict, available: float | None = None) -> int | None:
    """The highest price, in $500 steps, that passes all three checks; None if none does."""
    if not _passes(inp, s, 0, available):
        return None
    lo, hi = 0, int(inp["arv"]) // STEP + 1  # in $500 steps: lo passes, hi fails
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if _passes(inp, s, mid * STEP, available):
            lo = mid
        else:
            hi = mid
    return lo * STEP


def _solve(f, lo: float, hi: float) -> float:
    """The x in [lo, hi] where the decreasing f(x) crosses 0 (bisection)."""
    for _ in range(60):
        mid = (lo + hi) / 2
        if f(mid) >= 0:
            lo = mid
        else:
            hi = mid
    return lo


def _costs(e: dict, s: dict) -> list[dict]:
    pa = e["pa"]
    rows = [
        ("price", "Price", e["price"], "What you pay for the house."),
        ("closing", "Buying closing costs", e["closing"],
         f"{pa['closing_buy_pct']:g}% of the price: your half of the transfer tax plus title "
         "and settlement."),
        ("rehab", "Rehab estimate", e["rehab"], "The repair estimate for this house."),
        ("contingency", "Rehab contingency", e["contingency"],
         f"{s['contingency_pct']:g}% on top of the rehab, for what the estimate misses."),
        ("holding", "Holding costs", e["holding"],
         f"${pa['holding_monthly']:,} a month for {e['months']:g} months: insurance, utilities "
         "and property tax while you own it."),
    ]
    if s["capital_source"] == "investor":
        basis = ("flat for the deal" if s["investor_return_basis"] == "per_deal"
                 else f"a year, for {e['months']:g} months")
        rows.append(("money", "Investor's return", e["money"],
                     f"{s['investor_return_pct']:g}% {basis} on the money used to buy, close, "
                     "rehab and hold."))
    rows.append(("selling", "Selling costs", e["selling"],
                 f"{pa['selling_pct']:g}% of the sale price: agent commission, your half of "
                 "the transfer tax and the seller's closing costs."))
    return [{"key": k, "label": lab, "amount": _r(v), "what": w} for k, lab, v, w in rows]


def guard(inp: dict, s: dict, cap: dict | None = None) -> dict:
    """The answer for one deal. inp: address, county, price (None at an auction: then the
    max offer is the bid limit), arv, rehab, arv_confidence, arv_source, rehab_source,
    sheriff (bool), annual_tax."""
    available = cap["available"] if cap and cap.get("set") else None
    missing = [w for k, w in (("arv", "the sale price after repairs (ARV)"),
                              ("rehab", "the rehab estimate")) if not inp.get(k)]
    base = {"address": inp.get("address"), "not_a_promise": NOT_A_PROMISE,
            "settings": {k: s[k] for k in DEFAULTS}, "capital": cap}
    if missing:
        return {**base, "decision": "NEED NUMBERS", "means": DECISIONS["NEED NUMBERS"],
                "reasons": ["Missing: " + " and ".join(missing) + "."],
                "max_offer": None, "costs": [], "must_be_true": [], "missing": missing}
    mo = max_offer(inp, s, available)
    mo_numbers = max_offer(inp, s, None)  # what the numbers allow, cash aside
    price = inp.get("price")
    at = price if price is not None else (mo if mo is not None else mo_numbers)
    e = _at(inp, s, at or 0, inp["arv"], inp["rehab"], s["months"])
    w = _worst(inp, s, at or 0)
    margin = e["profit"] / inp["arv"] * 100
    reasons, unproven = [], []
    if mo_numbers is None:
        reasons.append("No price works: even at $0 the profit, margin or worst case fails.")
    if price is not None:
        if e["profit"] < 0:
            reasons.append(f"At this price you lose ${_r(-e['profit']):,}.")
        elif e["profit"] < s["min_profit"]:
            reasons.append(f"Profit ${_r(e['profit']):,} is under your "
                           f"${_r(s['min_profit']):,} minimum.")
        if 0 <= e["profit"] and margin < s["min_margin_pct"]:
            reasons.append(f"Margin {margin:.1f}% is under your {s['min_margin_pct']:g}% "
                           "minimum.")
        if w["profit"] < 0:
            reasons.append(f"Worst case loses ${_r(-w['profit']):,}.")
        if mo_numbers is not None and price > mo_numbers:
            reasons.append(f"Price ${_r(price):,} is over the ${mo_numbers:,} max offer.")
    if available is not None and at is not None and e["cash"] > available:
        reasons.append(f"Needs ${_r(e['cash']):,} cash; only ${available:,} is available "
                       "after open deals and your reserve.")
    conf = inp.get("arv_confidence")
    if conf not in ("high",):
        unproven.append("The ARV isn't confirmed by recent sold comps"
                        + (f" (confidence: {conf})" if conf else "") + ".")
    if "bid" not in str(inp.get("rehab_source") or "").lower():
        unproven.append("The rehab is an estimate, not a contractor's bid.")
    if inp.get("sheriff"):
        unproven.append("Title isn't searched: a lien could survive the sheriff sale.")
    if available is None:
        unproven.append("Your capital isn't set, so Jackson can't check the cash fits.")
    if reasons:
        decision = "NO-GO"
    elif unproven:
        decision = "CHECK FIRST"
    else:
        decision = "GO"
    monthly = e["pa"]["holding_monthly"] + (
        e["money"] / s["months"] if s["investor_return_basis"] == "per_year" else 0)
    must = []
    if at is not None:
        be = _solve(lambda a: _at(inp, s, at, a, inp["rehab"], s["months"])["total"] - a,
                    0, inp["arv"] * 2)
        rehab_cap = _solve(lambda r: _at(inp, s, at, inp["arv"], r, s["months"])["profit"]
                           - s["min_profit"], 0, inp["arv"])
        must = [
            f"You pay no more than ${mo:,}." if mo is not None else
            "No price works at your cash and minimums.",
            f"It sells for at least ${_r(be):,} to break even (estimate ${_r(inp['arv']):,}).",
            f"Rehab stays under ${_r(rehab_cap * (1 + s['contingency_pct'] / 100)):,} with "
            f"contingency (estimate ${_r(inp['rehab'] + e['contingency']):,}) to keep your "
            f"${_r(s['min_profit']):,} profit.",
            f"Bought, fixed and sold in {s['months']:g} months; each extra month costs about "
            f"${_r(monthly):,}.",
        ]
        if inp.get("sheriff"):
            must.append(SHERIFF_TITLE)
        if conf != "high":
            must.append("Recent sold comps back up the ARV: export homes sold nearby from "
                        "PropStream or Propwire and load the file on this deal.")
    return {**base, "decision": decision, "means": DECISIONS[decision],
            "reasons": reasons + ([] if reasons else unproven),
            "unproven": unproven, "missing": [],
            "price_used": _r(at) if at is not None else None,
            "price_is": ("the price" if price is not None else
                         "your max bid (no price yet)"),
            "max_offer": mo, "max_offer_numbers_only": mo_numbers,
            "costs": _costs(e, s), "all_in": _r(e["total"] - e["selling"]),
            "total_cost": _r(e["total"]), "arv": _r(inp["arv"]),
            "arv_source": inp.get("arv_source"), "rehab_source": inp.get("rehab_source"),
            "profit": _r(e["profit"]), "margin_pct": round(margin, 1),
            "cash_needed": _r(e["cash"]),
            "worst": {"profit": _r(w["profit"]), "arv": _r(w["arv"]),
                      "rehab": _r(w["rehab"] + w["contingency"]), "months": w["months"],
                      "line": (f"Worst case (sells {s['worst_arv_drop_pct']:g}% lower, rehab "
                               f"{s['worst_rehab_over_pct']:g}% over, "
                               f"{s['worst_extra_months']:g} months longer): "
                               + (f"profit ${_r(w['profit']):,}." if w["profit"] >= 0 else
                                  f"you lose ${_r(-w['profit']):,}."))},
            "must_be_true": must}


# --- leads ---

def inputs_for_lead(db, tenant_id, ld: dict, v: dict) -> dict:
    """The guard's inputs from a lead and its verdict; a comps file (PropStream, Propwire or
    an agent's MLS export; ADR-236/237) replaces the ARV when it has enough sold comps."""
    from . import re_diligence

    n = v.get("numbers") or {}
    arv = (n.get("arv") or {}).get("value") or ld.get("arv")
    arv_src = (n.get("arv") or {}).get("source") or ld.get("arv_is")
    conf = v.get("confidence")
    agent = re_diligence.agent_arv(db, tenant_id, ld["id"], ld.get("sqft"))
    if agent:
        arv, arv_src, conf = agent["value"], agent["source"], agent["confidence"]
    sheriff = any("sheriff" in str(x).lower() for x in ld.get("sources") or [])
    return {"address": ld["address"], "county": ld.get("county"), "price": ld.get("price"),
            "arv": arv, "rehab": (n.get("rehab") or {}).get("value") or ld.get("rehab"),
            "arv_confidence": conf, "arv_source": arv_src,
            "rehab_source": (n.get("rehab") or {}).get("source") or ld.get("rehab_is"),
            "sheriff": sheriff, "annual_tax": ld.get("annual_tax")}


ORDER = {"GO": 0, "CHECK FIRST": 1, "NEED NUMBERS": 2, "NO-GO": 3}


def deals(db, tenant_id, today: date | None = None) -> dict:
    """Every live lead with its guard answer, GO first."""
    from . import re_hub, re_verdict

    s = settings(db, tenant_id)
    cap = capital(db, tenant_id, s)
    rows = []
    for ld in re_hub.hub(db, tenant_id, today)["leads"]:
        if ld.get("status") == "dismissed":
            continue
        v = re_verdict.for_lead(ld, today)
        g = guard(inputs_for_lead(db, tenant_id, ld, v), s, cap)
        rows.append({"lead_id": ld["id"], "address": ld["address"],
                     "county": ld.get("county"), "sale_date": ld.get("sale_date"),
                     "price": ld.get("price"), "grade": v.get("grade"),
                     "deal_score": v.get("deal_score"), "call": v["call"],
                     "decision": g["decision"], "means": g["means"],
                     "reason": (g["reasons"] or [g["means"]])[0],
                     "max_offer": g.get("max_offer"), "profit": g.get("profit"),
                     "worst": (g.get("worst") or {}).get("profit"),
                     "cash_needed": g.get("cash_needed")})
    rows.sort(key=lambda r: (ORDER[r["decision"]], -(r["profit"] or -10**9)))
    counts = {k: sum(1 for r in rows if r["decision"] == k) for k in ORDER}
    return {"deals": rows, "counts": counts, "capital": cap, "settings": s,
            "decisions": DECISIONS, "not_a_promise": NOT_A_PROMISE}


def for_lead(db, tenant_id, lead_id: str, today: date | None = None) -> dict:
    from . import re_hub, re_verdict

    ld = next((x for x in re_hub.hub(db, tenant_id, today)["leads"] if x["id"] == lead_id),
              None)
    if ld is None:
        raise KeyError(lead_id)
    s = settings(db, tenant_id)
    v = re_verdict.for_lead(ld, today)
    return {"lead": {k: ld.get(k) for k in ("id", "address", "county", "price", "sale_date",
                                            "judgment", "sqft", "sources", "status")},
            "verdict": {k: v.get(k) for k in ("call", "line", "grade", "deal_score",
                                              "offers", "next_steps")},
            "guard": guard(inputs_for_lead(db, tenant_id, ld, v), s, capital(db, tenant_id, s))}

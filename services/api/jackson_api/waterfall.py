"""ADR-207: the investor waterfall for Jackson's deal structure.

The investor's LLC funds purchase + rehab + the Jackson sourcing service fee (ADR-212):
what Steady's service company charges her for using Jackson to find and analyze a deal she
buys herself. No contract is assigned or sold to her. The fee is a line item off the top;
the rest buys and rehabs the house. At the sale, after selling and
holding costs, she gets her money back plus a flat return % (per deal, editable); the team
keeps the rest, plus the fee it already took. Steady and Akeem personally guarantee her
payback, so the downside table shows what they would owe her out of pocket.

Every number here is a projection from Steady's own estimates. Defaults are labelled
"Steady to set, estimate": nothing is a promise, and no number is invented.
"""

from __future__ import annotations

import json

from sqlalchemy import select

from .flip import Refused, _num
from .models import MemoryRecord

EST = "Steady to set, estimate"
PROJECTED = ("Projected from our own estimates, not a promise of any return. Costs, timing "
             "and the sale price can come in differently.")
FEE_NAME = "Jackson sourcing service fee"
FEE_NOTE = ("Jackson sourcing service fee: what Steady's service company charges the investor "
            "for using Jackson to find and analyze a deal she buys herself. No contract is "
            "assigned or sold to her. A line item off the top, disclosed to her up front; "
            "its size varies per deal (the schedule, editable).")
LICENSING_NOTE = ("Licensing treatment of a per-deal sourcing fee depends on how it is "
                  "structured; confirm with Akeem.")
EARNED = {"analysis": "when Jackson delivers the deal analysis",
          "approval": "when the investor approves the deal",
          "closing": "at closing"}
FINANCING_NOTE = ("Buyers using a mortgage often need 30-45 days from contract to closing on "
                  "their own, so a 60-day plan leaves little room. Check the plan against "
                  "Akeem's comps (days on market) and your contractor's real availability.")

# --- fee schedule (ADR-207 C1) ---
FEE_DEFAULTS = {"fee_pct_of_spread": 10.0, "fee_floor": 5_000.0, "fee_cap": 20_000.0}

# --- return tiers (C2): flat % by risk (rehab scope), adjusted for timeline and size ---
TIER_DEFAULTS = {
    "by_scope": {"cosmetic": 12.0, "mid": 15.0, "heavy": 18.0},
    "per_extra_30_days": 1.0,     # added for each 30 days planned past 60
    "large_deal_over": 200_000.0,  # funds required above this...
    "large_deal_adjust": -1.0,     # ...take this many points off
}

# --- timeline (C3): days per stage, by scope ---
STAGE_DAYS = {
    "close": (10, 14),
    "rehab": {"cosmetic": (14, 21), "mid": (25, 30), "heavy": (60, 120)},
    "sell": (20, 30),  # list, accept an offer, buyer's closing
}
DEFAULT_DAYS = 60
SENSITIVITY_DAYS = (45, 60, 90, 120)
DOWNSIDE = (5, 10, 15)

COST_PAYERS = ("sale", "team", "investor")
DEFAULTS = {
    "return_pct": None,  # None: from the tier table
    "days": DEFAULT_DAYS,
    "commission_pct": 5.0,       # agent commission on the sale, % of sale
    "transfer_tax_pct": 1.0,     # seller's share of PA realty transfer tax, % of sale
    "closing_sell": 1_500.0,     # seller's other closing costs
    "closing_buy": 0.0,          # buyer's closing costs (funded by her if entered)
    "taxes_annual": 0.0,
    "insurance_annual": 0.0,
    "utilities_monthly": 0.0,
    "costs_paid_by": "sale",
    "overrun_pct": 15.0,
    "min_team_profit": 20_000.0,
    "investor_min_return_pct": None,
    "scope": "mid",
}
DEFAULT_WHY = {
    "commission_pct": "a common listing + buyer agent total; Akeem's actual rate goes here",
    "transfer_tax_pct": "PA is 1% state plus a local rate, usually split buyer/seller; "
                        "Philadelphia's local rate is much higher",
    "closing_sell": "title, settlement and misc. seller costs",
    "costs_paid_by": "paid from the sale proceeds ahead of team profit",
    "overrun_pct": "rehab commonly runs over; this shows the hit",
    "min_team_profit": "the least the team wants to make on a deal",
}


def _r(x: float) -> int:
    return int(round(x))


def clean(raw: dict) -> dict:
    """The waterfall inputs, validated. purchase, rehab and sale price are required."""
    w = {"purchase": _num(raw.get("purchase"), "purchase", 1),
         "rehab": _num(raw.get("rehab"), "rehab"),
         "sale_price": _num(raw.get("sale_price"), "sale_price", 1),
         "fee": _num(raw.get("fee"), "fee", 0, 1_000_000)}
    for k in ("purchase", "rehab", "sale_price"):
        if w[k] is None:
            raise Refused(f"{k}: required (your estimate)")
    for k, d in DEFAULTS.items():
        v = raw.get(k)
        if k == "costs_paid_by":
            w[k] = v or d
            if w[k] not in COST_PAYERS:
                raise Refused("costs_paid_by: sale, team or investor")
        elif k == "scope":
            w[k] = v or d
            if w[k] not in STAGE_DAYS["rehab"]:
                raise Refused("scope: cosmetic, mid or heavy")
        elif k == "days":
            w[k] = _num(v, "days", 15, 730) or d
        elif k.endswith("_pct"):
            w[k] = _num(v, k, 0, 100) if v not in (None, "") else d
        else:
            w[k] = _num(v, k) if v not in (None, "") else d
    for k, d in FEE_DEFAULTS.items():
        v = raw.get(k)
        w[k] = (_num(v, k, 0, 100) if k.endswith("spread") else _num(v, k)) \
            if v not in (None, "") else d
    if w["fee_floor"] > w["fee_cap"]:
        raise Refused("fee_floor: at or under the fee cap")
    w["tiers"] = raw.get("tiers") or TIER_DEFAULTS
    return w


def suggested_fee(purchase, rehab, arv, pct=10.0, floor=5_000.0, cap=20_000.0) -> dict:
    spread = arv - purchase - rehab
    raw = max(spread, 0) * pct / 100
    fee = min(max(raw, floor), cap)
    why = (f"{pct:g}% of the projected spread (${_r(spread):,})"
           + (f", raised to the ${_r(floor):,} floor" if raw < floor else "")
           + (f", capped at ${_r(cap):,}" if raw > cap else ""))
    return {"fee": _r(fee), "spread": _r(spread), "why": why, "label": EST}


def tier_return(scope: str, days: float, funds: float, tiers: dict | None = None) -> dict:
    t = tiers or TIER_DEFAULTS
    base = t["by_scope"][scope]
    extra = max(0, -(-(days - 60) // 30)) * t["per_extra_30_days"] if days > 60 else 0
    size = t["large_deal_adjust"] if funds > t["large_deal_over"] else 0
    pct = max(base + extra + size, 0)
    parts = [f"{scope} rehab {base:g}%"]
    if extra:
        parts.append(f"+{extra:g} for {days:g} days")
    if size:
        parts.append(f"{size:+g} for a deal over ${_r(t['large_deal_over']):,}")
    return {"pct": pct, "why": ", ".join(parts), "label": EST}


def timeline(scope: str, days: float) -> dict:
    lo = STAGE_DAYS["close"][0] + STAGE_DAYS["rehab"][scope][0] + STAGE_DAYS["sell"][0]
    hi = STAGE_DAYS["close"][1] + STAGE_DAYS["rehab"][scope][1] + STAGE_DAYS["sell"][1]
    fits = scope in ("cosmetic", "mid")
    return {"stages": [
        {"stage": "Close the purchase", "days": list(STAGE_DAYS["close"])},
        {"stage": f"Rehab ({scope})", "days": list(STAGE_DAYS["rehab"][scope])},
        {"stage": "List, accept an offer, buyer's closing", "days": list(STAGE_DAYS["sell"])}],
        "total": [lo, hi], "planned_days": days, "target": "45-60 days",
        "fits_60": fits,
        "fit": ("FITS 60 DAYS: a cosmetic scope usually does." if scope == "cosmetic" else
                "FITS 60 DAYS only if it runs tight: a mid scope is about "
                f"{lo}-{hi} days." if scope == "mid" else
                f"Unlikely to fit 60 days: a heavy rehab runs about {lo}-{hi} days."),
        "warning": FINANCING_NOTE}


def _holding(w: dict, days: float) -> float:
    return ((w["taxes_annual"] + w["insurance_annual"]) * days / 365
            + w["utilities_monthly"] * days / 30)


def _run(w: dict, fee: float, ret: float, sale: float, days: float,
         rehab: float | None = None) -> dict:
    """One pass of the waterfall. Everything else is this function with other inputs."""
    rehab = w["rehab"] if rehab is None else rehab
    holding = _holding(w, days)
    by_her = w["costs_paid_by"] == "investor"
    funds = w["purchase"] + w["rehab"] + fee + w["closing_buy"] + (holding if by_her else 0)
    overrun = rehab - w["rehab"]  # over the funded rehab: the team pays it
    pct_cost = w["commission_pct"] + w["transfer_tax_pct"]
    selling = sale * pct_cost / 100 + w["closing_sell"]
    payout = funds * (1 + ret / 100)
    # sale proceeds: selling costs first, then holding (if not already funded), then her
    after_costs = sale - selling - (0 if by_her else holding)
    to_her = min(max(after_costs, 0), payout)
    shortfall = payout - to_her  # Steady and Akeem's personal guarantee covers this
    left = after_costs - to_her
    team = left - shortfall + fee - overrun
    return {"funds": funds, "holding": holding, "selling": selling, "payout": payout,
            "return_usd": payout - funds, "after_costs": after_costs, "shortfall": shortfall,
            "team_gross": sale - payout + fee, "team": team, "overrun": overrun}


def _breakeven(w: dict, fee: float, ret: float, days: float, with_fee: bool) -> int:
    """The sale price where her payout is exactly covered (with_fee: where the team's
    profit, fee included, is exactly zero)."""
    r = _run(w, fee, ret, w["sale_price"], days)
    hold = 0 if w["costs_paid_by"] == "investor" else r["holding"]
    need = r["payout"] + w["closing_sell"] + hold - (fee if with_fee else 0)
    return _r(need / (1 - (w["commission_pct"] + w["transfer_tax_pct"]) / 100))


def solver(w: dict, fee: float, days: float) -> dict:
    """Team profit over return % x fee, the highest return that keeps the team at its
    minimum, and the best mix."""
    mn = w["min_team_profit"]
    rets = [8, 10, 12, 14, 15, 16, 18, 20]
    lo, hi = w["fee_floor"], w["fee_cap"]
    fees = sorted({_r(lo), _r(lo + (hi - lo) / 3), _r(lo + 2 * (hi - lo) / 3), _r(hi),
                   _r(fee)})
    grid = [{"fee": f, "cells": [{"return_pct": r,
                                  "team": _r(_run(w, f, r, w["sale_price"], days)["team"])}
                                 for r in rets]} for f in fees]
    # team(r) is linear in r: solve for the max return keeping team >= minimum
    t0 = _run(w, fee, 0, w["sale_price"], days)
    t1 = _run(w, fee, 1, w["sale_price"], days)
    slope = t0["team"] - t1["team"]  # team dollars per return point
    max_ret = (t0["team"] - mn) / slope if slope > 0 else None
    floor_ret = w["investor_min_return_pct"] or 0
    best = None
    for row in grid:
        for c in row["cells"]:
            if c["team"] >= mn and c["return_pct"] >= floor_ret:
                key = (c["return_pct"], row["fee"])
                if best is None or key > (best["return_pct"], best["fee"]):
                    best = {"return_pct": c["return_pct"], "fee": row["fee"],
                            "team": c["team"]}
    return {"grid": grid, "returns": rets, "min_team_profit": _r(mn),
            "max_return_pct": None if max_ret is None else round(max(max_ret, 0), 1),
            "max_return_why": (f"At a ${_r(fee):,} fee, each return point costs the team "
                               f"${_r(slope):,}; above this the team makes under "
                               f"${_r(mn):,}."),
            "best": best,
            "best_why": ("The highest return for her that still keeps the team at its "
                         "minimum, then the largest fee (cash at closing, before any sale "
                         "risk). A bigger fee also grows her principal, so it costs the team "
                         "fee x return % at the sale." if best else
                         "No mix on the grid keeps the team at its minimum."),
            "label": EST}


def compute(w: dict) -> dict:
    sug = suggested_fee(w["purchase"], w["rehab"], w["sale_price"], w["fee_pct_of_spread"],
                        w["fee_floor"], w["fee_cap"])
    fee = w["fee"] if w["fee"] is not None else sug["fee"]
    days = w["days"]
    funds0 = w["purchase"] + w["rehab"] + fee + w["closing_buy"]
    tier = tier_return(w["scope"], days, funds0, w["tiers"])
    ret = w["return_pct"] if w["return_pct"] is not None else tier["pct"]
    r = _run(w, fee, ret, w["sale_price"], days)
    annual = ret * 365 / days
    spread = sug["spread"]
    warnings = []
    if r["team"] < w["min_team_profit"]:
        warnings.append(f"Team profit after costs (${_r(r['team']):,}) is under your "
                        f"${_r(w['min_team_profit']):,} minimum.")
    if fee / r["funds"] > 0.10:
        warnings.append(f"The fee is {fee / r['funds'] * 100:.1f}% of her money in: a large "
                        "share she may push back on.")
    if w["investor_min_return_pct"] is not None and ret < w["investor_min_return_pct"]:
        warnings.append(f"Her {ret:g}% is under the {w['investor_min_return_pct']:g}% she "
                        "wants: unattractive to her.")
    if annual > 30:
        warnings.append(f"A flat {ret:g}% over {days:g} days is about {annual:.0f}% a year "
                        f"(simple): very high for her money. It costs the team "
                        f"${_r(r['return_usd']):,} on this deal.")
    if r["team"] <= 0:
        warnings.append("The team loses money on these estimates.")
    if not (w["taxes_annual"] or w["insurance_annual"] or w["utilities_monthly"]):
        warnings.append("Holding costs (taxes, insurance, utilities) are not entered: counted "
                        "as $0, which makes the deal look better than it is.")
    over = _run(w, fee, ret, w["sale_price"], days, w["rehab"] * (1 + w["overrun_pct"] / 100))
    downside = []
    for p in DOWNSIDE:
        s = w["sale_price"] * (1 - p / 100)
        x = _run(w, fee, ret, s, days)
        downside.append({"drop_pct": p, "sale_price": _r(s), "to_her": _r(x["payout"] -
                                                                          x["shortfall"]),
                         "her_paid_in_full": x["shortfall"] <= 0,
                         "guarantee_owed": _r(x["shortfall"]), "team": _r(x["team"])})
    sens = []
    for d in SENSITIVITY_DAYS:
        x = _run(w, fee, ret, w["sale_price"], d)
        sens.append({"days": d, "holding": _r(x["holding"]),
                     "annualized_pct": round(ret * 365 / d, 1), "team": _r(x["team"])})
    return {
        "inputs": {k: w[k] for k in DEFAULTS} | {"purchase": _r(w["purchase"]),
                                                 "rehab": _r(w["rehab"]),
                                                 "sale_price": _r(w["sale_price"])},
        "defaults_why": DEFAULT_WHY,
        "fee": {"amount": _r(fee), "is": "your number" if w["fee"] is not None else
                "suggested", "suggested": sug,
                "pct_of_funded": round(fee / r["funds"] * 100, 1),
                "pct_of_spread": round(fee / spread * 100, 1) if spread > 0 else None,
                "schedule": {k: w[k] for k in FEE_DEFAULTS}, "schedule_label": EST,
                "name": FEE_NAME, "note": FEE_NOTE,
                "licensing_note": LICENSING_NOTE},
        "return": {"pct": ret, "is": "your number" if w["return_pct"] is not None else
                   "tier default", "tier": tier, "usd": _r(r["return_usd"]),
                   "annualized_simple_pct": round(annual, 1),
                   "very_high": annual > 30, "flat": True},
        "funds_required": _r(r["funds"]), "fee_off_top": _r(fee),
        "net_deployed": _r(r["funds"] - fee),
        "investor_payout": _r(r["payout"]),
        "team_gross": _r(r["team_gross"]),
        "costs": {"selling": _r(r["selling"]), "holding": _r(r["holding"]),
                  "paid_by": w["costs_paid_by"],
                  "paid_by_words": {"sale": "from the sale proceeds, ahead of team profit",
                                    "team": "by the team during the hold, then from the "
                                            "sale proceeds",
                                    "investor": "funded by her up front (added to her "
                                                "principal, so she earns her return on "
                                                "them)"}[w["costs_paid_by"]]},
        "team_profit": _r(r["team"]),
        "breakeven": {"her_payback": _breakeven(w, fee, ret, days, False),
                      "team_zero": _breakeven(w, fee, ret, days, True)},
        "overrun": {"pct": w["overrun_pct"], "extra": _r(over["overrun"]),
                    "team_profit": _r(over["team"]),
                    "who_pays": "the team (her funded rehab is fixed)"},
        "downside": downside,
        "guarantee": "Steady and Akeem personally guarantee her payback: any shortfall "
                     "below is theirs to pay. [LAWYER-VERIFY the guarantee wording.]",
        "timeline": timeline(w["scope"], days),
        "sensitivity": sens,
        "solver": solver(w, fee, days),
        "warnings": warnings,
        "thin": r["team"] < w["min_team_profit"],
        "projected": PROJECTED,
    }


WF_KEYS = ("fee", "return_pct", "days", "scope", "commission_pct", "transfer_tax_pct",
           "closing_sell", "taxes_annual", "insurance_annual", "utilities_monthly",
           "costs_paid_by", "overrun_pct", "min_team_profit", "fee_pct_of_spread",
           "fee_floor", "fee_cap")
SETTINGS_KEY = "flip:wf:settings"
SETTING_KEYS = ("fee_pct_of_spread", "fee_floor", "fee_cap", "min_team_profit")


def from_deal(d: dict, settings: dict | None = None) -> dict:
    """Waterfall inputs from a Deal Desk deal: purchase = offer (else asking), sale = ARV,
    buying closing (funded by her), the deal's typed `wf` values, then Steady's saved
    defaults (fee schedule, tiers, minimum team profit). A typed selling % or monthly
    holding is used when the waterfall's own fields are blank."""
    price = d.get("offer_price") if d.get("offer_price") is not None else d["asking_price"]
    wf = {k: v for k, v in (d.get("wf") or {}).items() if v not in (None, "")}
    st = settings if settings is not None else (d.get("wf_settings") or {})
    raw = {"purchase": price, "rehab": d["rehab"], "sale_price": d["arv"],
           "closing_buy": d.get("closing_buy") or 0,
           "investor_min_return_pct": d.get("investor_min_return_pct"),
           **{k: st[k] for k in SETTING_KEYS if st.get(k) is not None}, **wf}
    if st.get("tiers"):
        raw["tiers"] = st["tiers"]
    if "commission_pct" not in wf and d.get("selling_pct"):
        raw.update(commission_pct=d["selling_pct"], transfer_tax_pct=0, closing_sell=0)
    if not any(k in wf for k in ("taxes_annual", "insurance_annual", "utilities_monthly")) \
            and d.get("holding_monthly"):
        raw["utilities_monthly"] = d["holding_monthly"]
    if "days" not in wf and d.get("months"):
        raw["days"] = round(d["months"] * 30.4)
    return clean(raw)


def clean_settings(raw: dict) -> dict:
    out = {}
    for k in SETTING_KEYS:
        if raw.get(k) not in (None, ""):
            out[k] = _num(raw[k], k, 0, 100) if k.endswith("spread") else _num(raw[k], k)
    if out.get("fee_floor") is not None and out.get("fee_cap") is not None and \
            out["fee_floor"] > out["fee_cap"]:
        raise Refused("fee_floor: at or under the fee cap")
    t = raw.get("tiers") or {}
    if t:
        by = t.get("by_scope") or {}
        tiers = {"by_scope": {s: _num(by.get(s, TIER_DEFAULTS["by_scope"][s]), f"tier {s}",
                                      0, 100) for s in TIER_DEFAULTS["by_scope"]},
                 "per_extra_30_days": _num(t.get("per_extra_30_days",
                                                 TIER_DEFAULTS["per_extra_30_days"]),
                                           "per_extra_30_days", 0, 20),
                 "large_deal_over": _num(t.get("large_deal_over",
                                               TIER_DEFAULTS["large_deal_over"]),
                                         "large_deal_over"),
                 "large_deal_adjust": _num(t.get("large_deal_adjust",
                                                 TIER_DEFAULTS["large_deal_adjust"]),
                                           "large_deal_adjust", -20, 20)}
        out["tiers"] = tiers
    return out


def settings(db, tenant_id) -> dict:
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == SETTINGS_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))
    return json.loads(r.content) if r is not None else {}


def settings_view(db, tenant_id) -> dict:
    st = settings(db, tenant_id)
    return {"saved": st, "effective": {
        **{k: st.get(k, FEE_DEFAULTS.get(k, DEFAULTS.get(k))) for k in SETTING_KEYS},
        "tiers": st.get("tiers") or TIER_DEFAULTS}, "label": EST,
        "why": "Defaults for every new or re-saved deal. Each deal can override its fee "
               "and return %."}


def save_settings(db, tenant_id, user_id, raw: dict) -> dict:
    new = {**settings(db, tenant_id), **clean_settings(raw)}
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == SETTINGS_KEY,
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=SETTINGS_KEY, content=json.dumps(new),
                        impact="low", source_type="owner", created_by_user=user_id))
    db.flush()
    return settings_view(db, tenant_id)

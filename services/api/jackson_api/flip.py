"""ADR-186: the Flip Deal Desk. Pennsylvania fix-and-flip deals, analyzed from the numbers
Steady and Akeem type in.

Rule Zero: every input is THEIR estimate and is labelled so. Jackson never invents a comp,
an ARV, a rehab number or a price, and never calls a deal good. A cost they leave blank
counts as $0 and is flagged, because a blank makes a deal look better than it is.

Each deal shows:
- the max allowable offer two ways: the 70% rule (70% of ARV minus rehab) and
  profit-first (ARV minus every cost minus their target profit);
- the total cost, projected profit, margin, and ROI on the cash in the deal;
- the investor's projected return % on her money (her split of the profit, or her
  interest and points), plus the annualized figure;
- flags for thin or losing deals.

Research and drafts only: nothing is offered, sent, signed, bought or charged.
"""

import json
import uuid

from sqlalchemy import select

from .models import MemoryRecord

KEY = "flip:deal:"
STAGES = ("found", "analyzing", "offer", "under_contract", "rehab", "listed", "sold", "dead")
STAGE_WORDS = {"found": "Found", "analyzing": "Analyzing", "offer": "Offer made",
               "under_contract": "Under contract", "rehab": "Rehab", "listed": "Listed",
               "sold": "Sold", "dead": "Passed / dead"}
MONEY = ("asking_price", "offer_price", "arv", "rehab", "closing_buy", "holding_monthly",
         "extra_costs", "investor_capital", "target_profit")
PCT = ("selling_pct", "investor_split_pct", "investor_rate_pct", "investor_points_pct",
       "investor_min_return_pct")
DEFAULT_TARGET_PCT = 15  # of ARV: a common flipper rule of thumb, shown as a default to change
ESTIMATE = "Your estimate"
PA_NOTE = ("Pennsylvania realty transfer tax is 1% state plus a local rate that varies by "
           "municipality (much higher in Philadelphia and Pittsburgh); the agreement says who "
           "pays it. Put your share in closing costs.")
NOT_ADVICE = ("Projections from your own estimates, not a promise of any return. Real costs, "
              "timelines and sale prices can differ, and money can be lost.")


class Refused(ValueError):
    pass


def _num(v, name: str, lo: float = 0, hi: float = 100_000_000) -> float | None:
    if v is None or v == "":
        return None
    try:
        x = float(str(v).replace(",", "").replace("$", "").replace("%", "").strip())
    except ValueError:
        raise Refused(f"{name}: a number") from None
    if not lo <= x <= hi:
        raise Refused(f"{name}: between {lo:,.0f} and {hi:,.0f}")
    return x


def clean(raw: dict) -> dict:
    """The deal as typed, validated. Required: address, asking price, ARV, rehab."""
    d = {"address": " ".join(str(raw.get("address") or "").split())[:200],
         "notes": str(raw.get("notes") or "").strip()[:2000],
         "rehab_scope": str(raw.get("rehab_scope") or "").strip()[:2000],
         "source": " ".join(str(raw.get("source") or "").split())[:200],
         "investor_terms": raw.get("investor_terms") or "split"}
    if len(d["address"]) < 5:
        raise Refused("address: the property's street address")
    if d["investor_terms"] not in ("split", "interest"):
        raise Refused("investor_terms: split or interest")
    for k in MONEY:
        d[k] = _num(raw.get(k), k)
    for k in PCT:
        d[k] = _num(raw.get(k), k, 0, 100)
    d["months"] = _num(raw.get("months"), "months", 0, 60)
    for k in ("asking_price", "arv", "rehab"):
        if d[k] is None:
            raise Refused(f"{k}: required (your estimate)")
    if d["arv"] <= 0:
        raise Refused("arv: more than 0")
    return d


def _r(x: float) -> int:
    return int(round(x))


def analyze(d: dict) -> dict:
    """The numbers, from the user's estimates only."""
    arv, rehab = d["arv"], d["rehab"]
    price = d["offer_price"] if d["offer_price"] is not None else d["asking_price"]
    months = d["months"] or 0
    closing = d["closing_buy"] or 0
    holding = (d["holding_monthly"] or 0) * months
    selling = arv * (d["selling_pct"] or 0) / 100
    extra = d["extra_costs"] or 0
    capital = d["investor_capital"] if d["investor_capital"] is not None else (
        price + closing + rehab + holding)
    interest = d["investor_terms"] == "interest"
    financing = 0.0
    if interest:
        financing = (capital * (d["investor_rate_pct"] or 0) / 100 * months / 12
                     + capital * (d["investor_points_pct"] or 0) / 100)
    total = price + closing + rehab + holding + selling + extra + financing
    profit = arv - total
    if interest:
        inv_profit, team_profit = financing, profit
    else:
        inv_profit = profit * (d["investor_split_pct"] or 0) / 100
        team_profit = profit - inv_profit
    inv_pct = inv_profit / capital * 100 if capital else None
    target = d["target_profit"] if d["target_profit"] is not None else (
        arv * DEFAULT_TARGET_PCT / 100)
    mao70 = 0.70 * arv - rehab
    mao_pf = arv - target - rehab - closing - holding - selling - extra - financing

    missing = [w for k, w in (
        ("closing_buy", "buying closing costs"), ("holding_monthly", "monthly holding costs"),
        ("months", "timeline (months)"), ("selling_pct", "selling costs %"))
        if not d[k]]
    if not interest and d["investor_split_pct"] is None:
        missing.append("the investor's profit split %")
    if interest and d["investor_rate_pct"] is None:
        missing.append("the investor's interest rate %")
    flags = []
    if profit <= 0:
        flags.append(f"Loses money on these estimates (${_r(profit):,}).")
    if price > mao70:
        flags.append(f"Price ${_r(price):,} is above the 70% rule max (${_r(mao70):,}).")
    if price > mao_pf:
        flags.append(f"Price ${_r(price):,} is above the profit-first max "
                     f"(${_r(mao_pf):,}) for a ${_r(target):,} target profit.")
    if 0 < profit < target:
        flags.append(f"Thin: projected profit ${_r(profit):,} is under the "
                     f"${_r(target):,} target.")
    if profit > 0 and profit / arv < 0.10:
        flags.append(f"Thin: margin is {profit / arv * 100:.1f}% of ARV (under 10%).")
    if rehab > 0.30 * arv:
        flags.append("Heavy rehab: over 30% of ARV. Get a contractor's written bid.")
    if months > 9:
        flags.append(f"Long hold: {months:g} months. Every extra month costs holding "
                     "and the investor's time.")
    mn = d["investor_min_return_pct"]
    if mn is not None and inv_pct is not None and inv_pct < mn:
        flags.append(f"The investor's projected return ({inv_pct:.1f}%) is under her "
                     f"{mn:g}% minimum.")
    if missing:
        flags.append("Missing: " + ", ".join(missing) + ". Counted as $0, which makes the "
                     "deal look better than it is.")
    verdict = ("loses money" if profit <= 0 else
               "thin" if any(f.startswith(("Thin", "Price")) for f in flags) or missing else
               "works on these estimates")
    return {
        "price_used": _r(price), "price_is": "offer" if d["offer_price"] is not None else
        "asking",
        "mao_70": _r(mao70), "mao_profit_first": _r(mao_pf), "target_profit": _r(target),
        "target_is": "yours" if d["target_profit"] is not None else
        f"default {DEFAULT_TARGET_PCT}% of ARV (set your own)",
        "costs": {"purchase": _r(price), "closing_buy": _r(closing), "rehab": _r(rehab),
                  "holding": _r(holding), "selling": _r(selling), "extra": _r(extra),
                  "financing": _r(financing)},
        "total_cost": _r(total), "profit": _r(profit),
        "margin_pct": round(profit / arv * 100, 1),
        "cash_in": _r(capital),
        "roi_pct": round(profit / capital * 100, 1) if capital else None,
        "investor": {"terms": d["investor_terms"], "capital": _r(capital),
                     "profit": _r(inv_profit),
                     "return_pct": round(inv_pct, 1) if inv_pct is not None else None,
                     "annualized_pct": round(inv_pct * 12 / months, 1)
                     if inv_pct is not None and months else None,
                     "loss_note": "How a loss is shared depends on your written agreement."
                     if not interest else ""},
        "team_profit": _r(team_profit), "months": months,
        "flags": flags, "missing": missing, "verdict": verdict,
        "inputs_are": ESTIMATE, "pa_note": PA_NOTE, "not_advice": NOT_ADVICE,
    }


# --- saved deals (MemoryRecord versions; corrections supersede, history survives) ---

def _rows(db, tenant_id, deal_id: str | None = None):
    q = select(MemoryRecord).where(MemoryRecord.tenant_id == tenant_id,
                                   MemoryRecord.status == "active")
    q = q.where(MemoryRecord.key == f"{KEY}{deal_id}") if deal_id else q.where(
        MemoryRecord.key.like(f"{KEY}%"))
    return db.scalars(q.order_by(MemoryRecord.created_at)).all()


def _out(r: MemoryRecord) -> dict:
    d = json.loads(r.content)
    return {"id": r.key.removeprefix(KEY), **d, "analysis": analyze(d["inputs"])}


def deals(db, tenant_id) -> list[dict]:
    return [_out(r) for r in _rows(db, tenant_id)]


def get(db, tenant_id, deal_id: str) -> dict:
    rows = _rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    return _out(rows[-1])


def _write(db, tenant_id, user_id, deal_id: str, value: dict, old=None) -> dict:
    r = MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                     epistemic="hypothesis", key=f"{KEY}{deal_id}",
                     content=json.dumps(value), impact="low", source_type="owner",
                     created_by_user=user_id, supersedes_id=old.id if old else None)
    if old is not None:
        old.status = "superseded"
    db.add(r)
    db.flush()
    return _out(r)


def save(db, tenant_id, user_id, raw: dict) -> dict:
    inputs = clean(raw)
    return _write(db, tenant_id, user_id, uuid.uuid4().hex[:12],
                  {"inputs": inputs, "stage": "found", "history": []})


def update(db, tenant_id, user_id, deal_id: str, raw: dict) -> dict:
    rows = _rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    cur = json.loads(rows[-1].content)
    return _write(db, tenant_id, user_id, deal_id, {**cur, "inputs": clean(raw)}, rows[-1])


def remove(db, tenant_id, deal_id: str) -> None:
    rows = _rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    for r in rows:
        r.status = "superseded"
    db.flush()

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
SOURCES = ("jackson", "akeem", "manual", "other")
STAGES = ("found", "analyzing", "offer", "under_contract", "rehab", "listed", "sold", "dead")
STAGE_WORDS = {"found": "Found", "analyzing": "Analyzing", "offer": "Offer made",
               "under_contract": "Under contract", "rehab": "Rehab", "listed": "Listed",
               "sold": "Sold", "dead": "Passed / dead"}
MONEY = ("asking_price", "offer_price", "arv", "rehab", "closing_buy", "holding_monthly",
         "extra_costs", "investor_capital", "target_profit")
PCT = ("selling_pct", "investor_split_pct", "investor_rate_pct", "investor_points_pct",
       "investor_min_return_pct")
TERMS = ("flat", "split", "interest")  # flat: fixed-return funding (ADR-207/213, our structure)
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
         "repayment": str(raw.get("repayment") or "").strip()[:1000],
         "investor_terms": raw.get("investor_terms") or "split"}
    if len(d["address"]) < 5:
        raise Refused("address: the property's street address")
    if d["investor_terms"] not in TERMS:
        raise Refused("investor_terms: flat, split or interest")
    for k in MONEY:
        d[k] = _num(raw.get(k), k)
    for k in PCT:
        d[k] = _num(raw.get(k), k, 0, 100)
    d["months"] = _num(raw.get("months"), "months", 0, 60)
    # ADR-211: the wholesaler's side. A typed assignment fee (non-flat deals; flat deals use
    # the waterfall fee) and the property type the buy box checks.
    d["assignment_fee"] = _num(raw.get("assignment_fee"), "assignment_fee", 0, 10_000_000)
    pt = str(raw.get("property_type") or "").strip().lower() or None
    if pt is not None and pt not in ("sfh", "multi", "condo", "land"):
        raise Refused("property_type: sfh, multi, condo or land")
    d["property_type"] = pt
    d["county"] = (" ".join(str(raw.get("county") or "").split())[:40].title()
                   .removesuffix(" County") or None)
    # ADR-213: where the deal came from. Every source gets the same fee, the same Jackson
    # run and the same portal push.
    src = raw.get("deal_source") or ("manual" if d["source"].startswith("Entered by hand")
                                     else "jackson")
    if src not in SOURCES:
        raise Refused("deal_source: " + ", ".join(SOURCES))
    d["deal_source"] = src
    for k in ("asking_price", "arv", "rehab"):
        if d[k] is None:
            raise Refused(f"{k}: required (your estimate)")
    if d["arv"] <= 0:
        raise Refused("arv: more than 0")
    from . import waterfall

    wf = raw.get("wf") or {}
    if not isinstance(wf, dict):
        raise Refused("wf: the waterfall inputs")
    d["wf"] = {k: wf[k] for k in waterfall.WF_KEYS if wf.get(k) not in (None, "")}
    d["wf_settings"] = raw.get("wf_settings") or {}
    if d["investor_terms"] == "flat":
        waterfall.from_deal(d)  # refuses bad waterfall inputs now, not at read time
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
    flat = d["investor_terms"] == "flat"
    wf = None
    financing = 0.0
    if flat:
        from . import waterfall

        wf = waterfall.compute(waterfall.from_deal(d))
        months = wf["inputs"]["days"] / 30.4
        holding, selling = wf["costs"]["holding"], wf["costs"]["selling"]
        capital = wf["funds_required"]
        financing = wf["return"]["usd"]
    if interest:
        financing = (capital * (d["investor_rate_pct"] or 0) / 100 * months / 12
                     + capital * (d["investor_points_pct"] or 0) / 100)
    total = price + closing + rehab + holding + selling + extra + financing
    profit = arv - total
    if interest or flat:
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
        ("closing_buy", "purchase closing costs"), ("holding_monthly", "monthly holding costs"),
        ("months", "timeline (months)"), ("selling_pct", "selling costs %"))
        if not d[k]]
    if flat:
        missing = [m for m in missing if m not in ("monthly holding costs",
                                                   "timeline (months)", "selling costs %")]
    if d["investor_terms"] == "split" and d["investor_split_pct"] is None:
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
    if wf:
        flags += [f"Funding: {x}" for x in wf["warnings"]]
        if not wf["gate"]["passed"]:  # ADR-213: the gate leads, before any other flag
            flags.insert(0, flags.pop(flags.index(f"Funding: {wf['gate']['words']}")))
        if wf["thin"]:
            flags.append(f"Thin flip: team profit after costs ${wf['team_profit']:,} is under "
                         f"the ${wf['solver']['min_team_profit']:,} minimum.")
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
        "waterfall": wf,
        "investor": {"terms": d["investor_terms"], "capital": _r(capital),
                     "profit": _r(inv_profit),
                     "return_pct": round(inv_pct, 1) if inv_pct is not None else None,
                     "annualized_pct": (wf["return"]["annualized_simple_pct"] if wf else
                                        round(inv_pct * 12 / months, 1))
                     if inv_pct is not None and months else None,
                     "loss_note": "How a loss is shared depends on your written agreement."
                     if d["investor_terms"] == "split" else ""},
        "team_profit": _r(team_profit), "months": round(months, 1),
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


def approved_calls(d: dict) -> float:
    """ADR-213: additional funds she approved join F (and earn the same r)."""
    return sum(c["amount"] for c in d.get("capital_calls") or [] if c["status"] == "approved")


def _out(r: MemoryRecord) -> dict:
    d = json.loads(r.content)
    inputs = d["inputs"]
    extra = approved_calls(d)
    if extra:
        inputs = {**inputs, "extra_funding": extra}
    return {"id": r.key.removeprefix(KEY), **d, "analysis": analyze(inputs)}


def blocked(d: dict) -> str | None:
    """The protected return gate's words when the deal is BLOCKED, else None."""
    w = d["analysis"].get("waterfall")
    return w["gate"]["words"] if w and not w["gate"]["passed"] else None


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


def _with_settings(db, tenant_id, raw: dict) -> dict:
    from . import waterfall

    return {**raw, "wf_settings": waterfall.settings(db, tenant_id)}


def save(db, tenant_id, user_id, raw: dict) -> dict:
    inputs = clean(_with_settings(db, tenant_id, raw))
    return _write(db, tenant_id, user_id, uuid.uuid4().hex[:12],
                  {"inputs": inputs, "stage": "found", "history": []})


def update(db, tenant_id, user_id, deal_id: str, raw: dict) -> dict:
    rows = _rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    cur = json.loads(rows[-1].content)
    return _write(db, tenant_id, user_id, deal_id,
                  {**cur, "inputs": clean(_with_settings(db, tenant_id, raw))}, rows[-1])


def remove(db, tenant_id, deal_id: str) -> None:
    rows = _rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    for r in rows:
        r.status = "superseded"
    db.flush()


# --- ADR-187: the investor deal memo (a draft Steady sends himself) ---

MEMO_TAG = "ADR-187"
MEMO_DISCLAIMER = ("These are projections built from our own estimates. They are not a "
                   "promise of any return: costs, timelines and the sale price can come in "
                   "differently, and you could lose money. Nothing is final until we both "
                   "sign a written agreement.")
GUARANTEE_PLACEHOLDER = "[LAWYER-APPROVED GUARANTEE WORDING]"
GUARANTEE_NOTE = ("Steady's personal guarantee goes here, in the exact words his lawyer "
                  "approves. Jackson does not write that promise.")
STANDARD_RISKS = [
    "Rehab can cost more than the estimate (hidden damage, permits, contractor delays).",
    "The house can take longer to sell, which adds holding costs.",
    "The sale price can come in under the ARV estimate.",
    "Inspection or title problems can delay or stop the purchase.",
]


def _what_if(d: dict) -> list[str]:
    """Sensitivity from the same inputs: no new numbers are invented."""
    out = []
    for label, change in (("ARV comes in 10% lower", {"arv": d["arv"] * 0.9}),
                          ("rehab runs 20% over", {"rehab": d["rehab"] * 1.2}),
                          ("the sale takes 3 more months",
                           {"months": (d["months"] or 0) + 3})):
        a = analyze({**d, **change})
        inv = a["investor"]["return_pct"]
        out.append(f"If {label}: projected profit ${a['profit']:,}; investor return "
                   f"{'n/a' if inv is None else f'{inv}%'}.")
    return out


def _repayment(d: dict, a: dict) -> str:
    """How her money comes back: what Steady typed, else the plain shape of the terms."""
    if d.get("repayment"):
        return d["repayment"]
    inv = a["investor"]
    if d["investor_terms"] == "split":
        return (f"From the sale proceeds at closing: first your ${inv['capital']:,} back, then "
                f"your {d['investor_split_pct'] or 0:g}% share of the profit (projected "
                f"${inv['profit']:,}). _[Confirm the order of payment and any deadline.]_")
    return (f"From the sale proceeds at closing: your ${inv['capital']:,} back plus the "
            f"interest and points (projected ${inv['profit']:,} over {a['months'] or 0:g} "
            f"months). _[Confirm whether interest is paid monthly or at the sale, and any "
            f"deadline.]_")


def _m(x) -> str:
    return f"${int(round(x)):,}"


def expected_return(deal: dict, released: dict | None = None) -> dict:
    """Her expected return date: purchase closing (the fee release, else the day the deal
    moved to rehab) plus the planned days. Before purchase closing: words, no date."""
    from datetime import date, timedelta

    days = deal["analysis"]["waterfall"]["inputs"]["days"]
    start = (released or {}).get("date") or next(
        (h["at"][:10] for h in deal.get("history") or [] if h.get("stage") == "rehab"), None)
    if not start:
        return {"date": None, "days": days,
                "words": f"about {days:g} days after purchase closing (target)"}
    d = date.fromisoformat(start) + timedelta(days=round(days))
    return {"date": d.isoformat(), "days": days,
            "words": f"{d.isoformat()} (purchase closing {start} + {days:g} days, target)"}


def investor_numbers(deal: dict, money: dict | None = None) -> dict:
    """ADR-213: the only numbers she sees: what she funds, the price line and the fee line
    (two lines, never blended), her return %, the amount returned, the expected return date
    and the status. No ARV, comps, sale price or team profit."""
    from . import deal_money

    w = deal["analysis"]["waterfall"]
    money = money or {}
    st = money.get("settings") or deal_money.settings_default()
    F, fee, price = w["funds_required"], w["fee"]["amount"], w["price_line"]
    return {
        "you_fund": F, "price_line": price,
        "price_line_label": "Purchase, rehab and buffer",
        "fee_line": fee, "fee_line_label": w["fee"]["name"],
        "adds_up": f"${price:,} + ${fee:,} = ${F:,}",
        "return_pct": w["return"]["pct"], "amount_returned": w["investor_payout"],
        "your_return_usd": w["return"]["usd"],
        "expected_return": expected_return(deal, money.get("fee_release")),
        "status": STAGE_WORDS.get(deal.get("stage") or "found"),
        "fee_terms": deal_money.fee_terms(st), "refund_policy": deal_money.refund_policy(st),
        "no_deal_fee": st["fee"]["no_deal_fee"],
        "security": deal_money.SECURITY[st["security"]],
        "fee_release": money.get("fee_release"),
        "capital_calls": [{k: c.get(k) for k in ("id", "amount", "reason", "status",
                                                 "requested_at", "decided_at")}
                          for c in deal.get("capital_calls") or []],
    }


def flat_memo_md(deal: dict, money: dict | None = None) -> str:
    """ADR-213: her memo. Investor-safe only: what she funds as two lines (the price line and
    the Jackson sourcing service fee), her return, the amount returned, when, the status,
    and the fee's terms. Refuses a BLOCKED deal."""
    why = blocked(deal)
    if why:
        raise Refused(why)
    d = deal["inputs"]
    n = investor_numbers(deal, money)
    er = n["expected_return"]
    lines = [
        f"# Deal memo: {d['address']}", "",
        "_DRAFT for Steady to review and send himself. Jackson does not send it. All numbers "
        "are PROJECTED._", "",
        f"**The ask:** your yes or no. You fund **{_m(n['you_fund'])}** into escrow. At the "
        f"sale closing you are paid **{_m(n['amount_returned'])}** ({n['return_pct']:g}% "
        "on everything you fund), whatever the house sells for.", "",
        "## Your money", "", "| | |", "|---|---|",
        f"| {n['price_line_label']} | {_m(n['price_line'])} |",
        f"| {n['fee_line_label']} | {_m(n['fee_line'])} |",
        f"| **Funds you provide** | **{_m(n['you_fund'])}** |",
        f"| Your return | {n['return_pct']:g}% = {_m(n['your_return_usd'])} |",
        f"| **Amount returned to you** | **{_m(n['amount_returned'])}** |",
        f"| Expected return date | {er['words']} |",
        f"| Status | {n['status']} |", "",
        f"_Two separate lines: {n['adds_up']}. The fee is never part of the price._", "",
        "## The fee", "", n["fee_terms"], "", n["refund_policy"], "",
        "## How it works", "",
        "- Your money goes into escrow, not to us.",
        "- At purchase closing, escrow releases the fee to our service company as its own "
        "line on the buy-side settlement statement; the rest buys and rehabs the house.",
        f"- At the sale closing you are paid {_m(n['amount_returned'])}. If the house sells "
        "for less, we cover the difference; if it sells for more, that is ours.",
        f"- Your payout is secured by {n['security']}.",
        "- If more money is ever needed, we ask you first (amount and reason). Nothing is "
        "added without your yes, and anything added earns the same return.", "",
        "## Rehab scope", "", d.get("rehab_scope") or "_[Scope from Akeem / contractor]_", "",
        "## Who receives the fee (related party)", "",
        f"- {_rel()}", "",
        "## Risks", "",
        "- Timing can run long: the target is not a promise of the date.",
        "- Your payout depends on our ability to pay it and on the security above.",
        "- Inspection or title problems can delay or stop the purchase (then escrow returns "
        "your money).", "",
        "## Your decision", "",
        "- [ ] Yes, go ahead (I agree to the fee above in writing)", "- [ ] No, pass", "",
        f"_{MEMO_DISCLAIMER}_", ""]
    return "\n".join(lines)


def _rel() -> str:
    from . import wholesaler  # ADR-211: the fee goes to a related party

    return wholesaler.RELATED


def team_memo_md(deal: dict) -> str:
    """ADR-213: the team's memo (admin only, never sent): ARV and comps, the sale net, the
    team margin, the breakeven, the downside, the rehab overrun, the annualized flag, the
    lending note and the protected return gate with the largest fee that passes."""
    d, a = deal["inputs"], deal["analysis"]
    w = a["waterfall"]
    i, f, r, c, g = w["inputs"], w["fee"], w["return"], w["costs"], w["gate"]
    sale_net = i["sale_price"] - c["selling"] - (0 if c["paid_by"] == "investor"
                                                 else c["holding"])
    lines = [
        f"# TEAM memo (internal): {d['address']}", "",
        "_Admin only. Never send this to the investor: it has the ARV, the comps and the "
        "team's margin._", "",
        f"## Protected return gate: {g['status']}", "", f"**{g['words']}**", "",
        "| Worst case | |", "|---|---|",
        f"| Sale price (ARV {_m(g['inputs_used']['arv'])} less "
        f"{g['inputs_used']['haircut_pct']:g}%) | {_m(g['worst_sale_price'])} |",
        f"| Sale closing costs (commission, transfer tax, other) | -{_m(g['worst_selling'])} |",
        f"| Rehab {g['inputs_used']['overrun_pct']:g}% over: {_m(g['worst_overrun'])}, buffer "
        f"pays {_m(g['overrun_from_buffer'])} | -{_m(g['worst_overrun_unfunded'])} |",
        f"| Holding for {g['inputs_used']['days']:g} days | -{_m(g['worst_holding'])} |",
        f"| **Worst-case sale net** | **{_m(g['worst_net'])}** |",
        f"| Her payout F x (1 + r) | {_m(g['payout'])} |",
        f"| Cushion needed ({g['inputs_used']['cushion_pct']:g}% of F) | "
        f"{_m(g['cushion_needed'])} |", "",
        f"- {g['max_fee_words']}",
        f"- {g['rule']}", "",
        "## Her side", "", "| | |", "|---|---|",
        f"| Price line (purchase, rehab, buffer) | {_m(w['price_line'])} |",
        f"| {f['name']} ({f['is']}) | {_m(f['amount'])} |",
        f"| F, what she funds | {_m(w['funds_required'])} |",
        f"| Her return r ({r['is']}) | {r['pct']:g}% = {_m(r['usd'])} |",
        f"| Her payout F x (1 + r) | {_m(w['investor_payout'])} |",
        f"| r as a simple yearly rate over {i['days']:g} days | "
        f"{r['annualized_simple_pct']}%"
        + (f" (above the {r['flag_pct']:g}% flag)" if r["very_high"] else "") + " |", "",
        "## The sale (projected)", "", "| | |", "|---|---|",
        f"| ARV (our estimate) | {_m(i['sale_price'])} |",
        f"| Sale closing costs | -{_m(c['selling'])} |",
        f"| Holding ({i['days']:g} days, {c['paid_by_words']}) | -{_m(c['holding'])} |",
        f"| Sale net | {_m(sale_net)} |",
        f"| **Team margin = sale net - F x (1 + r)** | **{_m(w['team_margin'])}** |",
        f"| Team after costs (incl. the fee and unused buffer) | {_m(w['team_profit'])} |",
        f"| Breakeven sale price (her payout covered) | {_m(w['breakeven']['her_payback'])} |",
        f"| Sale price where the team makes $0 | {_m(w['breakeven']['team_zero'])} |", "",
        "## Comps", "", d.get("notes") or "_[Akeem's comps: address, sold price, date, "
        "source]_", "",
        "## If the sale comes in lower", "",
        "| Sale drops | Sale price | Her payout | Team covers | Team |", "|---|---|---|---|---|"]
    for x in w["downside"]:
        lines.append(f"| -{x['drop_pct']}% | {_m(x['sale_price'])} | "
                     f"{_m(x['to_her'] + x['team_covers'])} | {_m(x['team_covers'])} | "
                     f"{_m(x['team'])} |")
    lines += ["", f"If rehab runs {w['overrun']['pct']:g}% over ({_m(w['overrun']['extra'])}): "
              f"team after costs {_m(w['overrun']['team_profit'])}; her payout does not "
              "change.", "",
              "## Notes", "", f"- {r['lending_note']}", f"- {f['licensing_note']}",
              f"- Source: {d.get('deal_source') or 'jackson'}. Every source gets the same "
              "fee, the same Jackson run and the same portal push."]
    lines += [f"- {x}" for x in w["warnings"]]
    lines += ["", f"_{w['projected']}_", ""]
    return "\n".join(lines)


def memo_md(deal: dict, money: dict | None = None) -> str:
    d, a = deal["inputs"], deal["analysis"]
    if a.get("waterfall"):
        return flat_memo_md(deal, money)
    inv = a["investor"]
    c = a["costs"]
    terms = (f"{d['investor_split_pct'] or 0:g}% of the profit" if d["investor_terms"] ==
             "split" else f"{d['investor_rate_pct'] or 0:g}% a year interest plus "
             f"{d['investor_points_pct'] or 0:g} point(s)")

    def pct(x):
        return "n/a" if x is None else f"{x}%"

    lines = [
        f"# Deal memo: {d['address']}", "",
        "_DRAFT for Steady to review and send himself. Jackson does not send it._", "",
        f"**The ask:** your yes or no on this deal. Your money in: ${inv['capital']:,}. "
        + (f"Terms: {terms}. **Projected return: {pct(inv['return_pct'])}** "
        f"(${inv['profit']:,}, projected"
        + (f", over about {a['months']:g} months)." if a["months"] else ").")), "",
        "## The numbers (our estimates)", "",
        "| | |", "|---|---|",
        f"| Purchase price ({a['price_is']}) | ${c['purchase']:,} |",
        f"| After-repair value (ARV), our estimate | ${int(d['arv']):,} |",
        f"| Rehab | ${c['rehab']:,} |",
        f"| Buying closing costs | ${c['closing_buy']:,} |",
        f"| Holding ({a['months']:g} months) | ${c['holding']:,} |",
        f"| Selling costs | ${c['selling']:,} |",
    ]
    if c["extra"]:
        lines.append(f"| Other costs | ${c['extra']:,} |")
    if c["financing"]:
        lines.append(f"| Your interest and points | ${c['financing']:,} |")
    lines += [
        f"| **Total cost** | **${a['total_cost']:,}** |",
        f"| **Projected profit** | **${a['profit']:,}** |",
        f"| Your money in | ${inv['capital']:,} |",
        f"| **Your projected return** | **{pct(inv['return_pct'])}** "
        f"(${inv['profit']:,}) |",
        f"| Your projected return, per year | {pct(inv['annualized_pct'])} |",
        f"| 70% rule max offer | ${a['mao_70']:,} |", "",
        "## Rehab scope", "", d.get("rehab_scope") or "_[Scope from Akeem / contractor]_",
        "", "## Timeline", "",
        f"About {a['months']:g} months from purchase to sale (our estimate)." if a["months"]
        else "_[Timeline: months from purchase to sale]_", "",
        "## Risks", ""]
    lines += [f"- {f}" for f in a["flags"]] + [f"- {r}" for r in STANDARD_RISKS]
    if inv["loss_note"]:
        lines.append(f"- {inv['loss_note']}")
    lines += ["", "## What if", ""] + [f"- {w}" for w in _what_if(d)]
    lines += ["", "## Repayment", "", _repayment(d, a), "",
              "## Personal guarantee", "", f"**{GUARANTEE_PLACEHOLDER}**", "",
              f"_{GUARANTEE_NOTE}_"]
    lines += ["", "## Your decision", "", "- [ ] Yes, go ahead", "- [ ] No, pass", "",
              f"_{MEMO_DISCLAIMER}_", ""]
    return "\n".join(lines)


def memo_draft(db, tenant_id, deal: dict):
    """The memo as an email draft in Preview, once per version of the numbers."""
    from . import deal_money
    from .models import ContentItem
    from .preview import sha

    body = memo_md(deal, deal_money.memo_money(db, tenant_id, deal))
    title = f"Deal memo: {deal['inputs']['address']} ({MEMO_TAG})"[:200]
    have = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title == title,
        ContentItem.status.in_(("draft", "in_review", "approved")))).all()
    for c in have:
        if sha(c.body) == sha(body):
            return c, False
        c.status = "rejected"  # older numbers: superseded by this version
    c = ContentItem(tenant_id=tenant_id, business_id=None, channel="email", kind="memo",
                    title=title, body=body, hashtags=[], assets=[], status="in_review",
                    review={"passed": True, "template": True,
                            "note": "Your memo to send the investor yourself; Jackson "
                                    "never sends it"})
    db.add(c)
    db.flush()
    return c, True


# --- ADR-188: the deal pipeline board and the investor fund tracker ---

FUND_KEY = "flip:fund"
CLOSED = ("sold", "dead")  # her money is back (or never went in)
MONEY_IN = ("committed", "deployed", "returned")
MARKETING_KEY = "flip:marketing"
ACTUALS = ("contract_price", "rehab_spent", "list_price", "sale_price")


def move(db, tenant_id, user_id, deal_id: str, raw: dict) -> dict:
    """Stage, her yes/no, the money committed and the actual numbers, as Steady enters
    them. Committing money needs her recorded yes."""
    from datetime import UTC, datetime

    rows = _rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    cur = json.loads(rows[-1].content)
    stage = raw.get("stage") or cur.get("stage") or "found"
    if stage not in STAGES:
        raise Refused(f"stage: one of {', '.join(STAGES)}")
    decision = raw.get("decision", cur.get("decision"))
    if decision not in (None, "", "yes", "no"):
        raise Refused("decision: yes or no (hers)")
    decision = decision or None
    if decision == "yes" and cur.get("decision") != "yes":
        why = blocked(_out(rows[-1]))
        if why:  # ADR-213: a BLOCKED deal can't be approved; change the inputs instead
            raise Refused(why)
    money = {k: _num(raw[k], k) if k in raw else cur.get(k) for k in MONEY_IN}
    if any(money.values()) and decision != "yes":
        raise Refused("committed: record her yes first; her money is only counted after "
                      "she says yes")
    actuals = dict(cur.get("actuals") or {})
    for k in ACTUALS:
        if k in (raw.get("actuals") or {}):
            actuals[k] = _num(raw["actuals"][k], k)
    hist = list(cur.get("history") or [])
    if stage != cur.get("stage"):
        hist.append({"stage": stage, "at": datetime.now(UTC).isoformat(timespec="seconds")})
    return _write(db, tenant_id, user_id, deal_id,
                  {**cur, "stage": stage, "decision": decision, **money,
                   "actuals": {k: v for k, v in actuals.items() if v is not None},
                   "history": hist[-50:]}, rows[-1])


def fund_total(db, tenant_id) -> float | None:
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == FUND_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))
    return json.loads(r.content).get("total") if r is not None else None


def set_fund(db, tenant_id, user_id, total) -> None:
    total = _num(total, "total", 1)
    if total is None:
        raise Refused("total: the amount she has made available")
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == FUND_KEY,
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=FUND_KEY, content=json.dumps({"total": total}),
                        impact="low", source_type="owner", created_by_user=user_id))
    db.flush()


def _card(d: dict) -> dict:
    a = d["analysis"]
    act = d.get("actuals") or {}
    out = {"id": d["id"], "address": d["inputs"]["address"], "stage": d.get("stage"),
           "decision": d.get("decision"), "committed": d.get("committed"),
           "deployed": d.get("deployed"), "returned": d.get("returned"),
           "actuals": act, "verdict": a["verdict"], "est_profit": a["profit"],
           "est_investor_return_pct": a["investor"]["return_pct"],
           "funds_required": (a.get("waterfall") or {}).get("funds_required"),
           "fee": ((a.get("waterfall") or {}).get("fee") or {}).get("amount")}
    if act.get("sale_price") and act.get("contract_price"):
        out["sale_minus_buy_and_rehab"] = _r(act["sale_price"] - act["contract_price"]
                                             - (act.get("rehab_spent") or 0))
    return out


def board(db, tenant_id) -> dict:
    ds = deals(db, tenant_id)
    cols = [{"key": k, "label": STAGE_WORDS[k],
             "deals": [_card(d) for d in ds if (d.get("stage") or "found") == k]}
            for k in STAGES]
    entered = fund_total(db, tenant_id)
    total = entered or 0
    open_ = [d for d in ds if d.get("stage") not in CLOSED and (
        d.get("committed") or d.get("deployed"))]
    committed = sum(d.get("committed") or 0 for d in open_)
    deployed = sum(d.get("deployed") or 0 for d in open_)
    in_use = sum(max(d.get("committed") or 0, d.get("deployed") or 0) for d in open_)
    returned = sum(d.get("returned") or 0 for d in ds)
    over = entered is not None and in_use > total
    fund = {"total": _r(total), "entered": entered is not None,
            "committed": _r(committed), "deployed": _r(deployed),
            "available": _r(total - in_use), "returned": _r(returned),
            "deals": [{"id": d["id"], "address": d["inputs"]["address"],
                       "stage": d["stage"], "committed": _r(d.get("committed") or 0),
                       "deployed": _r(d.get("deployed") or 0)} for d in open_],
            "over": over,
            "line": ("$0 everywhere until you enter the amount she has made available."
                     if entered is None else
                     f"${_r(committed):,} committed and ${_r(deployed):,} deployed of "
                     f"${_r(total):,}; ${_r(total - in_use):,} available; "
                     f"${_r(returned):,} returned to her." +
                     (" Over-committed: more than she made available." if over else "")),
            "rule": "Only what you enter. Committed: the amount she said yes to on a deal, "
                    "including the Jackson sourcing service fee (purchase + rehab + fee). "
                    "Deployed: what actually went into the deal. Returned: what has been "
                    "paid back to her. Sold and passed deals stop counting against "
                    "available."}
    mk = marketing(db, tenant_id)
    return {"columns": cols, "fund": fund, "marketing": mk,
            "counts": {c["key"]: len(c["deals"]) for c in cols}}


# the marketing budget: a separate line, never mixed with her deal money

def _mk_row(db, tenant_id):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == MARKETING_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def _mk_save(db, tenant_id, user_id, value: dict) -> None:
    old = _mk_row(db, tenant_id)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=MARKETING_KEY, content=json.dumps(value),
                        impact="low", source_type="owner", created_by_user=user_id,
                        supersedes_id=old.id if old else None))
    db.flush()


def marketing(db, tenant_id) -> dict:
    r = _mk_row(db, tenant_id)
    v = json.loads(r.content) if r is not None else {}
    budget = v.get("budget")
    spend = v.get("spend") or []
    spent = sum(x["amount"] for x in spend)
    # ADR-210: no assumed funding. Optional: a % of each Jackson sourcing service fee once
    # the deal is under contract, default 0.
    fee_pct = v.get("fee_pct") or 0
    from_fees = 0.0
    if fee_pct:
        for d in deals(db, tenant_id):
            w = d["analysis"].get("waterfall")
            if w and d.get("stage") in ("under_contract", "rehab", "listed", "sold"):
                from_fees += w["fee"]["amount"] * fee_pct / 100
    total = (budget or 0) + from_fees
    return {"budget": _r(budget or 0), "entered": budget is not None, "spent": _r(spent),
            "fee_pct": fee_pct, "from_fees": _r(from_fees), "total": _r(total),
            "remaining": _r(total - spent), "spend": spend,
            "over": (budget is not None or from_fees > 0) and spent > total,
            "line": ("$0 until you enter a marketing budget (none is assumed)."
                     if budget is None and not from_fees else
                     f"${_r(spent):,} spent of ${_r(total):,}"
                     + (f" (incl. ${_r(from_fees):,} from {fee_pct:g}% of Jackson "
                        "sourcing service fees)" if from_fees else "")
                     + f"; ${_r(total - spent):,} left."),
            "rule": "A separate line from her deal money. Spend is what you record after "
                    "you've paid it; Jackson never spends or launches anything."}


def set_marketing(db, tenant_id, user_id, budget, fee_pct=None) -> None:
    b = _num(budget, "budget", 0)
    f = _num(fee_pct, "fee_pct", 0, 100)
    if b is None and f is None:
        raise Refused("budget: the marketing budget in dollars")
    r = _mk_row(db, tenant_id)
    v = json.loads(r.content) if r is not None else {}
    _mk_save(db, tenant_id, user_id, {**v, **({"budget": b} if b is not None else {}),
                                      **({"fee_pct": f} if f is not None else {})})


def add_spend(db, tenant_id, user_id, raw: dict) -> None:
    from datetime import UTC, datetime

    amount = _num(raw.get("amount"), "amount", 0.01, 1_000_000)
    what = " ".join(str(raw.get("what") or "").split())[:200]
    if amount is None or not what:
        raise Refused("amount and what it was for")
    r = _mk_row(db, tenant_id)
    v = json.loads(r.content) if r is not None else {}
    spend = list(v.get("spend") or []) + [{
        "id": uuid.uuid4().hex[:8], "amount": amount, "what": what,
        "test": " ".join(str(raw.get("test") or "").split())[:80] or None,
        "at": datetime.now(UTC).date().isoformat()}]
    _mk_save(db, tenant_id, user_id, {**v, "spend": spend[-500:]})


def drop_spend(db, tenant_id, user_id, spend_id: str) -> None:
    r = _mk_row(db, tenant_id)
    v = json.loads(r.content) if r is not None else {}
    spend = v.get("spend") or []
    if not any(x["id"] == spend_id for x in spend):
        raise KeyError(spend_id)
    _mk_save(db, tenant_id, user_id, {**v, "spend": [x for x in spend if x["id"] != spend_id]})

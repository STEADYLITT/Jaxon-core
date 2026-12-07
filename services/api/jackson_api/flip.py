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
         "repayment": str(raw.get("repayment") or "").strip()[:1000],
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


def memo_md(deal: dict) -> str:
    d, a = deal["inputs"], deal["analysis"]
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
    from .models import ContentItem
    from .preview import sha

    body = memo_md(deal)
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

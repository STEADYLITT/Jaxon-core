"""ADR-208: the money on each deal, after the waterfall (ADR-207).

- Fee path: the finder fee is paid via Akeem's licensed PA brokerage, which pays the team's
  fee entity (LLC 1) after any brokerage share.
- Three-way split: the investor's payout, LLC 1 (fee entity), LLC 2 (rehab/sale entity),
  and each LLC's Steady/Akeem ownership (editable, default 50/50). Fee splits are never
  marked agreed unless Steady records it.
- Deal ledger: every dollar in and out, one account per deal, running balance, CSV for
  the CPA. Only what Steady enters: nothing is invented or imported.
- Tax set-aside: an ESTIMATE of what to put aside per person. Not tax advice. We set
  aside; we do not withhold.
- Refi-hold: keep the house and refinance instead of selling: payoff, loan, cash left or
  short, the new payment against the rent.
- Investor agreement: a one-page DRAFT per deal for the lawyer.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select

from . import flip
from .flip import Refused, _num
from .models import MemoryRecord

MONEY_KEY = "flip:money:"
LEDGER_KEY = "flip:ledger:"
EST = "Steady to set, estimate"
PATH_NOTE = ("Fee paid via licensed brokerage (Akeem's PA brokerage), then split to the "
             "team's fee entity. Small note: have a PA lawyer confirm the disclosure wording.")
TAX_NOT_ADVICE = ("ESTIMATE, not tax advice. We set money aside; we do not withhold. Your "
                  "CPA decides the real numbers (entity type, brackets, deductions, "
                  "estimated payments).")
LEDGER_IN = {"investor_funding": "Investor funding", "sale_proceeds": "Sale proceeds",
             "refi_proceeds": "Refinance proceeds", "other_in": "Other money in"}
LEDGER_OUT = {"fee_to_brokerage": "Finder fee to the brokerage", "purchase": "Purchase",
              "closing": "Closing costs", "rehab_draw": "Rehab draw",
              "holding": "Holding (taxes, insurance, utilities)",
              "selling": "Selling costs", "investor_payout": "Payout to the investor",
              "llc1_distribution": "Distribution to LLC 1 (fee entity)",
              "llc2_distribution": "Distribution to LLC 2 (rehab/sale entity)",
              "other_out": "Other money out"}
MAX_ENTRIES = 500
DEFAULTS = {
    "ownership": {"llc1": {"steady": 50.0, "akeem": 50.0},
                  "llc2": {"steady": 50.0, "akeem": 50.0}},
    "brokerage_keep_pct": 0.0,
    "split_agreed": False,
    "tax": {"federal_pct": 24.0, "se_pct": 15.3, "s_corp": False, "pa_pct": 3.07,
            "local_pct": 1.0, "local_rtt_pct": 1.0},
    "refi": {"ltv_pct": 75.0, "closing_pct": 3.0, "seasoning_days": 60.0,
             "rate_pct": None, "term_years": 30.0, "rent_monthly": None,
             "taxes_ins_monthly": None, "appraisal": None, "days": None},
    "draws": [40.0, 40.0, 20.0],
}
TAX_WHY = {"federal_pct": "your federal bracket: a placeholder until your CPA says",
           "se_pct": "self-employment tax on 92.35% of the profit, unless the LLC is taxed "
                     "as an S-corp (then payroll on a salary instead)",
           "pa_pct": "Pennsylvania personal income tax, 3.07%",
           "local_pct": "your local earned income tax (varies; Philadelphia is higher)",
           "local_rtt_pct": "the local realty transfer tax on top of PA's 1% (varies)"}


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _latest(db, tenant_id, key: str):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def _put(db, tenant_id, user_id, key: str, value) -> None:
    old = _latest(db, tenant_id, key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=key, content=json.dumps(value), impact="low",
                        source_type="owner", created_by_user=user_id,
                        supersedes_id=old.id if old else None))
    db.flush()


def settings(db, tenant_id, deal_id: str) -> dict:
    r = _latest(db, tenant_id, f"{MONEY_KEY}{deal_id}")
    saved = json.loads(r.content) if r is not None else {}
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in saved.items():
        out[k] = {**out[k], **v} if isinstance(out.get(k), dict) and k != "ownership" else v
    return out


def _pct_pair(raw: dict, name: str) -> dict:
    s = _num(raw.get("steady"), f"{name} Steady %", 0, 100)
    a = _num(raw.get("akeem"), f"{name} Akeem %", 0, 100)
    if s is None or a is None or abs(s + a - 100) > 0.01:
        raise Refused(f"{name}: Steady % + Akeem % must add up to 100")
    return {"steady": s, "akeem": a}


def save_settings(db, tenant_id, user_id, deal_id: str, raw: dict) -> dict:
    flip.get(db, tenant_id, deal_id)  # KeyError if no such deal
    cur = settings(db, tenant_id, deal_id)
    if "ownership" in raw:
        o = raw["ownership"] or {}
        cur["ownership"] = {k: _pct_pair(o.get(k) or cur["ownership"][k], k.upper())
                            for k in ("llc1", "llc2")}
    if "brokerage_keep_pct" in raw:
        cur["brokerage_keep_pct"] = _num(raw["brokerage_keep_pct"], "brokerage_keep_pct",
                                         0, 100) or 0.0
    if "split_agreed" in raw:
        cur["split_agreed"] = raw["split_agreed"] is True  # only Steady's explicit yes
        cur["split_agreed_at"] = _now() if cur["split_agreed"] else None
    for grp, bounds in (("tax", {"federal_pct": 50, "se_pct": 20, "pa_pct": 10,
                                 "local_pct": 10, "local_rtt_pct": 10}),
                        ("refi", {"ltv_pct": 100, "closing_pct": 20, "seasoning_days": 730,
                                  "rate_pct": 30, "term_years": 40, "rent_monthly": 1e6,
                                  "taxes_ins_monthly": 1e6, "appraisal": 1e8,
                                  "days": 1500})):
        for k, hi in bounds.items():
            if k in (raw.get(grp) or {}):
                v = raw[grp][k]
                cur[grp][k] = _num(v, k, 0, hi) if v not in (None, "") else (
                    DEFAULTS[grp][k])
    if "s_corp" in (raw.get("tax") or {}):
        cur["tax"]["s_corp"] = raw["tax"]["s_corp"] is True
    if "draws" in raw:
        d = [_num(x, "draw %", 0, 100) for x in raw["draws"] or []]
        if not d or abs(sum(d) - 100) > 0.01 or len(d) > 8:
            raise Refused("draws: up to 8 rehab draws whose % add up to 100")
        cur["draws"] = d
    _put(db, tenant_id, user_id, f"{MONEY_KEY}{deal_id}", cur)
    return cur


def _r(x: float) -> int:
    return int(round(x))


def split(w: dict, st: dict) -> dict:
    """Investor, LLC 1 (fee entity), LLC 2 (rehab/sale entity), then each person."""
    fee = w["fee"]["amount"]
    broker = fee * st["brokerage_keep_pct"] / 100
    llc1 = fee - broker
    llc2 = w["team_profit"] - fee  # the sale side after costs, without the fee
    people = {}
    for who in ("steady", "akeem"):
        a = llc1 * st["ownership"]["llc1"][who] / 100
        b = llc2 * st["ownership"]["llc2"][who] / 100
        people[who] = {"llc1": _r(a), "llc2": _r(b), "total": _r(a + b)}
    return {"investor": w["investor_payout"], "fee": fee, "brokerage": _r(broker),
            "llc1": _r(llc1), "llc2": _r(llc2), "people": people,
            "ownership": st["ownership"], "brokerage_keep_pct": st["brokerage_keep_pct"],
            "agreed": bool(st.get("split_agreed")), "agreed_at": st.get("split_agreed_at"),
            "agreed_words": ("Recorded as agreed by Steady" if st.get("split_agreed") else
                             "NOT AGREED: fee and profit splits are a proposal until Steady "
                             "records that everyone agreed."),
            "path": PATH_NOTE, "projected": True}


def tax(sp: dict, w: dict, st: dict) -> dict:
    t = st["tax"]
    se = 0.0 if t["s_corp"] else t["se_pct"] * 0.9235
    rate = t["federal_pct"] + se + t["pa_pct"] + t["local_pct"]
    people = {}
    for who, p in sp["people"].items():
        income = max(p["total"], 0)
        people[who] = {"income": income, "set_aside": _r(income * rate / 100),
                       "parts": {"federal": _r(income * t["federal_pct"] / 100),
                                 "self_employment": _r(income * se / 100),
                                 "pa": _r(income * t["pa_pct"] / 100),
                                 "local": _r(income * t["local_pct"] / 100)}}
    i = w["inputs"]
    rtt = 1.0 + t["local_rtt_pct"]
    return {"rate_pct": round(rate, 2), "people": people, "inputs": t, "why": TAX_WHY,
            "s_corp_note": ("S-corp: no self-employment tax on distributions, but the owner "
                            "needs a reasonable salary with payroll taxes. Ask your CPA."
                            if t["s_corp"] else ""),
            "transfer_tax": {"rate_pct": rtt,
                             "buy_side": _r(i["purchase"] * rtt / 200),
                             "sell_side": _r(i["sale_price"] * rtt / 200),
                             "note": "PA realty transfer tax is 1% state plus local, usually "
                                     "split between buyer and seller; you pay a side when "
                                     "you buy and again when you sell. Put each in closing "
                                     "and selling costs."},
            "label": "ESTIMATE", "not_advice": TAX_NOT_ADVICE}


def _payment(principal: float, rate_pct: float, years: float) -> float:
    n = years * 12
    r = rate_pct / 100 / 12
    return principal / n if r == 0 else principal * r / (1 - (1 + r) ** -n)


def refi(w: dict, st: dict) -> dict:
    """Keep the house: refinance to pay her off instead of selling."""
    f = st["refi"]
    i = w["inputs"]
    days = f["days"] or max(f["seasoning_days"], i["days"])
    funds, ret = w["funds_required"], w["return"]["usd"]
    payoff = funds + ret * max(days, 60) / 60  # prorated past 60 days
    appraisal = f["appraisal"] or i["sale_price"]
    loan = appraisal * f["ltv_pct"] / 100
    closing = loan * f["closing_pct"] / 100
    cash = loan - closing - payoff
    need = []
    pay = None
    if f["rate_pct"] is None:
        need.append("the lender's rate (%)")
    else:
        pay = _payment(loan, f["rate_pct"], f["term_years"])
    if f["rent_monthly"] is None:
        need.append("the expected rent")
    if f["taxes_ins_monthly"] is None:
        need.append("monthly taxes + insurance")
    flow = None
    if pay is not None and f["rent_monthly"] is not None:
        flow = f["rent_monthly"] - pay - (f["taxes_ins_monthly"] or 0)
    return {"days": days, "payoff": _r(payoff),
            "payoff_why": (f"her ${funds:,} back plus her ${ret:,} return"
                           + (f", prorated for {days:g} days (past 60)" if days > 60 else "")),
            "appraisal": _r(appraisal), "ltv_pct": f["ltv_pct"], "loan": _r(loan),
            "closing": _r(closing), "cash_left": _r(cash) if cash >= 0 else 0,
            "cash_short": _r(-cash) if cash < 0 else 0,
            "seasoning_days": f["seasoning_days"],
            "monthly_payment": None if pay is None else _r(pay),
            "rent": f["rent_monthly"], "taxes_ins": f["taxes_ins_monthly"],
            "cash_flow_monthly": None if flow is None else _r(flow),
            "need": need, "label": EST,
            "note": "Lenders usually want 30-60+ days of seasoning (owning it) before a "
                    "cash-out refinance at the new value, and appraise it themselves. Rate, "
                    "LTV and closing costs are the lender's, not ours."}


# --- the ledger: one account per deal, only what Steady enters ---

def _ledger(db, tenant_id, deal_id: str) -> list[dict]:
    r = _latest(db, tenant_id, f"{LEDGER_KEY}{deal_id}")
    return json.loads(r.content) if r is not None else []


def ledger(db, tenant_id, deal_id: str) -> dict:
    deal = flip.get(db, tenant_id, deal_id)
    rows = sorted(_ledger(db, tenant_id, deal_id), key=lambda e: (e["date"], e["at"]))
    bal = 0.0
    out = []
    by_kind: dict = {}
    for e in rows:
        signed = e["amount"] if e["direction"] == "in" else -e["amount"]
        bal += signed
        by_kind[e["kind"]] = by_kind.get(e["kind"], 0) + e["amount"]
        out.append({**e, "balance": round(bal, 2)})
    tin = sum(e["amount"] for e in rows if e["direction"] == "in")
    tout = sum(e["amount"] for e in rows if e["direction"] == "out")
    return {"account": f"Deal account: {deal['inputs']['address']} ({deal_id})",
            "entries": out, "balance": round(bal, 2), "in": round(tin, 2),
            "out": round(tout, 2), "by_kind": by_kind,
            "kinds": {"in": LEDGER_IN, "out": LEDGER_OUT},
            "rule": "Only what you enter, from bank statements and closing papers. Keep a "
                    "separate bank account per deal so this matches it line for line."}


def add_entry(db, tenant_id, user_id, deal_id: str, raw: dict) -> dict:
    flip.get(db, tenant_id, deal_id)
    kind = raw.get("kind")
    if kind not in LEDGER_IN and kind not in LEDGER_OUT:
        raise Refused("kind: one of " + ", ".join([*LEDGER_IN, *LEDGER_OUT]))
    amount = _num(raw.get("amount"), "amount", 0.01, 100_000_000)
    if amount is None:
        raise Refused("amount: the dollars")
    try:
        d = date.fromisoformat(str(raw.get("date") or ""))
    except ValueError:
        raise Refused("date: YYYY-MM-DD") from None
    if d > datetime.now(UTC).date():
        raise Refused("date: not in the future (the ledger records what happened)")
    rows = _ledger(db, tenant_id, deal_id)
    if len(rows) >= MAX_ENTRIES:
        raise Refused(f"ledger: {MAX_ENTRIES} entries per deal")
    e = {"id": uuid.uuid4().hex[:10], "date": d.isoformat(), "kind": kind,
         "label": LEDGER_IN.get(kind) or LEDGER_OUT[kind],
         "direction": "in" if kind in LEDGER_IN else "out", "amount": round(amount, 2),
         "party": " ".join(str(raw.get("party") or "").split())[:120],
         "note": " ".join(str(raw.get("note") or "").split())[:300], "at": _now()}
    _put(db, tenant_id, user_id, f"{LEDGER_KEY}{deal_id}", rows + [e])
    return ledger(db, tenant_id, deal_id)


def drop_entry(db, tenant_id, user_id, deal_id: str, entry_id: str) -> dict:
    rows = _ledger(db, tenant_id, deal_id)
    keep = [e for e in rows if e["id"] != entry_id]
    if len(keep) == len(rows):
        raise KeyError(entry_id)
    _put(db, tenant_id, user_id, f"{LEDGER_KEY}{deal_id}", keep)
    return ledger(db, tenant_id, deal_id)


def _cell(v) -> str:
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # no CSV formulas


def ledger_csv(db, tenant_id, deal_id: str) -> str:
    lg = ledger(db, tenant_id, deal_id)
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["account", "date", "type", "in_or_out", "amount", "balance", "party",
                 "note"])
    for e in lg["entries"]:
        wr.writerow([_cell(lg["account"]), e["date"], e["label"], e["direction"],
                     f"{e['amount']:.2f}", f"{e['balance']:.2f}", _cell(e["party"]),
                     _cell(e["note"])])
    return buf.getvalue()


# --- the whole money view, and the agreement draft ---

def view(db, tenant_id, deal_id: str) -> dict:
    deal = flip.get(db, tenant_id, deal_id)
    w = deal["analysis"].get("waterfall")
    if not w:
        raise Refused("this deal isn't on our structure (fee + flat return): switch its "
                      "investor terms to flat first")
    st = settings(db, tenant_id, deal_id)
    sp = split(w, st)
    return {"deal_id": deal_id, "address": deal["inputs"]["address"], "settings": st,
            "split": sp, "tax": tax(sp, w, st), "refi": refi(w, st),
            "ledger": ledger(db, tenant_id, deal_id), "draws": draws(w, st)}


def draws(w: dict, st: dict) -> list[dict]:
    i = w["inputs"]
    out = [{"what": "At closing: purchase" + (" and buying closing costs"
                                               if w["funds_required"] - i["purchase"]
                                               - i["rehab"] - w["fee"]["amount"] > 0 else ""),
            "amount": w["funds_required"] - i["rehab"] - w["fee"]["amount"]},
           {"what": "At closing: finder fee, paid via the licensed brokerage",
            "amount": w["fee"]["amount"]}]
    for n, p in enumerate(st["draws"], 1):
        out.append({"what": f"Rehab draw {n} ({p:g}%, against finished work)",
                    "amount": _r(i["rehab"] * p / 100)})
    return out


def _m(x) -> str:
    return f"${int(round(x)):,}"


def agreement_md(db, tenant_id, deal_id: str) -> str:
    v = view(db, tenant_id, deal_id)
    deal = flip.get(db, tenant_id, deal_id)
    w = deal["analysis"]["waterfall"]
    i, f, r = w["inputs"], w["fee"], w["return"]
    sp = v["split"]
    lines = [
        f"# DRAFT investor agreement: {v['address']}", "",
        "**DRAFT, not for signature. Every bracket is for a Pennsylvania real estate lawyer "
        "to fill or rewrite [LAWYER-VERIFY]. Jackson does not send this.**", "",
        "**Parties:** [INVESTOR NAME], through [INVESTOR LLC] (\"Investor\"); "
        "[LLC 2 NAME] (\"Company\", the rehab/sale entity); [LLC 1 NAME] (the fee entity); "
        "Steady [LAST NAME] and Akeem [LAST NAME] as guarantors.", "",
        f"1. **Property.** {v['address']}. Investor's LLC is the buyer of record "
        "[LAWYER-VERIFY title and deed arrangement].",
        f"2. **Funding.** Investor funds {_m(w['funds_required'])} in total:",
    ]
    lines += [f"   - {d['what']}: {_m(d['amount'])}" for d in v["draws"]]
    lines += [
        f"3. **Finder fee.** {_m(f['amount'])}, a plain line item the Investor agrees to "
        f"here. It is paid at closing via the licensed brokerage [BROKERAGE NAME, PA license "
        f"#], which pays it to [LLC 1 NAME]"
        + (f" after keeping {sp['brokerage_keep_pct']:g}%" if sp["brokerage_keep_pct"] else "")
        + ". [LAWYER-VERIFY brokerage disclosure wording.]",
        f"4. **Return.** At the sale, Investor receives the {_m(w['funds_required'])} back "
        f"plus a flat {r['pct']:g}% ({_m(r['usd'])}), {_m(w['investor_payout'])} in total, "
        "from the sale proceeds after selling costs and before any distribution to the "
        "Company. Projected, not promised.",
        f"5. **Timeline.** Target {i['days']:g} days from purchase to sale. If the property is "
        "held longer (for example to refinance), the return is [prorated by days / flat: "
        "LAWYER-VERIFY] and paid at the sale or refinance.",
        "6. **Low sale.** If the net proceeds are less than the Investor's payout, Steady "
        "and Akeem personally pay the shortfall within [__] days of closing. "
        "[LAWYER-APPROVED GUARANTEE WORDING]",
        "7. **Rehab overruns** are paid by the Company, not from the Investor's funds beyond "
        "the agreed draws.",
        "8. **Dual role disclosure.** Akeem [LAST NAME] is a Pennsylvania licensed real "
        "estate [salesperson/broker] with [BROKERAGE NAME]. He is also an owner of [LLC 1 "
        "NAME] and [LLC 2 NAME] and will receive part of the finder fee and of the "
        "Company's profit on this deal. [LAWYER-VERIFY RELRA / Act 52 disclosure.]",
        "9. **Records.** The deal has its own bank account and ledger; the Investor may see "
        "it on request.",
        "10. **Not a security / no advice.** [LAWYER-VERIFY whether this arrangement needs "
        "securities treatment.] Numbers are projections from our estimates.", "",
        "Signed: ____________ (Investor)   ____________ (Company)   ____________ (Steady)   "
        "____________ (Akeem)   Date: ________", "",
        f"_Split between the team: {sp['agreed_words']}_", ""]
    return "\n".join(lines)

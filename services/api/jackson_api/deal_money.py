"""ADR-208/213: the money on each deal, on fixed-return funding (ADR-213).

- She funds F into escrow: the price line (purchase, rehab, buffer, purchase closing costs)
  plus the Jackson sourcing service fee (ADR-212), two separate lines. At purchase closing
  the fee is released from escrow to the payee on the buy-side settlement statement and the
  rest buys and rehabs. If the purchase never closes, all escrowed funds go back to her and
  no fee is taken (unless Steady set a "fee charged if no deal", default $0). Once the
  house is bought the fee is earned, whatever happens at the sale.
- She is paid F x (1 + r) at the sale closing whatever the sale price. The team keeps
  everything above that and bears any shortfall.
- Escrow events ("funds confirmed in escrow", "fee released at purchase closing") are
  recorded as pending and count only after an owner or admin confirms them.
- Payouts and rollovers keep her principal and her return apart.
- Three-way split, tax set-aside (ESTIMATE, not tax advice), refi-hold (payoff F x (1 + r)
  prorated) and a one-page agreement DRAFT for the lawyer.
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
from .waterfall import EARNED, EARNED_DEFAULT, FEE_NAME, FEE_NOTE, LENDING_NOTE, LICENSING_NOTE

MONEY_KEY = "flip:money:"
LEDGER_KEY = "flip:ledger:"
EST = "Steady to set, estimate"
TAX_NOT_ADVICE = ("ESTIMATE, not tax advice. We set money aside; we do not withhold. Your "
                  "CPA decides the real numbers (entity type, brackets, deductions, "
                  "estimated payments).")
LEDGER_IN = {"escrow_funds_confirmed": "Funds confirmed in escrow",
             "investor_funding": "Investor funding", "sale_proceeds": "Sale proceeds",
             "refi_proceeds": "Refinance proceeds",
             "rolled_from_deal": "Rolled in from another deal",
             "other_in": "Other money in"}
LEDGER_OUT = {"fee_released_at_purchase_closing":
              "Jackson sourcing service fee released at purchase closing",
              "purchase": "Purchase",
              "closing": "Purchase closing costs", "rehab_draw": "Rehab draw",
              "holding": "Holding (taxes, insurance, utilities)",
              "selling": "Sale closing costs (commission, transfer tax)",
              "investor_payout": "Payout to the investor",
              "rolled_into_deal": "Rolled into another deal",
              "llc1_distribution": "Distribution from the service company (fee payee)",
              "llc2_distribution": "Distribution to LLC 2 (rehab/sale entity)",
              "other_out": "Other money out"}
# ADR-213: escrow events wait for an owner or admin to confirm them
CONFIRM_KINDS = ("escrow_funds_confirmed", "fee_released_at_purchase_closing")
SPLIT_KINDS = ("investor_payout", "rolled_into_deal", "rolled_from_deal")  # principal/return
REFUND = ("yes", "no", "partial")
SECURITY = {"mortgage": "a mortgage on the property, recorded in her favor, securing her "
                        "payout (recommended)",
            "unsecured": "an unsecured promissory note (no lien on the property)"}
MAX_ENTRIES = 500
DEFAULTS = {
    "ownership": {"llc1": {"steady": 50.0, "akeem": 50.0},
                  "llc2": {"steady": 50.0, "akeem": 50.0}},
    # ADR-212: the fee's terms. The payee is blank until Steady types his service company.
    "fee": {"payee": "", "earned_when": EARNED_DEFAULT, "refund_policy": "yes",
            "refund_pct": 100.0, "no_deal_fee": 0.0},
    "security": "mortgage",  # ADR-213: recommended by default
    "investor_entity": "",  # blank: a generic [INVESTOR LLC] until Steady types it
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
    f = out["fee"]  # ADR-212 saves: "closing" and the yes/no refund toggle
    if f.get("earned_when") not in EARNED:
        f["earned_when"] = EARNED_DEFAULT
    if "refund_if_no_close" in f:
        old = f.pop("refund_if_no_close")
        if "refund_policy" not in (saved.get("fee") or {}):
            f["refund_policy"] = "yes" if old else "no"
    out.setdefault("docs_done", [])
    return out


def settings_default() -> dict:
    return json.loads(json.dumps({**DEFAULTS, "docs_done": []}))


def memo_money(db, tenant_id, deal: dict) -> dict | None:
    """What her memo needs from the Money panel: the fee terms and the fee release."""
    if not deal["analysis"].get("waterfall"):
        return None
    return {"settings": settings(db, tenant_id, deal["id"]),
            "fee_release": fee_release(db, tenant_id, deal["id"])}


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
    fee = raw.get("fee") or {}
    if "payee" in fee:
        cur["fee"]["payee"] = " ".join(str(fee.get("payee") or "").split())[:120]
    if "earned_when" in fee:
        if fee["earned_when"] not in EARNED:
            raise Refused("earned_when: " + ", ".join(EARNED))
        cur["fee"]["earned_when"] = fee["earned_when"]
    if "refund_policy" in fee:
        if fee["refund_policy"] not in REFUND:
            raise Refused("refund_policy: yes, no or partial")
        cur["fee"]["refund_policy"] = fee["refund_policy"]
    if "refund_pct" in fee:
        v = _num(fee["refund_pct"], "refund_pct", 0, 100)
        cur["fee"]["refund_pct"] = 100.0 if v is None else v
    if "no_deal_fee" in fee:
        cur["fee"]["no_deal_fee"] = _num(fee["no_deal_fee"], "no_deal_fee", 0, 1_000_000) or 0.0
    if "security" in raw:
        if raw["security"] not in SECURITY:
            raise Refused("security: mortgage (recommended) or unsecured")
        cur["security"] = raw["security"]
    if "docs_done" in raw:
        keys = [k for k, _, _ in DOCS]
        done = raw["docs_done"] or []
        if not isinstance(done, list) or any(k not in keys for k in done):
            raise Refused("docs_done: keys from the documents list")
        cur["docs_done"] = [k for k in keys if k in done]
    if "investor_entity" in raw:
        cur["investor_entity"] = " ".join(str(raw.get("investor_entity") or "").split())[:120]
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
    """Investor, the service company (fee payee), LLC 2 (rehab/sale), then each person."""
    fee = w["fee"]["amount"]
    llc1 = fee  # the whole sourcing fee goes to the payee (the service company)
    llc2 = w["team_profit"] - fee  # the sale side after costs, without the fee
    people = {}
    for who in ("steady", "akeem"):
        a = llc1 * st["ownership"]["llc1"][who] / 100
        b = llc2 * st["ownership"]["llc2"][who] / 100
        people[who] = {"llc1": _r(a), "llc2": _r(b), "total": _r(a + b)}
    return {"investor": w["investor_payout"], "fee": fee, "fee_name": FEE_NAME,
            "payee": st["fee"]["payee"], "terms": fee_terms(st),
            "llc1": _r(llc1), "llc2": _r(llc2), "people": people,
            "ownership": st["ownership"],
            "agreed": bool(st.get("split_agreed")), "agreed_at": st.get("split_agreed_at"),
            "agreed_words": ("Recorded as agreed by Steady" if st.get("split_agreed") else
                             "NOT AGREED: fee and profit splits are a proposal until Steady "
                             "records that everyone agreed."),
            "path": FEE_NOTE, "licensing_note": LICENSING_NOTE, "projected": True}


def _refund_words(f: dict) -> str:
    return {"yes": "refunded in full", "no": "not refunded",
            "partial": f"{f['refund_pct']:g}% refunded"}[f["refund_policy"]]


def _no_deal_words(f: dict) -> str:
    n = f.get("no_deal_fee") or 0
    return (f" A ${_r(n):,} fee is charged if no deal closes (set per deal)." if n > 0 else "")


def fee_terms(st: dict) -> str:
    """When the fee is earned and what happens if the purchase never closes, in words."""
    f = st["fee"]
    if f["earned_when"] == "purchase_closing":
        return ("Earned and paid at purchase closing (acquisition): released from escrow on the "
                "buy-side settlement statement. Once the house is bought the fee is earned, "
                "whatever happens at the sale. If the purchase never closes, all escrowed "
                "funds go back to the investor and no fee is taken." + _no_deal_words(f))
    return (f"Earned {EARNED[f['earned_when']]}; paid from escrow at purchase closing. If "
            f"the purchase never closes, the fee is {_refund_words(f)} and the rest of the "
            "escrowed funds go back to the investor." + _no_deal_words(f))


def refund_policy(st: dict) -> str:
    f = st["fee"]
    return (f"Refund policy if the purchase never closes: the fee is {_refund_words(f)}"
            + ("" if f["earned_when"] != "purchase_closing" else
               " (with the fee earned at purchase closing, none is taken before then)")
            + "." + _no_deal_words(f))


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
                                     "you buy and again when you sell. Put each in purchase "
                                     "closing and sale closing costs."},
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
    plan = i["days"]
    payoff = funds + ret * max(days, plan) / plan  # F x (1 + r), prorated past the plan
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
            "payoff_why": (f"F x (1 + r): her ${funds:,} back plus her ${ret:,} return"
                           + (f", prorated for {days:g} days (past the planned {plan:g})"
                              if days > plan else "")),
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
                    "LTV and the refinance costs are the lender's, not ours."}


# --- the ledger: one account per deal, only what Steady enters ---

def _ledger(db, tenant_id, deal_id: str) -> list[dict]:
    r = _latest(db, tenant_id, f"{LEDGER_KEY}{deal_id}")
    return json.loads(r.content) if r is not None else []


def counts(e: dict) -> bool:
    """Pending escrow events do not count until an owner or admin confirms them."""
    return e.get("status", "recorded") != "pending"


def ledger(db, tenant_id, deal_id: str) -> dict:
    deal = flip.get(db, tenant_id, deal_id)
    rows = sorted(_ledger(db, tenant_id, deal_id), key=lambda e: (e["date"], e["at"]))
    bal = 0.0
    out = []
    by_kind: dict = {}
    for e in rows:
        e = {"status": "recorded", **e}
        if counts(e):
            bal += e["amount"] if e["direction"] == "in" else -e["amount"]
            by_kind[e["kind"]] = by_kind.get(e["kind"], 0) + e["amount"]
        out.append({**e, "balance": round(bal, 2)})
    live = [e for e in out if counts(e)]
    tin = sum(e["amount"] for e in live if e["direction"] == "in")
    tout = sum(e["amount"] for e in live if e["direction"] == "out")
    paid = [e for e in live if e["kind"] in ("investor_payout", "rolled_into_deal")]
    return {"account": f"Deal account: {deal['inputs']['address']} ({deal_id})",
            "entries": out, "balance": round(bal, 2), "in": round(tin, 2),
            "out": round(tout, 2), "by_kind": by_kind,
            "pending": [e for e in out if e["status"] == "pending"],
            "to_investor": {"principal": round(sum(e.get("principal") or 0 for e in paid), 2),
                            "return": round(sum(e.get("return") or 0 for e in paid), 2),
                            "paid_out": round(sum(e["amount"] for e in paid
                                                  if e["kind"] == "investor_payout"), 2),
                            "rolled": round(sum(e["amount"] for e in paid
                                                if e["kind"] == "rolled_into_deal"), 2)},
            "kinds": {"in": LEDGER_IN, "out": LEDGER_OUT},
            "confirm_kinds": list(CONFIRM_KINDS), "split_kinds": list(SPLIT_KINDS),
            "rule": "Only what you enter, from bank statements and settlement statements. Keep "
                    "a separate bank account per deal so this matches it line for line. Escrow "
                    "events count only once an owner or admin confirms them."}


def _date(raw) -> str:
    try:
        d = date.fromisoformat(str(raw or ""))
    except ValueError:
        raise Refused("date: YYYY-MM-DD") from None
    if d > datetime.now(UTC).date():
        raise Refused("date: not in the future (the ledger records what happened)")
    return d.isoformat()


def _entry(kind: str, amount: float, when: str, raw: dict, status: str) -> dict:
    return {"id": uuid.uuid4().hex[:10], "date": when, "kind": kind,
            "label": LEDGER_IN.get(kind) or LEDGER_OUT[kind],
            "direction": "in" if kind in LEDGER_IN else "out", "amount": round(amount, 2),
            "party": " ".join(str(raw.get("party") or "").split())[:120],
            "note": " ".join(str(raw.get("note") or "").split())[:300], "at": _now(),
            "status": status}


def _append(db, tenant_id, user_id, deal_id: str, e: dict) -> None:
    rows = _ledger(db, tenant_id, deal_id)
    if len(rows) >= MAX_ENTRIES:
        raise Refused(f"ledger: {MAX_ENTRIES} entries per deal")
    _put(db, tenant_id, user_id, f"{LEDGER_KEY}{deal_id}", rows + [e])


def add_entry(db, tenant_id, user_id, deal_id: str, raw: dict,
              confirmed: bool = False) -> dict:
    """One ledger line. Escrow events start pending (confirmed=True only when an owner or
    admin is the one recording a bank-checked event). Payouts and rollovers carry her
    principal and her return separately; a rollover also lands in the other deal."""
    flip.get(db, tenant_id, deal_id)
    kind = raw.get("kind")
    if kind not in LEDGER_IN and kind not in LEDGER_OUT:
        raise Refused("kind: one of " + ", ".join([*LEDGER_IN, *LEDGER_OUT]))
    if kind == "rolled_from_deal":
        raise Refused("rolled_from_deal: record the rollover on the deal it leaves")
    when = _date(raw.get("date"))
    target = None
    if kind in SPLIT_KINDS:
        pr = _num(raw.get("principal"), "principal", 0, 100_000_000) or 0.0
        rt = _num(raw.get("return"), "return", 0, 100_000_000) or 0.0
        amount = pr + rt
        if amount <= 0:
            raise Refused("principal and return: her principal and her return, separately")
        if kind == "rolled_into_deal":
            target = str(raw.get("into_deal") or "")
            if target == deal_id:
                raise Refused("into_deal: a different deal")
            try:
                flip.get(db, tenant_id, target)
            except KeyError:
                raise Refused("into_deal: the deal her money rolls into") from None
    else:
        amount = _num(raw.get("amount"), "amount", 0.01, 100_000_000)
        if amount is None:
            raise Refused("amount: the dollars")
    status = ("confirmed" if confirmed else "pending") if kind in CONFIRM_KINDS else "recorded"
    e = _entry(kind, amount, when, raw, status)
    if status == "confirmed":
        e.update(confirmed_by=str(user_id) if user_id else None, confirmed_at=_now())
    if kind in SPLIT_KINDS:
        e.update(principal=round(pr, 2), **{"return": round(rt, 2)})
    if target:
        e["into_deal"] = target
        back = _entry("rolled_from_deal", amount, when,
                      {"party": "Investor (rollover)", "note": f"from deal {deal_id}"},
                      "recorded")
        back.update(principal=round(pr, 2), from_deal=deal_id, **{"return": round(rt, 2)})
        _append(db, tenant_id, user_id, target, back)
    _append(db, tenant_id, user_id, deal_id, e)
    return ledger(db, tenant_id, deal_id)


def confirm_entry(db, tenant_id, user_id, deal_id: str, entry_id: str) -> dict:
    """An owner or admin checked the escrow statement: the event now counts."""
    rows = _ledger(db, tenant_id, deal_id)
    e = next((x for x in rows if x["id"] == entry_id), None)
    if e is None:
        raise KeyError(entry_id)
    if e.get("status") != "pending":
        raise Refused("only a pending escrow event needs confirming")
    e.update(status="confirmed", confirmed_by=str(user_id) if user_id else None,
             confirmed_at=_now())
    _put(db, tenant_id, user_id, f"{LEDGER_KEY}{deal_id}", rows)
    return ledger(db, tenant_id, deal_id)


def drop_entry(db, tenant_id, user_id, deal_id: str, entry_id: str) -> dict:
    rows = _ledger(db, tenant_id, deal_id)
    keep = [e for e in rows if e["id"] != entry_id]
    if len(keep) == len(rows):
        raise KeyError(entry_id)
    _put(db, tenant_id, user_id, f"{LEDGER_KEY}{deal_id}", keep)
    return ledger(db, tenant_id, deal_id)


def fee_release(db, tenant_id, deal_id: str) -> dict | None:
    """The confirmed fee release at purchase closing, if there is one."""
    for e in _ledger(db, tenant_id, deal_id):
        if e["kind"] == "fee_released_at_purchase_closing" and e.get("status") == "confirmed":
            return {"line": LEDGER_OUT[e["kind"]], "amount": e["amount"], "date": e["date"]}
    return None


def _cell(v) -> str:
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # no CSV formulas


def ledger_csv(db, tenant_id, deal_id: str) -> str:
    lg = ledger(db, tenant_id, deal_id)
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow(["account", "date", "type", "in_or_out", "amount", "balance", "status",
                 "principal", "return", "party", "note"])
    for e in lg["entries"]:
        wr.writerow([_cell(lg["account"]), e["date"], e["label"], e["direction"],
                     f"{e['amount']:.2f}", f"{e['balance']:.2f}", e["status"],
                     "" if e.get("principal") is None else f"{e['principal']:.2f}",
                     "" if e.get("return") is None else f"{e['return']:.2f}",
                     _cell(e["party"]), _cell(e["note"])])
    return buf.getvalue()


# --- capital calls: additional funds she must approve (ADR-213) ---

def _with_extra(deal: dict, extra: float) -> dict:
    """The deal re-run as if `extra` more were approved, to check the gate first."""
    inputs = {**deal["inputs"], "extra_funding": flip.approved_calls(deal) + extra}
    return {**deal, "analysis": flip.analyze(inputs)}


def request_call(db, tenant_id, user_id, deal_id: str, raw: dict) -> dict:
    """Steady asks her for more money (amount and reason). Nothing is added until she
    approves it in the portal; it must still pass the protected return gate."""
    rows = flip._rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    deal = flip.get(db, tenant_id, deal_id)
    if not deal["analysis"].get("waterfall"):
        raise Refused("only deals on fixed-return funding take additional funds")
    amount = _num(raw.get("amount"), "amount", 1, 10_000_000)
    reason = " ".join(str(raw.get("reason") or "").split())[:300]
    if amount is None or len(reason) < 5:
        raise Refused("amount and reason: how much more, and why")
    why = flip.blocked(_with_extra(deal, amount))
    if why:
        raise Refused(f"with ${_r(amount):,} more: {why}")
    cur = json.loads(rows[-1].content)
    calls = list(cur.get("capital_calls") or [])
    if sum(1 for c in calls if c["status"] == "requested") >= 3:
        raise Refused("three requests are already waiting for her answer")
    calls.append({"id": uuid.uuid4().hex[:10], "amount": round(amount, 2), "reason": reason,
                  "status": "requested", "requested_at": _now(), "decided_at": None,
                  "decided_via": None})
    flip._write(db, tenant_id, user_id, deal_id, {**cur, "capital_calls": calls}, rows[-1])
    return flip.get(db, tenant_id, deal_id)


def decide_call(db, tenant_id, deal_id: str, call_id: str, decision: str,
                via: str = "investor portal") -> dict:
    """Her answer to a request for additional funds. Approved funds join F and earn r."""
    if decision not in ("approve", "decline"):
        raise Refused("decision: approve or decline")
    rows = flip._rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    cur = json.loads(rows[-1].content)
    calls = [dict(c) for c in cur.get("capital_calls") or []]
    c = next((x for x in calls if x["id"] == call_id), None)
    if c is None:
        raise KeyError(call_id)
    if c["status"] != "requested":
        raise Refused(f"already {c['status']}")
    if decision == "approve":
        why = flip.blocked(_with_extra(flip.get(db, tenant_id, deal_id), c["amount"]))
        if why:
            raise Refused(why)
    c.update(status="approved" if decision == "approve" else "declined",
             decided_at=_now(), decided_via=via)
    flip._write(db, tenant_id, None, deal_id, {**cur, "capital_calls": calls}, rows[-1])
    return flip.get(db, tenant_id, deal_id)


# --- the documents checklist (ADR-213) ---

DOCS = [
    ("agreement", "Investor agreement, signed (from the DRAFT, after the lawyer)",
     "Her fixed return, the fee line, the refund policy and the security, in writing."),
    ("escrow_instructions", "Escrow instructions signed by the investor, including the release "
     "of the Jackson sourcing service fee at purchase closing",
     "The escrow agent can only release the fee if her signed instructions say so."),
    ("purchase_agreement", "Purchase agreement for the property", "What is being bought."),
    ("title", "Title commitment and title insurance", "Clean title before purchase closing."),
    ("buy_settlement", "Buy-side settlement statement showing the fee line paid from escrow",
     "Proof the fee was released at purchase closing, as its own line."),
    ("security", "Recorded mortgage in her favor (or the signed note, if unsecured)",
     "What secures her payout."),
    ("insurance", "Property insurance in force from purchase closing", "Protects the house."),
    ("rehab_budget", "Rehab scope, budget and draw schedule", "What her rehab money buys."),
    ("sale_settlement", "Sale-side settlement statement showing her payout",
     "Proof she was paid F x (1 + r) at the sale closing."),
]


def documents(st: dict) -> list[dict]:
    done = set(st.get("docs_done") or [])
    return [{"key": k, "item": item, "why": why, "done": k in done} for k, item, why in DOCS]


# --- the whole money view, and the agreement draft ---

def _calls(deal: dict) -> list[dict]:
    return list(deal.get("capital_calls") or [])


def view(db, tenant_id, deal_id: str) -> dict:
    deal = flip.get(db, tenant_id, deal_id)
    w = deal["analysis"].get("waterfall")
    if not w:
        raise Refused("this deal isn't on our structure (fee + fixed return): switch its "
                      "investor terms to flat first")
    st = settings(db, tenant_id, deal_id)
    sp = split(w, st)
    return {"deal_id": deal_id, "address": deal["inputs"]["address"], "settings": st,
            "split": sp, "tax": tax(sp, w, st), "refi": refi(w, st),
            "ledger": ledger(db, tenant_id, deal_id), "draws": draws(w, st),
            "gate": w["gate"], "refund_policy": refund_policy(st),
            "security_words": SECURITY[st["security"]], "security_options": SECURITY,
            "earned_options": EARNED, "documents": documents(st),
            "capital_calls": _calls(deal), "fee_release": fee_release(db, tenant_id, deal_id),
            "lending_note": LENDING_NOTE}


def draws(w: dict, st: dict) -> list[dict]:
    """Where her escrowed F goes. The lines add up to F exactly."""
    i, pp = w["inputs"], w["price_parts"]
    fee = w["fee"]["amount"]
    buy = pp["purchase"] + pp["closing_buy"]
    out = [{"what": "At purchase closing: purchase" + (" and purchase closing costs"
                                                        if pp["closing_buy"] else ""),
            "amount": buy},
           {"what": f"{FEE_NAME} (its own line, {EARNED[st['fee']['earned_when']]})",
            "amount": fee}]
    rehab = [_r(i["rehab"] * p / 100) for p in st["draws"]]
    rehab[-1] += pp["rehab"] - sum(rehab)  # rounding lands on the last draw
    for n, (p, amt) in enumerate(zip(st["draws"], rehab, strict=True), 1):
        out.append({"what": f"Rehab draw {n} ({p:g}%, against finished work)", "amount": amt})
    if pp["buffer"]:
        out.append({"what": "Buffer (rehab overrun first; held for the deal)",
                    "amount": pp["buffer"]})
    if pp["holding"]:
        out.append({"what": "Holding costs, funded up front", "amount": pp["holding"]})
    if pp["extra_funding"]:
        out.append({"what": "Additional funds she approved", "amount": pp["extra_funding"]})
    gap = w["funds_required"] - sum(x["amount"] for x in out)
    if gap:
        out[0]["amount"] += gap  # rounding only
    return out


def _m(x) -> str:
    return f"${int(round(x)):,}"


def agreement_md(db, tenant_id, deal_id: str) -> str:
    v = view(db, tenant_id, deal_id)
    deal = flip.get(db, tenant_id, deal_id)
    w = deal["analysis"]["waterfall"]
    i, f, r = w["inputs"], w["fee"], w["return"]
    sp = v["split"]
    st = v["settings"]
    inv = st["investor_entity"] or "[INVESTOR LLC]"
    payee = st["fee"]["payee"] or "[SERVICE COMPANY: Steady to fill]"
    F = w["funds_required"]
    lines = [
        f"# DRAFT investor agreement: {v['address']}", "",
        "**DRAFT, not for signature. Every bracket is for a Pennsylvania real estate lawyer "
        "to fill or rewrite [LAWYER-VERIFY]. Jackson does not send this.**", "",
        f"**Parties:** {inv} (\"Investor\"); [LLC 2 NAME] (\"Company\", the rehab/sale "
        f"entity); {payee} (\"Service Company\", which charges the sourcing service fee); "
        "Steady [LAST NAME] and Akeem [LAST NAME].", "",
        f"1. **Property.** {v['address']}. [LAWYER-VERIFY buyer of record and deed "
        "arrangement.]",
        f"2. **Funding into escrow.** Investor deposits {_m(F)} with [ESCROW AGENT], as two "
        f"separate lines: the property line {_m(w['price_line'])} and the {FEE_NAME} "
        f"{_m(f['amount'])} ({_m(w['price_line'])} + {_m(f['amount'])} = {_m(F)}). Escrow "
        "pays out:",
    ]
    lines += [f"   - {d['what']}: {_m(d['amount'])}" for d in v["draws"]]
    lines += [
        f"3. **{FEE_NAME}.** {_m(f['amount'])}, charged by {payee} for using Jackson to "
        "find and analyze this deal. No purchase contract is assigned or sold to the "
        "Investor. It is its own line, disclosed here before anything is signed, never "
        f"blended into the price. **When earned:** {EARNED[st['fee']['earned_when']]}. "
        f"**Terms:** {fee_terms(st)} **{refund_policy(st)}**",
        "4. **Escrow instructions.** The Investor's signed escrow instructions authorize the "
        "escrow agent to release the fee to the Service Company at purchase closing, as a "
        "line on the buy-side settlement statement. If the purchase never closes, escrow "
        "returns all funds to the Investor"
        + (f", less the {_m(st['fee']['no_deal_fee'])} fee charged if no deal"
           if st["fee"]["no_deal_fee"] else "") + ".",
        f"5. **Fixed return.** At the sale closing, the Investor receives F x (1 + r) = "
        f"{_m(F)} x (1 + {r['pct']:g}%) = **{_m(w['investor_payout'])}** (her {_m(F)} back "
        f"plus {_m(r['usd'])}), whatever the sale price. The return is on the whole amount "
        "she funds, the fee included. The Company keeps everything above that and bears any "
        "shortfall. [LAWYER-APPROVED WORDING]",
        f"6. **Timeline.** Target {i['days']:g} days from purchase closing to sale closing. "
        "If the property is held longer (for example to refinance), the payoff is F x "
        "(1 + r) prorated by days past the target, paid at the sale closing or when a "
        "refinance pays her off.",
        "7. **Additional funds.** If more money is needed, the Company asks in writing "
        "(amount and reason). It is added only if the Investor approves it (in the portal "
        "or in writing); approved funds join F and earn the same r.",
        f"8. **Security.** Her payout is secured by {SECURITY[st['security']]}. "
        "[LAWYER-VERIFY lien position and recording.]",
        "9. **Rehab overruns** are paid from the buffer first, then by the Company, never "
        "from more of the Investor's money without her approval (paragraph 7).",
        f"10. **Related parties.** {payee} and the Company are owned by Steady [and "
        "Akeem], who also manage the rehab. They receive the sourcing service fee and "
        "whatever the sale makes above her payout. [LAWYER-VERIFY disclosure wording.]",
        "11. **Records.** The deal has its own bank account and ledger; escrow events are "
        "confirmed against the escrow statements, and the Investor may see them on request.",
        "12. **Not a security / lending / no advice.** [LAWYER-VERIFY whether a fixed return "
        "needs securities or lending treatment.] Numbers are projections from our estimates.",
        "",
        "Signed: ____________ (Investor)   ____________ (Company)   ____________ (Service "
        "Company)   Date: ________", "",
        f"_Split between the team: {sp['agreed_words']}_", "",
        f"_Notes for Steady: {LICENSING_NOTE} {LENDING_NOTE}_", ""]
    return "\n".join(lines)

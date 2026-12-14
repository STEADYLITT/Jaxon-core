"""ADR-234: the deal agent. Every verdict (ADR-228) gets the three ways to make money on it,
a 0-100 deal score that ranks it, a check of how much its comps can be trusted, and the
next steps; the daily run says which BUYs are new.

Offers (most to pay), all from the same ARV and rehab the verdict used:
- Flip, 70% rule: 70% of ARV minus rehab (the verdict's max offer).
- Flip, profit target: the highest price that still leaves MIN_PROFIT after the Pennsylvania
  closing, holding and selling defaults (ADR-186), worked out with the analyzer itself.
- Wholesale: the 70% max minus your assignment fee (WHOLESALE_FEE, an editable default);
  that is the most to sign the seller's contract for so a flipper still buys it. Act 52 of
  2024: assigning for a fee needs a PA license and written disclosures (ADR-195).
- Rental (BRRRR): the price at which a cash-out refinance at REFI_LTV of the ARV pays back
  the price, the rehab and the buying costs, so no cash stays in the deal. The lender's
  loan-to-value is an assumption, not a quote.

The score is Jackson's ranking, not a prediction: profit (35), return on the cash in (20),
cushion between all-in cost and ARV (15), confidence in the comps (20) and timing (10).
A BUY he'll likely be outbid on loses 15. A PASS caps at 30 and a MAYBE at 45, so a BUY
always ranks above them.

Rule Zero: no number is made up. Every offer says what it assumes; ARV and rehab stay
ESTIMATES with their sources; nothing is bid, offered, sent or bought from here.
"""

from __future__ import annotations

import statistics
from datetime import UTC, date, datetime

MIN_PROFIT = 20_000  # same bar as the verdict (re_verdict.MIN_PROFIT)
WHOLESALE_FEE = 10_000  # default assignment fee; editable per deal in the wholesale desk
REFI_LTV = 0.75  # assumed cash-out refinance, share of ARV
ALERT_KEY = "re:alerts:"
ALERT_MIN_SCORE = 60
LABEL = ("Most-to-pay numbers by strategy, from the same ARV and rehab estimates. The "
         "wholesale fee and the refinance loan-to-value are Jackson's defaults, not quotes. "
         "Nothing is bid or offered from here.")
SCORE_RULE = ("Deal score 0-100, Jackson's ranking, not a prediction: profit 35, return on "
              "cash 20, cushion under the ARV 15, comps confidence 20, timing 10; likely "
              "outbid -15. PASS caps at 30, MAYBE at 45.")


def _usd(n) -> str:
    return f"${round(n):,}"


def _floor(n: float, step: int = 500) -> int:
    return int(n // step * step)


# --- offers by strategy ---

def _analysis(f: dict, price: float) -> dict | None:
    """The analyzer's answer at this price with the PA defaults (same as the verdict)."""
    from . import flip, flip_research

    scope = f.get("scope") or "mid"
    pa = flip_research.pa_defaults(f.get("address") or "", f.get("county"), price, None,
                                   None)
    try:
        return flip.analyze(flip.clean({
            "address": f.get("address") or "unknown address", "asking_price": price,
            "arv": f["arv"], "rehab": f["rehab"],
            "months": flip_research.SCOPES[scope]["months"][1],
            "selling_pct": pa["selling_pct"], "holding_monthly": pa["holding_monthly"],
            "closing_buy": pa["closing_buy"]})) | {"closing_buy_pct": pa["closing_buy_pct"]}
    except (flip.Refused, KeyError, TypeError, ValueError):
        return None


def target_price(f: dict, profit: float = MIN_PROFIT) -> int | None:
    """The highest price (to $500) that still leaves `profit` after every PA default cost.
    Profit falls in a straight line as the price rises (the buying costs are a share of the
    price), so two analyzer runs give the line and a third checks the answer."""
    arv = float(f["arv"])
    a0, a1 = _analysis(f, 1.0), _analysis(f, max(arv / 2, 2.0))
    if a0 is None or a1 is None or a0["profit"] < profit:
        return None  # even a free house doesn't clear the bar
    slope = (a1["profit"] - a0["profit"]) / (max(arv / 2, 2.0) - 1.0)
    if slope >= 0:
        return None
    p = _floor(1.0 + (profit - a0["profit"]) / slope)
    for _ in range(4):  # rounding: step down until the analyzer agrees
        chk = _analysis(f, max(p, 1))
        if chk is not None and chk["profit"] >= profit:
            return max(p, 0)
        p -= 500
    return max(p, 0)


def offers(f: dict, fee: float = WHOLESALE_FEE, ltv: float = REFI_LTV) -> dict | None:
    """Most to pay by strategy, with the price (if any) checked against each."""
    arv, rehab = f.get("arv"), f.get("rehab")
    if not arv or rehab is None:
        return None
    price = f.get("price")
    mao70 = round(0.7 * arv - rehab)
    tgt = target_price(f)
    a = _analysis(f, max(price or mao70, 1))
    buy_pct = (a or {}).get("closing_buy_pct") or 0
    rental = _floor((ltv * arv - rehab) / (1 + buy_pct / 100))
    whole = round(mao70 - fee)
    rows = [
        {"key": "flip_70", "label": "Flip (70% rule)", "most": mao70,
         "how": f"70% of ARV {_usd(arv)} minus rehab {_usd(rehab)}"},
        {"key": "flip_target", "label": f"Flip ({_usd(MIN_PROFIT)} profit)", "most": tgt,
         "how": (f"highest price that still clears {_usd(MIN_PROFIT)} after PA closing, "
                 "holding and selling defaults" if tgt is not None else
                 f"no price clears {_usd(MIN_PROFIT)} on these estimates")},
        {"key": "wholesale", "label": "Wholesale (assign)", "most": whole,
         "how": f"flipper's 70% max {_usd(mao70)} minus your {_usd(fee)} fee (default; "
                "Act 52: needs a PA license and disclosures)"},
        {"key": "rental", "label": "Rental (BRRRR)", "most": rental,
         "how": f"a cash-out refinance at {round(ltv * 100)}% of ARV pays back price, rehab "
                "and buying costs (assumed loan-to-value, not a lender quote)"},
    ]
    for r in rows:
        m = r["most"]
        r["works"] = None if m is None or not price else (m >= price)
        r["room"] = None if m is None or not price else round(m - price)
        if m is not None and m <= 0:
            r["works"] = False
    usable = [r for r in rows if r["most"] is not None and r["most"] > 0]
    best = max(usable, key=lambda r: r["most"]) if usable else None
    return {"rows": rows, "best": best["key"] if best else None,
            "best_line": (f"Best exit: {best['label']}, up to {_usd(best['most'])}"
                          + (f" (asking {_usd(price)})" if price else "")) if best else None,
            "label": LABEL}


# --- how far the comps can be trusted ---

def comp_check(comps: list[dict]) -> dict:
    """Spread and outliers of the comps' $ per sqft (or price where there's no size), and
    how recent they are. Information only: the ARV the verdict used is unchanged."""
    vals = [c.get("per_sqft") or c.get("sale_price") or c.get("price") for c in comps]
    vals = [float(v) for v in vals if v]
    out = {"n": len(vals), "spread_pct": None, "outliers": [], "recent_6mo": 0,
           "basis": "$ per sqft" if any(c.get("per_sqft") for c in comps) else "price"}
    if not vals:
        return out
    today = datetime.now(UTC).date()
    for c in comps:
        try:
            d = date.fromisoformat(str(c.get("sale_date") or c.get("date") or "")[:10])
        except ValueError:
            continue
        if (today - d).days <= 183:
            out["recent_6mo"] += 1
    if len(vals) >= 3:
        med = statistics.median(vals)
        qs = statistics.quantiles(vals, n=4, method="inclusive")
        iqr = qs[2] - qs[0]
        out["spread_pct"] = round(iqr / med * 100) if med else None
        if len(vals) >= 5 and iqr > 0:
            lo, hi = qs[0] - 1.5 * iqr, qs[2] + 1.5 * iqr
            for c in comps:
                v = c.get("per_sqft") or c.get("sale_price") or c.get("price")
                if v and not lo <= float(v) <= hi:
                    out["outliers"].append(c.get("address"))
    return out


def comp_risks(ck: dict) -> list[str]:
    r = []
    if ck["spread_pct"] is not None and ck["spread_pct"] > 40:
        r.append(f"Comps spread wide: the middle half of their {ck['basis']} differ by "
                 f"{ck['spread_pct']}% of the median. Pick the renovated ones before you bid.")
    if ck["outliers"]:
        r.append(f"{len(ck['outliers'])} comp(s) look out of line (maybe a family or "
                 f"distressed sale): {', '.join(str(a) for a in ck['outliers'][:3])}.")
    return r


# --- the score ---

def _days_to(iso, today: date | None = None) -> int | None:
    try:
        d = date.fromisoformat(str(iso)[:10]) if iso else None
    except ValueError:
        return None
    return (d - (today or datetime.now(UTC).date())).days if d else None


def score(v: dict, f: dict) -> dict:
    """0-100 and a grade, with each part shown."""
    parts = {}
    call = v.get("call")
    if v.get("sale_passed"):
        return {"score": 0, "grade": "F", "parts": {"sale passed": 0}, "rule": SCORE_RULE}
    arv, rehab = f.get("arv"), f.get("rehab")
    profit = v.get("profit")
    basis = f.get("price") or v.get("max_offer")
    if profit is not None:
        parts["profit"] = round(max(0, min(profit / 50_000, 1)) * 35)
        cash = (basis or 0) + (rehab or 0)
        if cash > 0:
            parts["return on cash"] = round(max(0, min(profit / cash / 0.30, 1)) * 20)
    if arv and basis is not None and rehab is not None:
        cushion = (arv - basis - rehab) / arv
        parts["cushion"] = round(max(0, min(cushion / 0.40, 1)) * 15)
    parts["confidence"] = {"high": 20, "medium": 12, "low": 5}.get(v.get("confidence"), 0)
    days = _days_to(f.get("sale_date"), f.get("today"))
    if days is None:
        parts["timing"] = 6 if call == "BUY" else 0
    else:
        parts["timing"] = 10 if 3 <= days <= 45 else 7 if 0 <= days < 3 or days <= 90 else 3
    total = sum(parts.values())
    if v.get("outbid"):
        parts["likely outbid"] = -15
        total -= 15
    cap = {"PASS": 30, "MAYBE": 45}.get(call, 100)
    total = max(0, min(total, cap))
    grade = "A" if total >= 80 else "B" if total >= 65 else "C" if total >= 50 else (
        "D" if total >= 30 else "F")
    return {"score": total, "grade": grade, "parts": parts, "rule": SCORE_RULE}


# --- next steps, in order ---

def next_steps(v: dict, f: dict) -> list[str]:
    call = v.get("call")
    s = []
    if call == "MAYBE":
        s += [m for m in v.get("missing") or []]
    if call == "BUY":
        if f.get("judgment") or f.get("sale_date"):
            s.append("Pull the county docket and run a title search: other liens can survive "
                     "a sheriff sale.")
            s.append("Drive by and look from the street (sheriff-sale houses can't be "
                     "toured): check the roof, windows and whether it's lived in.")
        else:
            s.append("Walk it with a contractor and get a written rehab bid.")
        s.append("Check the comps: keep the renovated sales, drop the rough ones.")
        if v.get("max_offer"):
            s.append(f"Set your ceiling at {_usd(v['max_offer'])} and don't go past it.")
    if call == "PASS" and not v.get("sale_passed"):
        s.append("Nothing to do unless the price drops under the best exit above.")
    return s


# --- put it together ---

def enrich(v: dict, f: dict) -> dict:
    """Adds offers, comp check, score, card comps and next steps to a verdict (in place)."""
    comps = f.get("comps") or []
    ck = comp_check(comps)
    v["comp_check"] = ck
    if v.get("call") in ("BUY", "PASS", "MAYBE") and ck["n"]:
        for r in comp_risks(ck):
            if r not in v["risks"]:
                v["risks"].append(r)
    v["offers"] = None if v.get("sale_passed") else offers(f)
    if v["offers"] and f.get("price") and v.get("call") == "PASS":
        # a flip PASS can still be a wholesale or rental deal: say which, if any
        ok = [r for r in v["offers"]["rows"] if r["works"] and r["key"] != "flip_70"]
        if ok:
            v["other_exit"] = f"Works as {ok[0]['label']} (up to {_usd(ok[0]['most'])})."
    sc = score(v, f)
    v["deal_score"], v["grade"], v["score_parts"] = sc["score"], sc["grade"], sc["parts"]
    v["card_comps"] = [{"address": c.get("address"), "price": c.get("sale_price") or c.get(
        "price"), "date": c.get("sale_date") or c.get("date"), "sqft": c.get("sqft"),
        "per_sqft": c.get("per_sqft"), "miles": c.get("distance") or c.get("miles"),
        "kind": "listing (asking)" if f.get("paid") else "sold",
        "outlier": c.get("address") in ck["outliers"]} for c in comps[:6]]
    v["next_steps"] = next_steps(v, f)
    return v


def rank_key(v: dict):
    """Home's order: BUYs he can likely win first, then by score, then profit."""
    return (bool(v.get("outbid")), -(v.get("deal_score") or 0), -(v.get("profit") or 0))


# --- alerts: the BUYs that are new since the last run ---

def _records(db, tenant_id):
    from sqlalchemy import select

    from .models import MemoryRecord

    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{ALERT_KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.key)).all()


def alerts(db, tenant_id, user_id, today: date | None = None) -> dict:
    """Which BUY leads scored ALERT_MIN_SCORE+ weren't BUYs on the last run, saved so the
    next run compares against today. Nothing is sent: Home and the brief show it."""
    import json

    from . import re_hub, re_verdict
    from .models import MemoryRecord

    today = today or datetime.now(UTC).date()
    key = f"{ALERT_KEY}{today.isoformat()}"
    rows = _records(db, tenant_id)
    mine = next((r for r in rows if r.key == key), None)
    before = [r for r in rows if r.key < key]
    seen = set(json.loads(before[-1].content).get("buys") or []) if before else set()
    buys = []
    for ld in re_hub.hub(db, tenant_id, today)["leads"]:
        if ld.get("status") == "dismissed":
            continue
        v = re_verdict.for_lead(ld, today)
        if v["call"] == "BUY":
            buys.append((ld["id"], v))
    new = [(i, v) for i, v in buys if i not in seen and (v.get("deal_score") or 0) >=
           ALERT_MIN_SCORE]
    new.sort(key=lambda x: rank_key(x[1]))
    rec = {"date": today.isoformat(), "buys": [i for i, _ in buys],
           "new": [{"lead_id": i, "address": v["address"], "score": v.get("deal_score"),
                    "grade": v.get("grade"), "profit": v.get("profit"), "line": v["line"]}
                   for i, v in new[:10]]}
    if new:
        top = new[0][1]
        rec["line"] = (f"{len(new)} new BUY deal(s) scored {ALERT_MIN_SCORE}+; best: "
                       f"{top['address']} (score {top.get('deal_score')}, profit about "
                       f"{_usd(top.get('profit') or 0)})")
    else:
        rec["line"] = (f"No new BUY scored {ALERT_MIN_SCORE}+ since the last run "
                       f"({len(buys)} BUY(s) in all)")
    if mine is not None:
        mine.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=key, impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(rec),
                        supersedes_id=mine.id if mine is not None else None))
    db.flush()
    return rec


def latest(db, tenant_id) -> dict | None:
    import json

    rows = _records(db, tenant_id)
    return json.loads(rows[-1].content) if rows else None

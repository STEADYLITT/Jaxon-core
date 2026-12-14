"""ADR-228: the verdict. One line per deal: BUY, PASS or MAYBE, with the numbers that made it.

  BUY: 45 Pine Rd, York, PA 17401 - ARV $210,000, rehab $70,000 (estimate), max offer
  $77,000, profit about $40,000 (high confidence). Comps: 5 sold within 1 mile (10 Pine Rd
  $210,000 Nov 12, 2026; ...).

Rules (Steady's):
- Never invent a number. ARV comes from comps (county sale records or RentCast listings),
  the rehab is Jackson's ESTIMATE by size and scope unless someone typed one, and every
  number carries its source and date.
- Max offer = 70% of ARV minus rehab.
- The price is the list's asking price when it has one. A sheriff sale has none: the max
  offer becomes the most to bid, and the profit is worked out at that bid. What the owner
  owes on the judgment is a lien line, never the price.
- BUY when the profit at the price (or the max bid) is at least MIN_PROFIT and the max
  offer is at least MIN_OFFER. PASS when the numbers say no, with the reason. MAYBE when
  something is missing, and it says exactly what.
- Profit uses the Pennsylvania defaults (transfer tax, closing, holding, selling; ADR-186)
  and the scope's middle months; every one is an estimate and the label says so.
"""

from __future__ import annotations

from datetime import date

from . import flip, flip_research

MIN_PROFIT = 20_000
MIN_OFFER = 15_000
LABEL = ("Estimates from the sources named, not an appraisal. The rehab is an ESTIMATE until "
         "a contractor bids it. Check before you bid or offer.")


def _usd(n) -> str:
    return f"${round(n):,}"


def _day(iso: str | None) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso or "")
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def _street(addr: str | None) -> str:
    return " ".join(w.capitalize() if w.isalpha() and len(w) > 1 else w
                    for w in str(addr or "").split(",")[0].split()) or "?"


def street_of(addr: str) -> str:
    """ADR-230: the street for the one line. '45 Pine Road, York, PA' -> '45 Pine Road';
    a sheriff list's '45 PINE RD YORK PA 17401' -> '45 Pine Rd'."""
    if "," in addr:
        return addr.split(",")[0].strip()
    if addr != addr.upper():
        return addr
    from .flip_research import SUFFIXES

    words = addr.split()
    cut = next((i for i, w in enumerate(words) if i >= 2 and w in SUFFIXES), None)
    return _street(" ".join(words[:cut + 1] if cut is not None else words))


def comps_words(comps: list[dict], paid: bool, n: int = 3) -> str | None:
    """'3 sold within 1 mile (10 Pine Rd $210,000 Nov 12, 2026, 0.2 mi; ...)'."""
    if not comps:
        return None
    bits = []
    for c in comps[:n]:
        d = f", {c['distance']:.1f} mi" if isinstance(c.get("distance"), (int, float)) else ""
        bits.append(f"{_street(c.get('address'))} {_usd(c['sale_price'])} "
                    f"{_day(c.get('sale_date'))}{d}")
    what = ("nearby listing(s), asking prices (RentCast)" if paid
            else "sold nearby (county sale records)")
    return f"{len(comps)} {what}: " + "; ".join(bits)


def confidence(n: int, paid: bool, basis: str | None, months: int | None) -> str:
    if not paid and n >= 5 and basis != "sale_price" and (months or 12) <= 12:
        return "high"
    if (not paid and n >= 3) or (paid and n >= 5):
        return "medium" if basis != "sale_price" and (months or 12) <= 12 else "low"
    return "low"


def judge(f: dict) -> dict:
    """The call (below), then ADR-234: offers by strategy, the deal score, a check of the
    comps and the next steps. The call and its line are unchanged by the extras."""
    from . import re_deal

    return re_deal.enrich(_judge(f), f)


def _judge(f: dict) -> dict:
    """f: address, county, price (+price_src), arv (+arv_low, arv_high, arv_src, arv_date),
    comps, paid, basis, months_back, rehab (+rehab_src), sqft, market_value, judgment,
    why_no_arv, scope. Returns the call, the one line and every number with its source."""
    addr = f.get("address") or "?"
    short = street_of(addr)
    out = {"call": "MAYBE", "address": addr, "max_offer": None, "profit": None,
           "confidence": None, "missing": [], "risks": [], "label": LABEL,
           "numbers": {}}
    comps = f.get("comps") or []
    paid = bool(f.get("paid"))
    cw = comps_words(comps, paid)
    if f.get("judgment"):
        out["risks"].append(f"Owes {_usd(f['judgment'])} on the judgment (a lien, not a "
                            "price; other liens may sit behind it: title search first).")
    mv = f.get("market_value") or {}
    if mv.get("value"):
        out["numbers"]["market_value"] = {"value": mv["value"], "source": mv.get("source"),
                                          "date": mv.get("date")}
    arv, rehab = f.get("arv"), f.get("rehab")
    if arv:
        out["numbers"]["arv"] = {"value": round(arv), "low": f.get("arv_low"),
                                 "high": f.get("arv_high"), "source": f.get("arv_src"),
                                 "date": f.get("arv_date")}
    if rehab is not None:
        out["numbers"]["rehab"] = {"value": round(rehab), "source": f.get("rehab_src")
                                   or "ESTIMATE"}
    if f.get("price"):
        out["numbers"]["price"] = {"value": round(f["price"]), "source": f.get("price_src")}
    sd = _sale_day(f.get("sale_date"))
    today = f.get("today") or date.today()
    if sd and sd < today and not f.get("price"):
        # ADR-233: the sheriff sale already happened. No max bid to make; it's a PASS until
        # Steady types the new date (sales are often postponed).
        out["call"] = "PASS"
        out["sale_passed"] = True
        out["line"] = (f"PASS: {short} - its sheriff sale was {_day(sd.isoformat())} and "
                       "that date has passed. If the sale was postponed, update the date "
                       "and Jackson checks it again.")
        return out
    # what's missing, exactly
    if not arv:
        out["missing"].append("ARV: " + (f.get("why_no_arv") or
                                         "needs at least 3 comps nearby; none yet."))
    if rehab is None:
        out["missing"].append("Rehab: needs the living area (sqft) to estimate it; type it "
                              "or a contractor's number.")
    if out["missing"]:
        out["line"] = f"MAYBE: {short} - " + " ".join(
            m if m.endswith(".") else m + "." for m in out["missing"])
        if cw:
            out["line"] += f" Comps: {cw}."
        return out
    mao = round(0.7 * arv - rehab)
    out["max_offer"] = mao
    out["confidence"] = confidence(len(comps), paid, f.get("basis"), f.get("months_back"))
    if mv.get("value") and arv < mv["value"]:
        out["risks"].append(f"The ARV is under RentCast's as-is value ({_usd(mv['value'])}): "
                            "the comps may be weak; check them.")
        out["confidence"] = "low"
    sz = f.get("assumed_sqft")
    if sz:  # ADR-231: sized like the comps, so say it everywhere and keep it low
        out["risks"].append(f"Size assumed: about {sz:,} sqft, like the sold comps (this "
                            "house's own size isn't on record): get the real size before "
                            "you bid.")
        out["confidence"] = "low"
    price = f.get("price")
    head = (f"ARV {_usd(arv)}, rehab {_usd(rehab)} (estimate"
            + (f", size assumed about {sz:,} sqft" if sz else "") + f"), max offer {_usd(mao)}")
    tail = f" Comps: {cw}." if cw else ""
    if mao <= 0:
        out["call"] = "PASS"
        out["line"] = (f"PASS: {short} - the rehab ({_usd(rehab)}) eats the ARV "
                       f"({_usd(arv)}): the 70% max offer is {_usd(mao)}.{tail}")
        return out
    if price and price > mao:
        out["call"] = "PASS"
        out["line"] = (f"PASS: {short} - asking {_usd(price)} is over the {_usd(mao)} max "
                       f"offer ({head}).{tail}")
        return out
    basis = price or mao
    profit = _profit(f, basis)
    if profit is None:
        out["line"] = f"MAYBE: {short} - {head}; the profit couldn't be worked out.{tail}"
        out["missing"].append("Profit: the numbers didn't add up; open it on the Deal Desk.")
        return out
    out["profit"] = profit
    at = f"at {_usd(price)}" if price else f"if you win it at {_usd(mao)} (bid no more)"
    jd = f.get("judgment")
    if not price and jd and jd > mao:
        # ADR-232: at a sheriff sale the lender can bid up to what it's owed; above the max
        # offer that means Steady will likely be outbid. Say it in the line, not only below.
        at += f"; the lender can bid up to its {_usd(jd)} judgment, so you'll likely be outbid"
        out["risks"].append(f"Likely outbid: the lender can bid up to its {_usd(jd)} "
                            f"judgment, over your {_usd(mao)} max. Don't chase it past "
                            f"{_usd(mao)}.")
        out["outbid"] = True
    conf = f"({out['confidence']} confidence)"
    if profit >= MIN_PROFIT and mao >= MIN_OFFER:
        out["call"] = "BUY"
        out["line"] = f"BUY: {short} - {head}, profit about {_usd(profit)} {at} {conf}.{tail}"
        if sd and not price:  # ADR-233: when to show up with the money
            days = (sd - today).days
            out["line"] += (" Sheriff sale is today." if days == 0 else
                            f" Sheriff sale {_day(sd.isoformat())} (in {days} day"
                            f"{'' if days == 1 else 's'}).")
    else:
        out["call"] = "PASS"
        why = (f"profit about {_usd(profit)} {at} is under {_usd(MIN_PROFIT)}"
               if profit < MIN_PROFIT else f"the max offer {_usd(mao)} is too small to bother")
        out["line"] = f"PASS: {short} - {why} ({head}) {conf}.{tail}"
    return out


def _profit(f: dict, price: float) -> int | None:
    scope = f.get("scope") or "mid"
    pa = flip_research.pa_defaults(f.get("address") or "", f.get("county"), price, None, None)
    try:
        a = flip.analyze(flip.clean({
            "address": f.get("address") or "unknown address", "asking_price": price,
            "arv": f["arv"], "rehab": f["rehab"],
            "months": flip_research.SCOPES[scope]["months"][1],
            "selling_pct": pa["selling_pct"], "holding_monthly": pa["holding_monthly"],
            "closing_buy": pa["closing_buy"]}))
    except (flip.Refused, KeyError, TypeError):
        return None
    return round(a["profit"])


# --- adapters: a lead row, a typed property, a desk check ---

def _sale_day(iso) -> date | None:
    try:
        return date.fromisoformat(str(iso)[:10]) if iso else None
    except ValueError:
        return None


def for_lead(ld: dict, today: date | None = None) -> dict:
    comps = ld.get("comps") or []
    src = ld.get("comps_source") or (comps[0].get("source") if comps else None) or ""
    paid = "RentCast" in src
    rng = ld.get("arv_range") or [None, None]
    arv_src = None
    if ld.get("arv"):
        arv_src = (f"ESTIMATE from {len(comps)} nearby listings (RentCast)" if paid
                   else ld.get("arv_is") or "the lead list")
    return judge({
        "address": ld.get("address"), "county": ld.get("county"),
        "price": ld.get("price"), "price_src": "the lead list (asking)",
        "arv": ld.get("arv"), "arv_low": rng[0], "arv_high": rng[1], "arv_src": arv_src,
        "arv_date": ld.get("researched"), "comps": comps, "paid": paid,
        # ADR-231: a sale-price ARV (no living areas) is never high confidence
        "basis": "sale_price" if ld.get("arv_basis") == "sale_price" or "not adjusted for "
                 "size" in str(ld.get("arv_is") or "") else None,
        "assumed_sqft": ld.get("assumed_sqft"),
        "rehab": ld.get("rehab"), "rehab_src": ld.get("rehab_is") or "ESTIMATE",
        "sqft": ld.get("sqft"), "market_value": ld.get("market_value"),
        "judgment": ld.get("judgment"), "sale_date": ld.get("sale_date"), "today": today,
        "why_no_arv": ld.get("research_note") or (
            _not_yet(ld) if not ld.get("researched") else None)})


def _not_yet(ld: dict) -> str:
    """ADR-230: why a lead has no comps yet, truthfully: the daily run only looks where it
    can (free county records, or RentCast once it works)."""
    from . import county_comps, rentcast_comps
    from . import flip_research as fr

    county = ld.get("county")
    if (fr.in_philadelphia(ld.get("address") or "") or county in county_comps.SOURCES
            or rentcast_comps.status()["mode"] == "ready"):
        return "comps not looked up yet; the daily run does it"
    return (f"{county + ' County' if county else 'this county'} doesn't publish sale prices "
            "for free; Jackson fills the ARV in once RentCast (paid) is connected")


def for_property(p: dict, a: dict) -> dict:
    """A typed address (ADR-206 record) and its analysis."""
    facts = p.get("facts") or {}
    r = p.get("research") or {}
    comps = a.get("comps") or []
    paid = str(r.get("mode") or "").startswith("PAID")
    arv, rehab = a.get("arv"), a.get("rehab")
    return judge({
        "address": p["address"], "county": p.get("county"),
        "price": facts.get("asking_price"), "price_src": "typed by you",
        "arv": arv["base"] if arv else None, "arv_low": (arv or {}).get("low"),
        "arv_high": (arv or {}).get("high"),
        "arv_src": ((arv or {}).get("from") or "comps") + (
            f" ({len(comps)} nearby listings, RentCast)" if paid and arv else ""),
        "arv_date": str(r.get("at") or "")[:10] or None, "comps": comps, "paid": paid,
        "rehab": rehab["base"] if rehab else None,
        "rehab_src": "ESTIMATE: " + (rehab or {}).get("from", ""),
        "market_value": r.get("market_value"), "scope": p.get("scope"),
        "why_no_arv": r.get("note")})


def for_check(c: dict, r: dict) -> dict:
    """A Deal Desk check (re_desk.check's answer c, and flip_research.research's r)."""
    arv, rehab = c.get("arv"), c.get("rehab")
    comps = c.get("comps") or []
    rc = r.get("comps") or {}
    return judge({
        "address": c["address"], "county": c.get("county"),
        "price": (c.get("asking") or {}).get("amount"),
        "price_src": (c.get("asking") or {}).get("source"),
        "arv": arv["base"] if arv else None, "arv_low": (arv or {}).get("low"),
        "arv_high": (arv or {}).get("high"), "arv_src": (arv or {}).get("source"),
        "arv_date": date.today().isoformat() if arv else None,
        "comps": comps, "paid": bool(rc.get("paid")), "basis": rc.get("basis"),
        "months_back": rc.get("months"),
        "rehab": rehab["base"] if rehab else None, "rehab_src": (rehab or {}).get("source"),
        "market_value": ({**rc["estimate"], "source": rc.get("source"),
                          "date": date.today().isoformat()} if rc.get("estimate") else None),
        "judgment": (c.get("lien") or {}).get("amount"),
        "scope": c.get("scope"), "why_no_arv": rc.get("note")})

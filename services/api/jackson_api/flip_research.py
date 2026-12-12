"""ADR-190: address-first deal research for the Flip Deal Desk.

Steady types an address and Jackson proposes:
- an ARV range from sold comps it actually found, each with its public-record link;
- a rehab range by scope (cosmetic, mid, heavy), from per-sqft and line-item assumptions
  he can change;
- a timeline;
- low, base and high cases run through the analyzer (ADR-186).
Every proposed number is editable and labelled ESTIMATE.

Rule Zero: no paid API and no new key. BatchData stays MOCK. Comps come only from free
official public records:
- Philadelphia: the Office of Property Assessment's open data (OPA, Carto SQL, no key).
- York and Adams (ADR-225): the counties' own open parcel records, located by the Census
  Bureau's free geocoder (county_comps).
- Other counties: no free source publishes sale prices. Jackson says so and leaves ARV for
  Steady to type from Akeem's MLS comps (or BatchData, paid).

No language model makes up a comp, a price or an ARV. If the lookup fails or finds
nothing, the result says so.

The rehab and timeline numbers are assumptions, not data about the house. They are shown
as such so Steady can change them, and they are labelled "verify with a contractor bid".
"""

import re
import statistics
from datetime import UTC, datetime, timedelta

import httpx

LABEL = "ESTIMATE, verify with Akeem's comps and a contractor bid"
CARTO = "https://phl.carto.com/api/v2/sql"
OPA_LINK = "https://property.phila.gov/?p={}"
MONTHS_BACK = 12
MIN_PRICE = 20_000  # nominal transfers ($1 deeds and family sales) are not comps
MAX_COMPS = 25

# Assumptions Steady can change; per square foot of living area, low / base / high.
SCOPES = {
    "cosmetic": {"label": "Cosmetic (paint, floors, fixtures, light kitchen and bath)",
                 "per_sqft": (15, 25, 35), "months": (3, 4, 5),
                 "items": [("Paint, inside and out", 0.25), ("Flooring", 0.30),
                           ("Kitchen refresh", 0.20), ("Bath refresh", 0.15),
                           ("Fixtures, lights, hardware", 0.10)]},
    "mid": {"label": "Mid (new kitchen and baths, floors, some systems)",
            "per_sqft": (35, 50, 65), "months": (4, 6, 8),
            "items": [("Kitchen", 0.25), ("Bathrooms", 0.20), ("Flooring", 0.15),
                      ("Paint", 0.10), ("HVAC / electrical / plumbing repairs", 0.20),
                      ("Windows, doors, exterior", 0.10)]},
    "heavy": {"label": "Heavy (roof, systems, layout, structural)",
              "per_sqft": (65, 90, 120), "months": (6, 8, 12),
              "items": [("Roof", 0.12), ("HVAC", 0.12), ("Electrical", 0.12),
                        ("Plumbing", 0.12), ("Kitchen", 0.15), ("Bathrooms", 0.12),
                        ("Structure / framing / layout", 0.10),
                        ("Floors, paint, finishes", 0.10), ("Permits and dumpsters", 0.05)]},
}
_ABBR = {"STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN",
         "PLACE": "PL", "BOULEVARD": "BLVD", "COURT": "CT", "TERRACE": "TER",
         "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}


def in_philadelphia(address: str) -> bool:
    a = address.upper()
    return bool(re.search(r"\bPHILA(DELPHIA)?\b", a) or re.search(r"\b191\d\d\b", a))


def opa_street(address: str) -> str:
    """'123 North 15th Street, Philadelphia, PA 19121' -> '123 N 15TH ST' (OPA style)."""
    street = address.split(",")[0].upper()
    street = re.sub(r"[^A-Z0-9 ]", " ", street)
    words = [_ABBR.get(w, w) for w in street.split()]
    if "," not in address:
        # ADR-227: sheriff lists write '45 PINE RD YORK PA 17401' with no commas: the
        # street ends at its first suffix after the number and name
        cut = next((i for i, w in enumerate(words) if i >= 2 and w in SUFFIXES), None)
        if cut is not None:
            words = words[:cut + 1]
    return " ".join(words)


SUFFIXES = {"ST", "RD", "AVE", "DR", "LN", "CT", "PL", "BLVD", "WAY", "TER", "CIR", "PIKE",
            "HWY", "PKWY", "ALY", "SQ", "TRL", "ROW", "XING", "RUN", "PATH", "LOOP"}


def _sql(s: str) -> str:
    return s.replace("'", "''")


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": "Jackson flip desk"})


def _q(client: httpx.Client, sql: str) -> list[dict]:
    r = client.get(CARTO, params={"q": sql}, timeout=15)
    r.raise_for_status()
    rows = r.json().get("rows")
    if not isinstance(rows, list):
        raise ValueError("unexpected answer")
    return rows


def philly_comps(address: str, sqft: float | None, client: httpx.Client | None = None,
                 today: datetime | None = None) -> dict:
    """Sold properties near the subject from OPA public records, each with its link."""
    own = client is None
    client = client or _client()
    out = {"source": "Philadelphia Office of Property Assessment (public records)",
           "subject": None, "comps": [], "note": ""}
    try:
        street = opa_street(address)
        subj = _q(client, "SELECT location, zip_code, total_livable_area, parcel_number "
                          "FROM opa_properties_public WHERE location = "
                          f"'{_sql(street)}' LIMIT 1")
        zip5 = None
        if subj:
            s = subj[0]
            zip5 = str(s.get("zip_code") or "")[:5] or None
            out["subject"] = {"address": s.get("location"), "zip": zip5,
                              "sqft": s.get("total_livable_area"),
                              "link": OPA_LINK.format(s.get("parcel_number"))}
            sqft = sqft or (float(s["total_livable_area"]) if s.get("total_livable_area")
                            else None)
        if not zip5:
            m = re.search(r"\b(191\d\d)\b", address)
            zip5 = m.group(1) if m else None
        if not zip5:
            out["note"] = "Couldn't find this address or its ZIP in OPA records."
            return out
        since = ((today or datetime.now(UTC)) - timedelta(days=MONTHS_BACK * 31)).date()
        band = (f" AND total_livable_area BETWEEN {int(sqft * 0.75)} AND {int(sqft * 1.25)}"
                if sqft else " AND total_livable_area > 0")
        rows = _q(client, "SELECT location, sale_price, sale_date, total_livable_area, "
                          "parcel_number FROM opa_properties_public WHERE zip_code LIKE "
                          f"'{zip5}%' AND sale_date >= '{since.isoformat()}' AND sale_price "
                          f">= {MIN_PRICE}{band} AND location <> '{_sql(street)}' "
                          f"ORDER BY sale_date DESC LIMIT {MAX_COMPS}")
        for r in rows:
            try:
                price, area = float(r["sale_price"]), float(r["total_livable_area"])
            except (KeyError, TypeError, ValueError):
                continue
            if price < MIN_PRICE or area <= 0:
                continue
            out["comps"].append({"address": r.get("location"), "sale_price": round(price),
                                 "sale_date": str(r.get("sale_date") or "")[:10],
                                 "sqft": round(area), "per_sqft": round(price / area),
                                 "link": OPA_LINK.format(r.get("parcel_number"))})
        out["sqft"] = sqft
        if not out["comps"]:
            out["note"] = (f"No sales of $20,000+ in ZIP {zip5} in the last {MONTHS_BACK} "
                           "months matched. Type the ARV from Akeem's comps.")
    except (httpx.HTTPError, ValueError, KeyError) as e:
        out["note"] = (f"The public-records lookup didn't answer ({type(e).__name__}). "
                       "Type the ARV from Akeem's comps.")
    finally:
        if own:
            client.close()
    return out


def _pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    if len(xs) == 1:
        return xs[0]
    k = (len(xs) - 1) * q
    lo = int(k)
    return xs[lo] + (xs[min(lo + 1, len(xs) - 1)] - xs[lo]) * (k - lo)


def arv_range(comps: list[dict], sqft: float | None) -> dict | None:
    """Low / base / high from the comps' $ per sqft (25th, 50th, 75th percentile) times
    the subject's living area. Needs at least 3 comps and the subject's sqft."""
    if len(comps) < 3 or not sqft:
        return None
    ppsf = [c["per_sqft"] for c in comps]
    return {"low": round(_pct(ppsf, .25) * sqft, -3), "base": round(statistics.median(ppsf)
            * sqft, -3), "high": round(_pct(ppsf, .75) * sqft, -3),
            "per_sqft": {"low": round(_pct(ppsf, .25)), "base": round(statistics.median(
                ppsf)), "high": round(_pct(ppsf, .75))}, "from": len(comps)}


def price_range(comps: list[dict]) -> dict | None:
    """ADR-225: low / base / high from the comps' sale prices (25th, 50th, 75th percentile)
    where the county records no living area. Not size-adjusted, and labelled so."""
    if len(comps) < 3:
        return None
    px = [c["sale_price"] for c in comps]
    return {"low": round(_pct(px, .25), -3), "base": round(statistics.median(px), -3),
            "high": round(_pct(px, .75), -3), "per_sqft": None, "from": len(comps),
            "basis": "sale prices, not adjusted for size"}


def rehab_range(scope: str, sqft: float | None, per_sqft: tuple | None = None) -> dict | None:
    s = SCOPES[scope]
    rates = per_sqft or s["per_sqft"]
    if not sqft:
        return None
    low, base, high = (round(r * sqft, -2) for r in rates)
    return {"scope": scope, "label": s["label"], "per_sqft": dict(zip(
        ("low", "base", "high"), rates, strict=True)), "low": low, "base": base, "high": high,
        "items": [{"item": name, "share": share, "base": round(base * share, -2)}
                  for name, share in s["items"]]}

# --- Pennsylvania defaults: editable assumptions, never data about the house ---

PA_COUNTIES = (
    "Adams", "Allegheny", "Armstrong", "Beaver", "Bedford", "Berks", "Blair", "Bradford",
    "Bucks", "Butler", "Cambria", "Cameron", "Carbon", "Centre", "Chester", "Clarion",
    "Clearfield", "Clinton", "Columbia", "Crawford", "Cumberland", "Dauphin", "Delaware",
    "Elk", "Erie", "Fayette", "Forest", "Franklin", "Fulton", "Greene", "Huntingdon",
    "Indiana", "Jefferson", "Juniata", "Lackawanna", "Lancaster", "Lawrence", "Lebanon",
    "Lehigh", "Luzerne", "Lycoming", "McKean", "Mercer", "Mifflin", "Monroe", "Montgomery",
    "Montour", "Northampton", "Northumberland", "Perry", "Philadelphia", "Pike", "Potter",
    "Schuylkill", "Snyder", "Somerset", "Sullivan", "Susquehanna", "Tioga", "Union",
    "Venango", "Warren", "Washington", "Wayne", "Westmoreland", "Wyoming", "York")
STATE_RTT = 1.0  # Pennsylvania realty transfer tax, % of price
PHILLY_LOCAL_RTT = 3.578  # City of Philadelphia since July 1, 2025 (state + city = 4.578%)
PITTSBURGH_LOCAL_RTT = 4.0  # City of Pittsburgh 3% + Pittsburgh School District 1%
TYPICAL_LOCAL_RTT = 1.0  # most PA municipalities + school districts; many differ
DEFAULTS = {  # Jackson's starting assumptions; every one is editable and labelled
    "title_settlement_pct": 1.0,   # title insurance, settlement and recording, buy side
    "agent_commission_pct": 5.0,   # selling side, total commission
    "seller_closing_pct": 1.0,     # seller's settlement costs other than transfer tax
    "insurance_monthly": 125,      # vacant / builder's risk policy
    "utilities_monthly": 150,      # electric, water, gas while vacant or in rehab
}


def _target_first() -> tuple:
    from .re_market import TARGET_COUNTIES

    return TARGET_COUNTIES + tuple(c for c in PA_COUNTIES if c not in TARGET_COUNTIES)


def place(address: str, client: httpx.Client | None = None) -> dict | None:
    """ADR-227: the full address, town, county and state for whatever Steady typed, from
    the Census Bureau's free geocoder. None when it can't be placed (or is unreachable);
    then the address stays as typed and nothing is guessed."""
    from . import county_comps

    own = client is None
    cl = client or _client()
    try:
        return county_comps.geocode(address, cl)
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    finally:
        if own:
            cl.close()


def county_for(address: str, picked: str | None) -> str | None:
    if picked:
        if picked not in PA_COUNTIES:
            raise ValueError("county")
        return picked
    if in_philadelphia(address):
        return "Philadelphia"
    from .re_market import county_from_address  # ADR-214: the six target counties by ZIP
    return county_from_address(address)


def pa_defaults(address: str, county: str | None, price: float | None,
                annual_tax: float | None, local_rtt: float | None) -> dict:
    """Closing, selling and holding defaults for a Pennsylvania flip, each with its why.
    The transfer tax is split half buyer, half seller here (the usual PA custom; the
    agreement decides)."""
    philly = county == "Philadelphia"
    local = local_rtt if local_rtt is not None else (
        PHILLY_LOCAL_RTT if philly else TYPICAL_LOCAL_RTT)
    rtt = STATE_RTT + local
    half = rtt / 2
    d = DEFAULTS
    buy_pct = half + d["title_settlement_pct"]
    sell_pct = d["agent_commission_pct"] + half + d["seller_closing_pct"]
    tax_m = annual_tax / 12 if annual_tax else 0
    hold = d["insurance_monthly"] + d["utilities_monthly"] + tax_m
    why = [
        f"Transfer tax {rtt:g}% ({STATE_RTT:g}% state + {local:g}% local"
        + (", City of Philadelphia" if philly and local_rtt is None else
           ", typical local rate: check your municipality with the county Recorder of Deeds"
           if local_rtt is None else ", your rate") + "), split half buyer, half seller.",
        f"Buying closing: your {half:g}% transfer-tax half + {d['title_settlement_pct']:g}% "
        "title and settlement.",
        f"Selling: {d['agent_commission_pct']:g}% commission + your {half:g}% transfer-tax half "
        f"+ {d['seller_closing_pct']:g}% seller closing.",
        f"Holding a month: insurance ${d['insurance_monthly']} + utilities "
        f"${d['utilities_monthly']}" + (f" + property tax ${round(tax_m):,} (${annual_tax:,.0f} "
                                       "a year, as you typed)" if tax_m else
                                       " + property tax: type the annual tax from the "
                                       "county assessment page"),
    ]
    from . import re_market  # ADR-214: what's known for the target counties

    hit = re_market.local_rtt(address, county) if local_rtt is None else None
    if hit:
        why.insert(1, f"Inside {hit['town']} city limits the local share is {hit['pct']:g}% "
                      f"({hit['words']}; {hit['source']}). Many {hit['town']} mailing "
                      "addresses are in a township: type your municipality's rate.")
    if local_rtt is None and county in re_market.COUNTY_RTT_NOTE:
        why.insert(1, re_market.COUNTY_RTT_NOTE[county])
    if not tax_m and re_market.tax_help(county):
        why[-1] = why[-1] + ". " + re_market.tax_help(county)
    if (local_rtt is None and not philly and county == "Allegheny"
            and "PITTSBURGH" in address.upper()):
        why.insert(1, f"Inside City of Pittsburgh limits the local rate is "
                      f"{PITTSBURGH_LOCAL_RTT:g}% (5% in all). Many Pittsburgh mailing "
                      "addresses are outside the city: type your municipality's rate.")
    return {"county": county, "transfer_tax_pct": round(rtt, 3), "local_pct": local,
            "closing_buy_pct": round(buy_pct, 3),
            "closing_buy": round(price * buy_pct / 100) if price else None,
            "selling_pct": round(sell_pct, 2), "holding_monthly": round(hold),
            "property_tax_typed": bool(tax_m), "why": why,
            "label": "Jackson's defaults, not data about this house. Change any of them."}


def free_comps(address: str, sqft: float | None, county: str | None,
               client: httpx.Client | None = None, paid=None) -> dict:
    """Sold comps from a free public source, or a note saying why there are none.
    Philadelphia: OPA open data. York and Adams (ADR-225): the counties' own parcel records,
    placed by the Census Bureau's geocoder, which also names the county when the ZIP table
    can't. Every other county: none, and the note says so. The answer carries "county"."""
    from . import county_comps

    if in_philadelphia(address):
        return {**philly_comps(address, sqft, client), "county": "Philadelphia"}
    where = None
    if county is None or county in county_comps.SOURCES:
        own = client is None
        cl = client or _client()
        try:
            where = county_comps.geocode(address, cl)
        except (httpx.HTTPError, ValueError, KeyError):
            where = None
        finally:
            if own:
                cl.close()
        if county is None and where and where.get("county") in PA_COUNTIES:
            county = where["county"]
    none = {"source": None, "subject": None, "comps": [], "county": county}
    if county in county_comps.SOURCES and where:
        return {**county_comps.comps(county, address, sqft, client, where=where),
                "county": county}
    if county not in county_comps.SOURCES and paid is not None:
        # ADR-227: RentCast needs the town and state; give it the Bureau's full address
        full = (where or {}).get("matched") or (
            address if county_comps._has_state(address) else f"{address}, PA")
        got = _paid_comps(full, sqft, client, paid)  # ADR-226: RentCast, if connected
        if got is not None:
            return {**got, "county": county or (got.get("subject") or {}).get("county")}
    if county in county_comps.SOURCES:
        return {**none, "source": county_comps.SOURCES[county]["name"],
                "note": "The Census Bureau's geocoder couldn't place this address, so there "
                        "are no comps. Check the spelling, or type the ARV."}
    if county:
        return {**none, "note": county_comps.NO_FREE_SOURCE.format(county=county)}
    return {**none, "note": "Couldn't tell which county this is, so there are no free comps. "
                            "Add the ZIP, or type the ARV from Akeem's MLS comps."}


def _paid_comps(address: str, sqft: float | None, client: httpx.Client | None,
                paid) -> dict | None:
    """RentCast comps when its key and monthly limit are set and paid() counts the call.
    None when RentCast is off, so the free-source note stands."""
    from . import rentcast_comps

    if rentcast_comps.status()["mode"] != "ready":
        return None
    if not paid():
        return {"source": rentcast_comps.SOURCE, "subject": None, "comps": [],
                "note": "This month's RentCast lookups are used up (RENTCAST_MONTHLY_CALLS). "
                        "Type the ARV from Akeem's comps, or raise the limit."}
    own = client is None
    cl = client or _client()
    try:
        return rentcast_comps.comps(address, sqft, cl)
    finally:
        if own:
            cl.close()


def comps_range(c: dict, sqft: float | None) -> dict | None:
    """The ARV range for a free_comps answer: by $ per sqft, or by sale price where the
    county records no living area."""
    if c.get("basis") == "sale_price":
        return price_range(c["comps"])
    return arv_range(c["comps"], sqft)


def research(raw: dict, client: httpx.Client | None = None, paid=None) -> dict:
    """Proposals for the analyzer form, all labelled ESTIMATE; none is saved."""
    from .flip import Refused, _num, analyze, clean

    address = " ".join(str(raw.get("address") or "").split())[:200]
    if len(address) < 5:
        raise Refused("address: the property's street address")
    scope = raw.get("scope") or "mid"
    if scope not in SCOPES:
        raise Refused("scope: cosmetic, mid or heavy")
    sqft = _num(raw.get("sqft"), "sqft", 0, 20_000)
    rates = None
    if raw.get("per_sqft"):
        rates = tuple(_num(raw["per_sqft"].get(k), f"per_sqft {k}", 0, 1000) or 0
                      for k in ("low", "base", "high"))
    try:
        county = county_for(address, raw.get("county") or None)
    except ValueError:
        raise Refused("county: a Pennsylvania county") from None
    asking = _num(raw.get("offer_price") or raw.get("asking_price"), "asking_price")
    annual_tax = _num(raw.get("annual_tax"), "annual_tax", 0, 1_000_000)
    local_rtt = _num(raw.get("local_transfer_tax_pct"), "local_transfer_tax_pct", 0, 10)
    out = {"address": address, "label": LABEL, "scope": scope,
           "scopes": {k: v["label"] for k, v in SCOPES.items()},
           "pa": pa_defaults(address, county, asking, annual_tax, local_rtt),
           "counties": _target_first()}
    c = free_comps(address, sqft, county, client, paid)
    sqft = sqft or c.get("sqft")
    if county is None and c.get("county") in PA_COUNTIES:
        county = c["county"]
        out["pa"] = pa_defaults(address, county, asking, annual_tax, local_rtt)
    out["comps"] = c
    out["sqft"] = sqft
    arv = comps_range(c, sqft)
    if arv is None and c["comps"] and not sqft and c.get("basis") != "sale_price":
        c["note"] = (c["note"] + " " if c["note"] else "") + ("Type the living area (sqft) "
                                                              "to turn comps into an ARV.")
    elif arv is None and 0 < len(c["comps"]) < 3:
        c["note"] = (c["note"] + " " if c["note"] else "") + "Fewer than 3 comps: too few " \
            "for an ARV range. Type it from Akeem's comps."
    out["arv"] = arv
    out["rehab"] = rehab_range(scope, sqft, rates)
    if out["rehab"] is None:
        out["rehab_note"] = "Type the living area (sqft) to size the rehab, or type a rehab number."
    out["months"] = dict(zip(("low", "base", "high"), SCOPES[scope]["months"], strict=True))
    # proposals for the form: base case; whatever Steady typed wins
    pa = out["pa"]
    prefill = {"arv": arv["base"] if arv else None,
               "rehab": out["rehab"]["base"] if out["rehab"] else None,
               "months": out["months"]["base"], "selling_pct": pa["selling_pct"],
               "holding_monthly": pa["holding_monthly"], "closing_buy": pa["closing_buy"]}
    out["prefill"] = prefill
    # low / base / high cases need an asking price; ARV and rehab from typed or proposed
    form = {k: v for k, v in raw.items() if k not in (
        "scope", "sqft", "per_sqft", "county", "annual_tax", "local_transfer_tax_pct")}
    for k in ("selling_pct", "holding_monthly", "closing_buy"):  # PA defaults fill blanks
        if form.get(k) in (None, "") and prefill[k] is not None:
            form[k] = prefill[k]
    cases = {}
    if form.get("asking_price") not in (None, ""):
        for case, a_k, r_k, m_k in (("low", "low", "high", "high"), ("base", "base", "base",
                                    "base"), ("high", "high", "low", "low")):
            f = dict(form)
            if f.get("arv") in (None, "") and arv:
                f["arv"] = arv[a_k]
            if f.get("rehab") in (None, "") and out["rehab"]:
                f["rehab"] = out["rehab"][r_k]
            if f.get("months") in (None, ""):
                f["months"] = out["months"][m_k]
            try:
                cases[case] = analyze(clean(f))
            except Refused as e:
                cases[case] = {"error": str(e)}
    out["cases"] = cases
    # max offer by the 70% rule needs only ARV and rehab, so it shows before a price is typed
    maos = {}
    for case, a_k, r_k in (("low", "low", "high"), ("base", "base", "base"),
                           ("high", "high", "low")):
        a_v = _num(form.get("arv"), "arv") if form.get("arv") not in (None, "") else (
            arv[a_k] if arv else None)
        r_v = _num(form.get("rehab"), "rehab") if form.get("rehab") not in (None, "") else (
            out["rehab"][r_k] if out["rehab"] else None)
        if a_v and r_v is not None:
            maos[case] = {"arv": round(a_v), "rehab": round(r_v),
                          "mao_70": round(0.7 * a_v - r_v)}
    out["mao_70"] = maos
    out["cases_note"] = ("Low = lower ARV, higher rehab, longer hold; high = the reverse. "
                         "Numbers you typed are used as-is in every case; blank closing, "
                         "selling and holding use the Pennsylvania defaults above.")
    return out

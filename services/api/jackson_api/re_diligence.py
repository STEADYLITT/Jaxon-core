"""ADR-236: the research report on one deal, the homework an agent does before an offer.

Every line carries where the number came from and how much to trust it:
- confidence high: an official record or an agent's MLS export with enough sales
- medium: a good estimate (nearby sales, size-adjusted)
- low: a rough estimate or a rule of thumb
- none: Jackson doesn't have it yet, and "fill" says how to get it

Sources Jackson may use: the lead's own data, the free public records it already reads, an
MLS export an agent hands Steady (a CSV he imports here), the FEMA flood map, and, once the
broker has a Bright MLS data license, the licensed RESO feed (mls_feed.py). Jackson never
signs in to the MLS with someone's login and never scrapes it: sharing a login breaks MLS
rules and puts the agent's license at risk.
"""

from __future__ import annotations

import csv
import io
import json
import re
import statistics
from datetime import date, datetime, timedelta

import httpx

from .re_guard import _put, _row

COMPS_KEY = "re:comps:"
FLOOD_KEY = "re:flood:"
MAX_ROWS = 200
COLUMNS = ("address", "status", "price", "date", "sqft", "beds", "baths", "dom")
ALIASES = {
    "address": ("address", "full address", "street address", "property address"),
    "status": ("status", "standard status", "mls status", "listing status"),
    "price": ("price", "close price", "sold price", "sale price", "list price",
              "current price"),
    "date": ("date", "close date", "sold date", "sale date", "list date", "listing date"),
    "sqft": ("sqft", "sq ft", "living area", "above grade finished area", "square feet",
             "total finished sqft", "gla"),
    "beds": ("beds", "bedrooms", "bedrooms total", "br"),
    "baths": ("baths", "bathrooms", "bathrooms total", "bathrooms total integer", "ba"),
    "dom": ("dom", "days on market", "cdom", "cumulative days on market"),
}
SOLD = ("sold", "closed")
ACTIVE = ("active", "coming soon")
PENDING = ("pending", "under contract", "active under contract", "contingent")
FEMA_URL = ("https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query")
HIGH_RISK = ("A", "AE", "AH", "AO", "AR", "A99", "V", "VE")
CONDITION_WORDS = {
    "roof": "roof", "foundation": "foundation", "fire": "fire damage",
    "water damage": "water damage", "mold": "mold", "basement": "basement",
    "as is": "sold as-is", "as-is": "sold as-is", "vacant": "vacant",
    "condemned": "condemned", "boarded": "boarded up", "hvac": "heating/cooling",
    "electric": "electrical", "plumbing": "plumbing", "septic": "septic",
    "oil tank": "oil tank", "knob": "knob-and-tube wiring",
}
REHAB_SPLIT = (  # Jackson's split of a rehab total, for planning only; not a bid
    ("Kitchen", 0.20), ("Bathrooms", 0.14), ("Flooring", 0.10),
    ("Paint, inside and out", 0.08), ("Roof, gutters, exterior", 0.12),
    ("Mechanicals (HVAC, plumbing, electrical)", 0.16), ("Windows and doors", 0.07),
    ("Permits, dumpsters, cleanup", 0.05), ("Landscaping, curb appeal", 0.03),
    ("Everything else", 0.05),
)


def _it(label: str, value, source: str | None, confidence: str, fill: str | None = None,
        **extra) -> dict:
    return {"label": label, "value": value, "source": source, "confidence": confidence,
            "fill": fill if confidence == "none" else None, **extra}


def _num(v) -> float | None:
    if v is None:
        return None
    s = re.sub(r"[^0-9.\-]", "", str(v))
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def _day(v) -> str | None:
    v = str(v or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%m-%d-%Y"):
        try:
            return datetime.strptime(v[:10] if fmt == "%Y-%m-%d" else v.split(" ")[0],
                                     fmt).date().isoformat()
        except ValueError:
            continue
    return None


# --- the agent's MLS export ---

def parse_comps(text: str) -> dict:
    """Rows from an MLS export CSV. Column names vary by MLS, so common names are matched.
    Refuses a file with no address or price column; drops rows it can't read and says how
    many."""
    from .flip import Refused

    text = (text or "").lstrip("﻿")
    if not text.strip():
        raise Refused("csv: paste or upload the MLS export")
    reader = csv.DictReader(io.StringIO(text))
    heads = {h: (h or "").strip().lower() for h in reader.fieldnames or []}
    cols = {}
    for k, names in ALIASES.items():
        for h, low in heads.items():
            if low in names and k not in cols:
                cols[k] = h
    # a sold row has a close price and a listing only a list price: take the first one set
    prices = [h for name in ALIASES["price"] for h, low in heads.items() if low == name]
    if "address" not in cols or not prices:
        raise Refused("csv: it needs an address column and a price column (a close or "
                      "list price)")
    rows, dropped = [], 0
    for raw in reader:
        if len(rows) >= MAX_ROWS:
            dropped += 1
            continue
        addr = str(raw.get(cols["address"]) or "").strip()
        price = next((p for p in (_num(raw.get(h)) for h in prices) if p), None)
        if not addr or not price or price < 1000:
            dropped += 1
            continue
        status = str(raw.get(cols.get("status"), "") or "").strip().lower() or "sold"
        sqft = _num(raw.get(cols["sqft"])) if "sqft" in cols else None
        rows.append({"address": addr, "status": status, "price": round(price),
                     "date": _day(raw.get(cols["date"])) if "date" in cols else None,
                     "sqft": round(sqft) if sqft else None,
                     "beds": _num(raw.get(cols["beds"])) if "beds" in cols else None,
                     "baths": _num(raw.get(cols["baths"])) if "baths" in cols else None,
                     "dom": _num(raw.get(cols["dom"])) if "dom" in cols else None})
    if not rows:
        raise Refused("csv: no row had both an address and a price")
    return {"rows": rows, "dropped": dropped,
            "columns": {k: cols[k] for k in COLUMNS if k in cols}}


def import_comps(db, tenant_id, user_id, lead_id: str, text: str) -> dict:
    p = parse_comps(text)
    value = {**p, "imported": date.today().isoformat()}
    _put(db, tenant_id, user_id, COMPS_KEY + lead_id, value)
    return summary(value)


def agent_comps(db, tenant_id, lead_id: str) -> dict | None:
    r = _row(db, tenant_id, COMPS_KEY + lead_id)
    return json.loads(r.content) if r is not None else None


def _kind(status: str) -> str:
    s = status.lower()
    if any(w in s for w in PENDING):
        return "pending"
    if any(w == s or s.startswith(w) for w in ACTIVE):
        return "active"
    if any(w in s for w in SOLD):
        return "sold"
    return "other"


def summary(value: dict) -> dict:
    rows = value["rows"]
    n = {k: sum(1 for r in rows if _kind(r["status"]) == k)
         for k in ("sold", "active", "pending", "other")}
    return {"imported": value.get("imported"), "rows": len(rows),
            "dropped": value.get("dropped", 0), "counts": n,
            "columns": value.get("columns")}


def _adjusted(sold: list[dict], sqft: float | None) -> list[dict]:
    """Each sale's price adjusted to the subject's size by its own $ per sqft (the simplest
    adjustment an agent makes; beds, baths, condition and lot are not adjusted)."""
    out = []
    for r in sold:
        adj = None
        if sqft and r.get("sqft"):
            adj = round(r["price"] / r["sqft"] * sqft)
        out.append({**r, "per_sqft": round(r["price"] / r["sqft"]) if r.get("sqft") else None,
                    "adjusted": adj})
    return out


def agent_arv(db, tenant_id, lead_id: str, sqft: float | None,
              today: date | None = None) -> dict | None:
    """The ARV from the agent's sold comps, when there are at least 3 sold in the last 12
    months: the median size-adjusted price (or median price with no sizes)."""
    v = agent_comps(db, tenant_id, lead_id)
    if not v:
        return None
    today = today or date.today()
    cut = (today - timedelta(days=366)).isoformat()
    sold = [r for r in v["rows"] if _kind(r["status"]) == "sold"
            and (not r.get("date") or r["date"] >= cut)]
    if len(sold) < 3:
        return None
    adj = [r["adjusted"] for r in _adjusted(sold, sqft) if r.get("adjusted")]
    if sqft and len(adj) >= 3:
        return {"value": round(statistics.median(adj)), "n": len(adj),
                "confidence": "high",
                "source": f"the agent's MLS export: median of {len(adj)} sold comps, "
                          f"adjusted to {round(sqft):,} sqft"}
    return {"value": round(statistics.median(r["price"] for r in sold)), "n": len(sold),
            "confidence": "medium",
            "source": f"the agent's MLS export: median of {len(sold)} sold prices, not "
                      "adjusted for size"}


# --- flood zone (FEMA's National Flood Hazard Layer, free and public) ---

def flood_lookup(lat: float, lon: float, client: httpx.Client) -> dict:
    r = client.get(FEMA_URL, params={
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects", "outFields": "FLD_ZONE,ZONE_SUBTY,SFHA_TF",
        "returnGeometry": "false", "f": "json"}, timeout=20)
    r.raise_for_status()
    feats = (r.json() or {}).get("features") or []
    if not feats:
        return {"zone": None, "high_risk": None,
                "line": "FEMA's map has no flood zone at this point (often unmapped)."}
    a = feats[0].get("attributes") or {}
    zone = str(a.get("FLD_ZONE") or "").strip() or None
    high = zone in HIGH_RISK or str(a.get("SFHA_TF") or "") == "T"
    return {"zone": zone, "subtype": a.get("ZONE_SUBTY"), "high_risk": high,
            "line": (f"Zone {zone}: high-risk flood area. A lender will require flood "
                     "insurance, which raises holding costs and scares off some buyers."
                     if high else f"Zone {zone}: not FEMA's high-risk area.")}


def look_flood(db, tenant_id, user_id, lead_id: str, address: str,
               client: httpx.Client | None = None) -> dict:
    from . import county_comps

    own = client is None
    client = client or httpx.Client(follow_redirects=True)
    try:
        g = county_comps.geocode(address, client)
        if not g:
            out = {"zone": None, "high_risk": None,
                   "line": "The Census geocoder couldn't place this address, so no flood "
                           "check."}
        else:
            try:
                out = flood_lookup(g["lat"], g["lon"], client)
            except (httpx.HTTPError, ValueError) as e:
                return {"zone": None, "high_risk": None, "saved": False,
                        "line": f"FEMA's flood map didn't answer ({type(e).__name__}); try "
                                "again later or look it up at msc.fema.gov."}
    finally:
        if own:
            client.close()
    out["checked"] = date.today().isoformat()
    _put(db, tenant_id, user_id, FLOOD_KEY + lead_id, out)
    return out


# --- the report ---

def _guide(county: str | None) -> dict:
    from . import re_guides

    return next((g for g in re_guides.GUIDES if g.get("county") == county), {})


def _comps_section(ld: dict, agent: dict | None, today: date) -> dict:
    sqft = ld.get("sqft")
    if agent:
        sold = [r for r in agent["rows"] if _kind(r["status"]) == "sold"]
        rows = _adjusted(sorted(sold, key=lambda r: r.get("date") or "", reverse=True), sqft)
        arv = None
        adj = [r["adjusted"] for r in rows if r.get("adjusted")]
        if adj:
            arv = round(statistics.median(adj))
        conf = "high" if len(adj) >= 3 else ("medium" if rows else "none")
        return {"title": "Sold comps", "source": "the agent's MLS export",
                "rows": rows[:12],
                "items": [_it("Sold comps in the export", len(rows), "the agent's MLS export",
                              "high" if rows else "none",
                              "Ask the agent to include sold homes nearby from the last 6 "
                              "to 12 months."),
                          _it("ARV from size-adjusted comps", arv,
                              "median $ per sqft of the sold comps x this house's size",
                              conf, "Needs the house's sqft and comps with sqft.")],
                "note": "Adjusted for size only. An agent also adjusts for beds, baths, "
                        "condition, lot and garage; ask them to check this number."}
    comps = ld.get("comps") or []
    src = ld.get("comps_source") or (comps[0].get("source") if comps else None)
    rows = [{"address": c.get("address"), "status": "sold", "price": c.get("sale_price"),
             "date": c.get("sale_date"), "sqft": c.get("sqft"),
             "per_sqft": c.get("per_sqft"),
             "adjusted": round(c["per_sqft"] * sqft) if sqft and c.get("per_sqft") else None}
            for c in comps]
    paid = "RentCast" in str(src or "")
    conf = "none" if not rows else ("low" if paid or len(rows) < 3 else "medium")
    return {"title": "Sold comps", "source": src, "rows": rows,
            "items": [_it("Comps found", len(rows) or None, src, conf,
                          "Import an MLS export from an agent on this page, or wait for the "
                          "daily run where the county publishes sales."),
                      _it("ARV", ld.get("arv"), ld.get("arv_is") or src,
                          "none" if not ld.get("arv") else conf,
                          "Import an agent's sold comps.")],
            "note": ("RentCast's comps are nearby listings, not confirmed sales." if paid
                     else "Public deed sales: real prices, but they include family and "
                          "distressed sales.") if rows else None}


def _market_section(agent: dict | None, today: date) -> dict:
    fill = ("Ask the agent to include active and pending listings in the export, or connect "
            "the Bright MLS feed once the broker is licensed.")
    if not agent:
        return {"title": "Competition and market", "source": None, "items": [
            _it("Homes for sale nearby", None, None, "none", fill),
            _it("Homes under contract nearby", None, None, "none", fill),
            _it("Days on market", None, None, "none", fill),
            _it("Price trend", None, None, "none",
                "Needs at least a year of sold comps from the agent.")]}
    rows = agent["rows"]
    act = [r for r in rows if _kind(r["status"]) == "active"]
    pend = [r for r in rows if _kind(r["status"]) == "pending"]
    sold = [r for r in rows if _kind(r["status"]) == "sold"]
    doms = [r["dom"] for r in sold if r.get("dom") is not None]
    src = "the agent's MLS export"
    items = [
        _it("Homes for sale nearby", len(act), src, "high",
            median_price=round(statistics.median(r["price"] for r in act)) if act else None),
        _it("Homes under contract nearby", len(pend), src, "high"),
        _it("Median days on market (sold)", round(statistics.median(doms)) if doms else None,
            src, "high" if doms else "none", "Ask for the days-on-market column."),
    ]
    recent = (today - timedelta(days=183)).isoformat()
    year = (today - timedelta(days=366)).isoformat()

    def _ppsf(rs):
        v = [r["price"] / r["sqft"] for r in rs if r.get("sqft")]
        return statistics.median(v) if v else None

    new = _ppsf([r for r in sold if (r.get("date") or "") >= recent])
    old = _ppsf([r for r in sold if year <= (r.get("date") or "") < recent])
    if new and old:
        ch = (new - old) / old * 100
        items.append(_it("Price trend (last 6 months vs the 6 before)", f"{ch:+.1f}%",
                         src + ", median $ per sqft", "low",
                         note="Few sales can swing this; treat it as a hint."))
    else:
        items.append(_it("Price trend", None, None, "none",
                         "Needs sold comps with dates and sqft across the last year."))
    if act and len(pend) == 0:
        items.append(_it("Warning", "Homes are listed but none are under contract nearby: "
                         "buyers may be slow.", src, "medium"))
    return {"title": "Competition and market", "source": src, "items": items}


def report(db, tenant_id, lead_id: str, today: date | None = None) -> dict:
    """The full report for one lead. Reads only what's stored: no web calls here (the flood
    check is its own button)."""
    from . import re_guard, re_hub, re_verdict

    today = today or date.today()
    ld = next((x for x in re_hub.hub(db, tenant_id, today)["leads"] if x["id"] == lead_id),
              None)
    if ld is None:
        raise KeyError(lead_id)
    v = re_verdict.for_lead(ld, today)
    agent = agent_comps(db, tenant_id, lead_id)
    g = _guide(ld.get("county"))
    sheriff = any("sheriff" in str(x).lower() for x in ld.get("sources") or [])
    s = re_guard.settings(db, tenant_id)
    gd = re_guard.guard(re_guard.inputs_for_lead(db, tenant_id, ld, v), s,
                        re_guard.capital(db, tenant_id, s))
    county = ld.get("county")
    cname = f"{county} County" if county else "the county"

    mv = ld.get("market_value")
    mv = mv if isinstance(mv, dict) else {"value": mv}
    records = [
        _it("Judgment or debt owed", ld.get("judgment"), "the sheriff sale listing" if
            ld.get("judgment") else None, "high" if ld.get("judgment") else "none",
            f"Read the case on {cname}'s court dockets."),
        _it("County's market value", mv.get("value"), mv.get("source") or f"{cname} records",
            "high" if mv.get("value") else "none",
            f"Look it up on {cname}'s assessment site.", link=g.get("assessment")),
        _it("Property taxes", ld.get("annual_tax"), f"{cname} tax records",
            "high" if ld.get("annual_tax") else "none",
            "Look up the yearly tax and any unpaid taxes (the tax claim bureau).",
            link=g.get("tax")),
        _it("Other liens and mortgages", None, None, "none",
            "A title search by a title company finds every lien. Do this before you bid; "
            "Jackson can't see liens.", link=g.get("recorder")),
    ]
    sections = [
        _comps_section(ld, agent, today),
        _market_section(agent, today),
        {"title": "Rent (if you keep it)", "source": None, "items": [
            _it("Market rent", ld.get("rent"), ld.get("rent_is"),
                "medium" if ld.get("rent") else "none",
                "Ask the agent for rented comps in the export, or check RentCast's rent "
                "estimate once it's connected.")]},
        {"title": "Public records", "source": cname, "items": records},
    ]
    if sheriff:
        sh = g.get("sheriff") or {}
        sections.append({"title": "Sheriff sale terms", "source": sh.get("url"), "items": [
            _it("Sale date", ld.get("sale_date"), "the sheriff sale listing",
                "high" if ld.get("sale_date") else "none", "Check the sheriff's list."),
            _it("How it's sold", sh.get("format"), "the county's sheriff page",
                "medium" if sh.get("format") else "none", "Read the sheriff's page."),
            _it("Deposit on the day", sh.get("deposit"), "the county's sheriff page",
                "medium" if sh.get("deposit") else "none",
                "Read the sheriff's conditions of sale: most PA counties want a deposit "
                "the day of the sale and the rest within weeks."),
            _it("What can survive the sale", "In PA, a sheriff sale usually clears junior "
                "liens, but some debts, like certain municipal liens and senior mortgages, "
                "can survive. Only a title search tells you for this house.",
                "general PA rule", "low"),
            _it("Can you see inside?", "Usually no: you buy as-is without an inspection.",
                "general PA rule", "medium")]})
    fl = _row(db, tenant_id, FLOOD_KEY + lead_id)
    fl = json.loads(fl.content) if fl is not None else None
    sections.append({"title": "Flood, permits and code", "source": None, "items": [
        _it("Flood zone", (fl or {}).get("line"), "FEMA's flood map" + (
            f", checked {fl['checked']}" if fl and fl.get("checked") else ""),
            "high" if fl and fl.get("zone") else ("low" if fl else "none"),
            "Press 'Check flood zone' on this page."),
        _it("Open permits and code violations", None, None, "none",
            "Call or email the borough or township code office for this address; ask for "
            "open permits and violations.", link=g.get("code")),
    ]})
    notes = str(ld.get("notes") or ld.get("description") or "").lower()
    clues = sorted({w for k, w in CONDITION_WORDS.items() if k in notes})
    rehab = gd.get("costs") and next((c["amount"] for c in gd["costs"]
                                      if c["key"] == "rehab"), None)
    lines = [{"item": k, "amount": int(round(rehab * p, -2))} for k, p in REHAB_SPLIT
             ] if rehab else []
    sections.append({"title": "Condition and rehab", "source": ld.get("rehab_is"), "items": [
        _it("Condition clues in the listing", ", ".join(clues) if clues else None,
            "the listing's own words", "low" if clues else "none",
            "Drive by, look at listing photos, and get inside before you buy if you can."),
        _it("Rehab estimate", rehab, ld.get("rehab_is") or "Jackson's estimate",
            "low" if rehab else "none",
            "Get a contractor's walk-through bid; it replaces this estimate.")],
        "lines": lines,
        "lines_note": "Jackson's split of the estimate by usual share of a flip rehab, to "
                      "plan with. It is not a bid."})
    gaps = [i["label"] for sec in sections for i in sec["items"] if i["confidence"] == "none"]
    return {"lead": {k: ld.get(k) for k in ("id", "address", "county", "price", "sale_date",
                                            "sqft", "beds", "baths", "status")},
            "guard": gd, "verdict": {k: v.get(k) for k in ("call", "line", "grade",
                                                           "deal_score", "confidence")},
            "sections": sections, "gaps": gaps,
            "agent_comps": summary(agent) if agent else None,
            "confidence_words": {
                "high": "an official record, or an agent's MLS export",
                "medium": "a good estimate", "low": "a rough estimate or rule of thumb",
                "none": "missing: see how to get it"},
            "mls_line": ("Comps come from what an agent exports to you or, once licensed, "
                         "the Bright MLS feed. Jackson never signs in to the MLS with "
                         "someone's login.")}

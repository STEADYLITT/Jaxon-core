"""ADR-206: address + upload intake, the property record, and manual deal entry.

Plug in one address (or a list) and Jackson builds a property record:
- public facts where a free official source exists (Philadelphia OPA today) and the
  county's official assessment page for every other county we have a guide for;
- comps: live public records where wired, plus comps Steady pastes (CSV or one per line),
  each with its source and sale date. Nothing else. No comp is ever invented: with no live
  source the record says "MOCK: comps are manual" and waits for pasted ones;
- an ARV range with a confidence level, a rehab range, a timeline, the 70% rule max
  offer, an inspector/contractor checklist and a "what we still need" list.

Steady uploads photos, PDFs and notes per property. The worker sends the photos (and up to
two PDFs) to Claude, which drafts a room-by-room rehab scope with cost ranges labelled
ESTIMATE FROM PHOTOS ONLY and the items an inspector must verify. With no model connected
the scope is MOCK and has no numbers at all.

Several properties can sit under one seller (a contact with 2+ deals). Each property has a
pipeline stage (the wholesaler stages Steady set) and can be sent to the Flip Deal Desk.
A deal Steady found himself goes in through manual entry (source "manual") and runs the same
analysis as any Jackson deal.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import statistics
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select

from . import flip, flip_research, re_guides, re_hub, waterfall
from .models import MemoryRecord, PropertyFile

PROP_KEY = "re:prop:"
SELLER_KEY = "re:seller:"
SCOPE_KEY = "re:photoscope:"
STAGES = [  # Steady's wholesaler pipeline
    ("lead", "Lead"), ("analyzed", "Analyzed"), ("skip_traced", "Skip traced"),
    ("contacted", "Contacted"), ("conversation", "Seller conversation"), ("offer", "Offer"),
    ("under_contract", "Under contract (right to assign)"),
    ("assigned", "Assigned / closed to a buyer"), ("rehab", "Rehab"), ("sold", "Sold"),
    ("dead", "Dead"),
]
STAGE_KEYS = [k for k, _ in STAGES]
SOURCES = {"jackson": "Found by Jackson", "manual": "Entered by hand (found without Jackson)",
           "lead_hub": "From a Lead Hub list", "akeem": "Brought by Akeem",
           "other": "Other source"}
# ADR-213: the deal's source field; every source gets the same fee, run and portal push
DEAL_SOURCE = {"jackson": "jackson", "lead_hub": "jackson", "manual": "manual",
               "akeem": "akeem", "other": "other"}
FACTS = {  # key: (label, low, high)
    "sqft": ("Living area (sqft)", 100, 20_000), "beds": ("Bedrooms", 0, 20),
    "baths": ("Bathrooms", 0, 20), "year_built": ("Year built", 1700, 2030),
    "lot_sqft": ("Lot (sqft)", 0, 5_000_000), "annual_tax": ("Annual property tax ($)", 0,
                                                             1_000_000),
    "assessed": ("Assessed value ($)", 0, 100_000_000),
    "asking_price": ("Asking / likely contract price ($)", 0, 100_000_000),
    "rehab": ("Your rehab number ($), overrides the ranges", 0, 10_000_000),
    "arv": ("Your ARV ($), overrides the comps range", 0, 100_000_000),
}
TEXT_FACTS = {"type": "Property type", "occupancy": "Occupancy (vacant, owner, tenant)",
              "condition": "Condition in your words"}
PHOTO_TYPES = {"image/jpeg": b"\xff\xd8", "image/png": b"\x89PNG", "image/webp": b"RIFF",
               "image/gif": b"GIF8"}
OTHER_TYPES = ("text/plain", "text/csv")
MAX_FILE = 10 * 1024 * 1024
MAX_FILES = 40
MAX_BATCH = 25  # addresses in one paste
SCOPE_LABEL = "ESTIMATE FROM PHOTOS ONLY: an inspector and a contractor's bid must verify"
NO_COMPS = ("MOCK: no live comp source for this county, so comps are manual. Paste Akeem's "
            "MLS comps (address, sale price, sale date, sqft, source). Jackson never makes "
            "one up.")
INSPECT = [
    "Roof: age, leaks, flashing, gutters",
    "Foundation and structure: cracks, settling, water in the basement",
    "Electrical: panel size and brand, knob-and-tube or aluminum wiring",
    "Plumbing: supply and drain material, water heater age, sewer line (camera)",
    "HVAC: furnace / boiler and AC age and condition",
    "Windows and doors",
    "Moisture, mold and termites",
    "Lead paint (pre-1978) and asbestos (older homes): testing if disturbed",
    "Permits and open code violations with the municipality",
    "Title: liens, judgments, back taxes, municipal claims",
]


def _now() -> datetime:
    return datetime.now(UTC)


def _clean_text(v, n=200) -> str:
    return " ".join(str(v or "").split())[:n]


# --- records ---

def _rows(db, tenant_id, prefix: str):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{prefix}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _put(db, tenant_id, user_id, key, body, old=None):
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact", key=key,
                        impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body), supersedes_id=old.id if old else None))
    db.flush()


def _find(db, tenant_id, prop_id: str):
    r = next((x for x in _rows(db, tenant_id, PROP_KEY) if x.key == f"{PROP_KEY}{prop_id}"),
             None)
    if r is None:
        raise KeyError(prop_id)
    return r, json.loads(r.content)


def properties(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in _rows(db, tenant_id, PROP_KEY)]


def sellers(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in _rows(db, tenant_id, SELLER_KEY)]


def _seller(db, tenant_id, seller_id: str):
    r = next((x for x in _rows(db, tenant_id, SELLER_KEY)
              if x.key == f"{SELLER_KEY}{seller_id}"), None)
    if r is None:
        raise KeyError(seller_id)
    return r, json.loads(r.content)


def save_seller(db, tenant_id, user_id, raw: dict, seller_id: str | None = None) -> dict:
    name = _clean_text(raw.get("name"), 120)
    if len(name) < 2:
        raise flip.Refused("seller: a name")
    s = {"id": seller_id or uuid.uuid4().hex[:12], "name": name,
         "phone": _clean_text(raw.get("phone"), 40), "email": _clean_text(raw.get("email"), 200),
         "mail": _clean_text(raw.get("mail"), 200), "notes": _clean_text(raw.get("notes"), 500)}
    old = _seller(db, tenant_id, seller_id)[0] if seller_id else None
    _put(db, tenant_id, user_id, f"{SELLER_KEY}{s['id']}", s, old)
    return s


# --- facts and comps ---

def _facts(raw: dict, cur: dict | None = None) -> tuple[dict, dict]:
    facts, src = dict((cur or {}).get("facts") or {}), dict((cur or {}).get("facts_src") or {})
    for k, (label, lo, hi) in FACTS.items():
        if k in raw:
            v = flip._num(raw.get(k), label, lo, hi)
            if v is None:
                facts.pop(k, None)
                src.pop(k, None)
            else:
                facts[k], src[k] = v, "typed by you"
    for k in TEXT_FACTS:
        if k in raw:
            v = _clean_text(raw.get(k), 200)
            if v:
                facts[k], src[k] = v, "typed by you"
            else:
                facts.pop(k, None)
                src.pop(k, None)
    return facts, src


def parse_comps(text: str, today: date | None = None) -> tuple[list[dict], list[str]]:
    """Pasted or CSV comps: address, sale price, sale date, [sqft], source or link.
    A comp without a price, a real past date and a source is refused with the reason."""
    today = today or _now().date()
    comps, bad = [], []
    rows = list(csv.reader(io.StringIO(text.replace("\t", ","))))
    for i, row in enumerate(rows, 1):
        cells = [c.strip() for c in row if c.strip()]
        if not cells:
            continue
        if i == 1 and cells[0].lower().startswith("address"):
            continue
        if len(cells) < 4:
            bad.append(f"line {i}: needs address, sale price, sale date and a source")
            continue
        addr, price_s, date_s, *rest = cells
        try:
            price = flip._num(price_s, "price", 1_000, 50_000_000)
        except flip.Refused:
            bad.append(f"line {i}: '{price_s}' isn't a sale price")
            continue
        day = re_hub.parse_date(date_s)
        if not day or day > today.isoformat():
            bad.append(f"line {i}: '{date_s}' isn't a past sale date")
            continue
        sqft = None
        if rest and rest[0].replace(",", "").replace(".", "").isdigit():
            sqft = float(rest[0].replace(",", ""))
            rest = rest[1:]
        source = ", ".join(rest)[:300]
        if not source:
            bad.append(f"line {i}: no source (MLS number, county record or link)")
            continue
        c = {"id": uuid.uuid4().hex[:10], "address": addr[:200], "sale_price": round(price),
             "sale_date": day, "sqft": round(sqft) if sqft else None,
             "per_sqft": round(price / sqft) if sqft else None, "source": source,
             "link": source if source.startswith("http") else None, "added": "pasted by you"}
        comps.append(c)
    return comps, bad


def arv_range(comps: list[dict], sqft: float | None, today: date | None = None) -> dict | None:
    """ARV low / base / high from real comps and how much to trust it."""
    today = today or _now().date()
    if len(comps) < 3:
        return None
    sized = [c for c in comps if c.get("per_sqft")]
    if sqft and len(sized) >= 3:
        r = flip_research.arv_range(sized, sqft)
        r["method"] = f"$ per sqft of {len(sized)} comps x {sqft:,.0f} sqft"
        n = len(sized)
    else:
        prices = sorted(c["sale_price"] for c in comps)
        r = {"low": round(flip_research._pct(prices, .25), -3),
             "base": round(statistics.median(prices), -3),
             "high": round(flip_research._pct(prices, .75), -3), "from": len(comps),
             "method": "sale prices of the comps, NOT adjusted for size (add sqft for a "
                       "better range)"}
        n = 0
    ages = [(today - date.fromisoformat(c["sale_date"])).days for c in comps]
    recent = sum(1 for a in ages if a <= 183)
    spread = (r["high"] - r["low"]) / r["base"] if r["base"] else 1
    if n >= 8 and recent >= 6 and spread <= 0.25:
        conf = "high"
    elif n >= 5 and spread <= 0.40:
        conf = "medium"
    else:
        conf = "low"
    r["confidence"] = conf
    r["why"] = (f"{len(comps)} comp(s), {recent} sold in the last 6 months, "
                f"range {spread * 100:.0f}% of the middle"
                + ("" if n else ", not size-adjusted"))
    return r


# --- the analysis shown on the record ---

def _photo_scope(db, tenant_id, prop_id: str) -> dict | None:
    rows = _rows(db, tenant_id, f"{SCOPE_KEY}{prop_id}")
    rows = [r for r in rows if r.key == f"{SCOPE_KEY}{prop_id}"]
    return json.loads(rows[-1].content) if rows else None


def files(db, tenant_id, prop_id: str) -> list[dict]:
    rows = db.execute(select(PropertyFile.id, PropertyFile.kind, PropertyFile.name,
                             PropertyFile.media_type, PropertyFile.size, PropertyFile.note,
                             PropertyFile.created_at).where(
        PropertyFile.tenant_id == tenant_id, PropertyFile.property_id == prop_id,
        PropertyFile.removed.is_(False)).order_by(PropertyFile.created_at)).all()
    return [{"id": str(i), "kind": k, "name": n, "media_type": m, "size": s, "note": note,
             "at": at.isoformat(timespec="seconds") if at else None}
            for i, k, n, m, s, note, at in rows]


def _given(p: dict, k: str) -> str:
    """'your number', or where a carried-over number came from (ADR-228: a lead's ARV)."""
    src = (p.get("facts_src") or {}).get(k)
    return "your number" if not src or src == "typed by you" else src


def analysis(db, tenant_id, p: dict, today: date | None = None) -> dict:
    today = today or _now().date()
    facts = p.get("facts") or {}
    sqft = facts.get("sqft")
    live = (p.get("research") or {}).get("comps") or []
    comps = live + (p.get("comps") or [])
    arv = arv_range(comps, sqft, today)
    scope = p.get("scope") or "mid"
    rehab = flip_research.rehab_range(scope, sqft)
    ps = _photo_scope(db, tenant_id, p["id"])
    if ps and ps.get("mode") == "live" and ps.get("total"):
        rehab_used = {"low": ps["total"]["low"], "base": round((ps["total"]["low"]
                      + ps["total"]["high"]) / 2, -2), "high": ps["total"]["high"],
                      "from": "photo scope (" + SCOPE_LABEL + ")"}
    elif rehab:
        rehab_used = {**{k: rehab[k] for k in ("low", "base", "high")},
                      "from": f"{rehab['label']} at Jackson's $/sqft assumptions"}
    else:
        rehab_used = None
    if facts.get("rehab") is not None:
        r = facts["rehab"]
        rehab_used = {"low": r, "base": r, "high": r, "from": _given(p, "rehab")}
    if facts.get("arv") is not None:
        a = facts["arv"]
        arv_used = {"low": a, "base": a, "high": a, "confidence": "yours",
                    "from": _given(p, "arv")}
    else:
        arv_used = {**arv, "from": "comps"} if arv else None
    months = dict(zip(("low", "base", "high"), flip_research.SCOPES[scope]["months"],
                      strict=True))
    mao = None
    if arv_used and rehab_used:
        mao = {"low": round(0.7 * arv_used["low"] - rehab_used["high"]),
               "base": round(0.7 * arv_used["base"] - rehab_used["base"]),
               "high": round(0.7 * arv_used["high"] - rehab_used["low"]),
               "rule": "70% rule: 70% of ARV minus rehab (low uses low ARV and high rehab)"}
    county = p.get("county")
    pa = flip_research.pa_defaults(p["address"], county, facts.get("asking_price"),
                                   facts.get("annual_tax"), None)
    deal = None
    if arv_used and rehab_used and facts.get("asking_price") is not None:
        try:
            deal = flip.analyze(flip.clean({
                "address": p["address"], "asking_price": facts["asking_price"],
                "arv": arv_used["base"], "rehab": rehab_used["base"],
                "months": months["base"], "selling_pct": pa["selling_pct"],
                "holding_monthly": pa["holding_monthly"], "closing_buy": pa["closing_buy"],
                "investor_terms": "flat", "wf_settings": waterfall.settings(db, tenant_id),
                "wf": {"scope": scope, "days": waterfall.DEFAULT_DAYS}}))
        except flip.Refused as e:
            deal = {"error": str(e)}
    need = []
    if not sqft:
        need.append("Living area (sqft): from the county assessment page or the listing")
    if not (facts.get("beds") and facts.get("baths")):
        need.append("Beds and baths")
    if len(comps) < 3 and facts.get("arv") is None:
        need.append(f"At least 3 sold comps with dates and sources (have {len(comps)})")
    elif arv and arv["confidence"] == "low" and facts.get("arv") is None:
        need.append("Better comps: more recent, similar size (ARV confidence is low)")
    if facts.get("asking_price") is None:
        need.append("Asking or likely contract price")
    if facts.get("annual_tax") is None:
        need.append("Annual property tax (county assessment page)")
    if not any(f["kind"] == "photo" for f in files(db, tenant_id, p["id"])):
        need.append("Photos of every room, the roof, the basement and the systems")
    elif not ps or ps.get("mode") != "live":
        need.append("Draft the rehab scope from the photos")
    if facts.get("rehab") is None:
        need.append("A contractor's walk-through and written bid")
    if not facts.get("occupancy"):
        need.append("Occupancy: vacant, owner-occupied or tenant (and any lease)")
    need += ["Title search: liens, judgments, back taxes", "Seller's motivation and timeline"]
    inspect = list(INSPECT)
    if ps and ps.get("mode") == "live":
        inspect = [f"From the photos: {v}" for v in ps.get("verify") or []] + inspect
    guide = next((g for g in re_guides.GUIDES if g["county"] == county), None)
    return {"comps": comps, "arv": arv_used, "arv_from_comps": arv,
            "rehab": rehab_used, "rehab_by_scope": rehab, "photo_scope": ps,
            "months": months, "mao_70": mao, "pa": pa, "deal": deal, "need": need,
            "inspect": inspect,
            "public": {"assessment": (guide or {}).get("assessment"),
                       "note": None if (guide or {}).get("assessment") else
                       "No assessment link on file for this county yet: use the county's "
                       "official assessment search."},
            "comp_mode": _comp_mode(p)}


def _comp_mode(p: dict) -> str:
    mode = (p.get("research") or {}).get("mode") or "MOCK"
    if mode == "MOCK" and p.get("comps"):
        return "MANUAL: pasted by you, each with its source"
    return mode


# --- intake ---

def _research(p: dict, client=None, paid=None) -> dict:
    """Comps for any address (ADR-227). Philadelphia: OPA public records. York and Adams:
    the counties' parcel records. Everywhere else: RentCast when Steady has connected it,
    each lookup counted inside his monthly limit (paid), else MOCK with the reason."""

    sqft = (p.get("facts") or {}).get("sqft")
    at = _now().isoformat(timespec="seconds")
    if flip_research.in_philadelphia(p["address"]):
        c = flip_research.philly_comps(p["address"], sqft, client)
        mode = "LIVE: Philadelphia Office of Property Assessment (public records)"
    else:
        c = flip_research.free_comps(p["address"], sqft, p.get("county"), client, paid=paid)
        if not c.get("source") or (not c["comps"] and not c.get("paid")):
            return {"mode": "MOCK", "subject": None, "comps": [],
                    "note": c.get("note") or NO_COMPS, "at": at}
        mode = ("PAID: " if c.get("paid") else "LIVE: ") + c["source"]
    comps = [{**x, "id": uuid.uuid4().hex[:10], "source": c["source"],
              "added": "public records lookup" if not c.get("paid") else "RentCast lookup"}
             for x in c["comps"]]
    out = {"mode": mode, "subject": c.get("subject"), "comps": comps,
           "note": c.get("note") or "", "sqft": c.get("sqft"), "at": at}
    if c.get("estimate"):
        out["market_value"] = {**c["estimate"], "source": c["source"], "date": at[:10]}
    if c.get("error"):
        out["error"] = c["error"]
    return out


def _paid(db, tenant_id):
    from . import rentcast_comps

    return lambda: rentcast_comps.take(db, tenant_id)


def _note_paid(db, tenant_id, research: dict) -> None:
    from . import rentcast_comps

    if research["mode"].startswith("PAID"):
        rentcast_comps.note_result(db, tenant_id, research.get("error"))


def _addresses(raw: dict) -> list[str]:
    lines = [raw.get("address")] if raw.get("address") else []
    lines += str(raw.get("addresses") or "").splitlines()
    out = []
    for a in lines:
        a = _clean_text(a)
        if a and a.lower() not in {x.lower() for x in out}:
            out.append(a)
    if not out:
        raise flip.Refused("address: the property's street address (or one per line)")
    if len(out) > MAX_BATCH:
        raise flip.Refused(f"at most {MAX_BATCH} addresses at a time")
    for a in out:
        if len(a) < 5:
            raise flip.Refused(f"'{a}' isn't a street address")
    return out


def _full(a: str, county: str | None, client=None) -> tuple[str, str | None]:
    """ADR-227: any address is accepted. When it has no ZIP or state, or its county isn't
    known, the Census Bureau's geocoder fills in the town, county, state and ZIP; when the
    Bureau can't place it, the address stays as typed (nothing is guessed)."""
    from . import county_comps

    picked = flip_research.county_for(a, county)
    if flip_research.in_philadelphia(a) or (picked and county_comps._has_state(a)):
        return a, picked
    loc = flip_research.place(a, client)
    if not loc or loc.get("state") not in (None, "PA"):
        return a, picked
    return loc.get("matched") or a, county or loc.get("county") or picked


def intake(db, tenant_id, user_id, raw: dict, client=None) -> list[dict]:
    """New property records from one address or a list. An address already on file is
    returned as it is (by its normalized form), not duplicated."""
    source = raw.get("source") or "jackson"
    if source not in SOURCES:
        raise flip.Refused("source: " + ", ".join(SOURCES))
    county = raw.get("county") or None
    if county and county not in flip_research.PA_COUNTIES:
        raise flip.Refused("county: a Pennsylvania county")
    seller_id = raw.get("seller_id") or None
    if seller_id:
        _seller(db, tenant_id, seller_id)
    elif raw.get("seller"):
        seller_id = save_seller(db, tenant_id, user_id, raw["seller"])["id"]
    have = {re_hub.norm_key(p["address"]): p for p in properties(db, tenant_id)}
    addresses = _addresses(raw)
    out = []
    for a in addresses:
        a, county_a = _full(a, county, client)
        k = re_hub.norm_key(a)
        if k in have:
            out.append(view(db, tenant_id, have[k]["id"]))
            continue
        facts, src = _facts(raw if len(addresses) == 1 else {})
        p = {"id": uuid.uuid4().hex[:12], "address": a,
             "county": county_a, "source": source,
             "seller_id": seller_id, "stage": "lead", "facts": facts, "facts_src": src,
             "scope": raw.get("scope") if raw.get("scope") in flip_research.SCOPES else "mid",
             "comps": [], "notes": [], "deal_id": None,
             "created": _now().isoformat(timespec="seconds")}
        for k, v in (raw.get("facts_src") or {}).items():  # ADR-228: where they came from
            if k in p["facts"] and v:
                p["facts_src"][k] = _clean_text(v)
        # ADR-228: an ARV that came with it (a researched lead) needs no paid lookup
        p["research"] = _research(p, client, None if facts.get("arv") is not None
                                  else _paid(db, tenant_id))
        _note_paid(db, tenant_id, p["research"])
        subj = p["research"].get("subject") or {}
        if subj.get("sqft") and "sqft" not in facts:
            p["facts"]["sqft"] = float(subj["sqft"])
            p["facts_src"]["sqft"] = p["research"]["mode"].split(": ", 1)[-1]
        if raw.get("comps_text") and len(addresses) == 1:
            comps, bad = parse_comps(str(raw["comps_text"]))
            if bad:
                raise flip.Refused("; ".join(bad[:5]))
            p["comps"] = comps
        if raw.get("note") and len(addresses) == 1:
            p["notes"].append({"at": p["created"], "text": str(raw["note"]).strip()[:2000]})
        _advance(db, tenant_id, p)
        _put(db, tenant_id, user_id, f"{PROP_KEY}{p['id']}", p)
        have[k] = p
        out.append(view(db, tenant_id, p["id"]))
    return out


def _advance(db, tenant_id, p: dict) -> None:
    """A lead with ARV, rehab and a max offer is analyzed. Never moves a record backwards."""
    if p["stage"] == "lead":
        a = analysis(db, tenant_id, p)
        if a["mao_70"] is not None:
            p["stage"] = "analyzed"


def update(db, tenant_id, user_id, prop_id: str, raw: dict, client=None) -> dict:
    r, p = _find(db, tenant_id, prop_id)
    p["facts"], p["facts_src"] = _facts(raw, p)
    for k, v in (raw.get("facts_src") or {}).items():  # ADR-228: carried-over numbers
        if k in p["facts"] and v:
            p["facts_src"][k] = _clean_text(v)
    if "scope" in raw:
        if raw["scope"] not in flip_research.SCOPES:
            raise flip.Refused("scope: cosmetic, mid or heavy")
        p["scope"] = raw["scope"]
    if "county" in raw:
        c = raw["county"] or None
        if c and c not in flip_research.PA_COUNTIES:
            raise flip.Refused("county: a Pennsylvania county")
        p["county"] = flip_research.county_for(p["address"], c)
    if "seller_id" in raw:
        sid = raw["seller_id"] or None
        if sid:
            _seller(db, tenant_id, sid)
        p["seller_id"] = sid
    if "stage" in raw:
        if raw["stage"] not in STAGE_KEYS:
            raise flip.Refused("stage: " + ", ".join(STAGE_KEYS))
        p["stage"] = raw["stage"]
    if raw.get("note"):
        p["notes"].append({"at": _now().isoformat(timespec="seconds"),
                           "text": str(raw["note"]).strip()[:2000]})
    if raw.get("comps_text"):
        comps, bad = parse_comps(str(raw["comps_text"]))
        if bad:
            raise flip.Refused("; ".join(bad[:5]))
        p["comps"] = ([] if raw.get("replace_comps") else p["comps"]) + comps
    if raw.get("drop_comp"):
        p["comps"] = [c for c in p["comps"] if c["id"] != raw["drop_comp"]]
    if raw.get("refresh"):
        p["research"] = _research(p, client, _paid(db, tenant_id))
        _note_paid(db, tenant_id, p["research"])
    _advance(db, tenant_id, p)
    _put(db, tenant_id, user_id, f"{PROP_KEY}{prop_id}", p, r)
    return view(db, tenant_id, prop_id)


def view(db, tenant_id, prop_id: str) -> dict:
    _, p = _find(db, tenant_id, prop_id)
    seller = None
    if p.get("seller_id"):
        try:
            seller = _seller(db, tenant_id, p["seller_id"])[1]
        except KeyError:
            seller = None
    return {**p, "seller": seller, "files": files(db, tenant_id, prop_id),
            "analysis": analysis(db, tenant_id, p), "source_label": SOURCES[p["source"]],
            "stage_label": dict(STAGES)[p["stage"]]}


def board(db, tenant_id) -> dict:
    ps = properties(db, tenant_id)
    ss = {s["id"]: s for s in sellers(db, tenant_id)}
    groups = {}
    for p in ps:
        if p.get("seller_id") in ss:
            groups.setdefault(p["seller_id"], []).append(p["id"])
    rows = []
    for p in reversed(ps):
        a = analysis(db, tenant_id, p)
        rows.append({"id": p["id"], "address": p["address"], "stage": p["stage"],
                     "source": p["source"], "seller": ss.get(p.get("seller_id"), {}).get("name"),
                     "arv": a["arv"]["base"] if a["arv"] else None,
                     "confidence": a["arv"]["confidence"] if a["arv"] else None,
                     "mao": a["mao_70"]["base"] if a["mao_70"] else None,
                     "need": len(a["need"]), "deal_id": p.get("deal_id")})
    return {"properties": rows, "sellers": [{**s, "properties": groups.get(s["id"], [])}
                                           for s in ss.values()],
            "stages": [{"key": k, "label": v, "n": sum(1 for p in ps if p["stage"] == k)}
                       for k, v in STAGES],
            "counties": flip_research.PA_COUNTIES,
            "scopes": {k: v["label"] for k, v in flip_research.SCOPES.items()},
            "facts": {k: v[0] for k, v in FACTS.items()}, "text_facts": TEXT_FACTS,
            "rules": ["Comps come only from public records or what you paste, each with its "
                      "source and date. No comp, no ARV: Jackson never makes one up.",
                      "Rehab from photos is an ESTIMATE FROM PHOTOS ONLY; an inspector and a "
                      "contractor's bid verify it.",
                      "Nothing paid runs from here; nothing is sent to anyone."]}


# --- uploads ---

def add_file(db, tenant_id, user_id, prop_id: str, raw: dict) -> dict:
    _find(db, tenant_id, prop_id)
    name = _clean_text(raw.get("name"), 200) or "file"
    mt = str(raw.get("media_type") or "").lower()
    try:
        data = base64.b64decode(str(raw.get("data") or ""), validate=True)
    except ValueError:
        raise flip.Refused("the file didn't arrive whole; try again") from None
    if not data:
        raise flip.Refused("the file is empty")
    if len(data) > MAX_FILE:
        raise flip.Refused("10 MB at most per file")
    if mt in PHOTO_TYPES:
        if not data.startswith(PHOTO_TYPES[mt]):
            raise flip.Refused(f"that isn't a real {mt.split('/')[1].upper()} image")
        kind = "photo"
    elif mt == "application/pdf":
        if not data.startswith(b"%PDF"):
            raise flip.Refused("that isn't a real PDF")
        kind = "pdf"
    elif mt in OTHER_TYPES:
        kind = "other"
    else:
        raise flip.Refused("photos (JPEG, PNG, WebP, GIF), PDFs or text files only")
    if len(files(db, tenant_id, prop_id)) >= MAX_FILES:
        raise flip.Refused(f"{MAX_FILES} files at most per property")
    f = PropertyFile(tenant_id=tenant_id, property_id=prop_id, kind=kind, name=name,
                     media_type=mt, size=len(data), data=data,
                     note=_clean_text(raw.get("note"), 300) or None, created_by=user_id)
    db.add(f)
    db.flush()
    return {"id": str(f.id), "kind": kind, "name": name, "size": len(data)}


def get_file(db, tenant_id, prop_id: str, file_id: str) -> PropertyFile:
    try:
        fid = uuid.UUID(file_id)
    except ValueError:
        raise KeyError(file_id) from None
    f = db.scalar(select(PropertyFile).where(
        PropertyFile.tenant_id == tenant_id, PropertyFile.id == fid,
        PropertyFile.property_id == prop_id, PropertyFile.removed.is_(False)))
    if f is None:
        raise KeyError(file_id)
    return f


def remove_file(db, tenant_id, prop_id: str, file_id: str) -> None:
    get_file(db, tenant_id, prop_id, file_id).removed = True
    db.flush()


# --- the rehab scope from photos (worker) ---

SCOPE_SYSTEM = (
    "You look at photos (and any inspection report or listing sheet) of one house a "
    "Pennsylvania investor may buy and rehab. Draft a room-by-room rehab scope from what is "
    "VISIBLE ONLY. For each item give a low and high cost in US dollars for typical "
    "Pennsylvania contractor pricing. Never guess about what you can't see: put anything "
    "that needs a closer look (roof, structure, systems, moisture, hidden damage) in "
    "'verify' for the inspector. Say which photo each room came from. Pick an overall scope: "
    "cosmetic, mid or heavy. If the photos don't show a house, return no rooms and say so "
    "in 'summary'. This is an ESTIMATE FROM PHOTOS ONLY.")
SCOPE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "scope": {"type": "string", "enum": ["cosmetic", "mid", "heavy"]},
        "rooms": {"type": "array", "items": {"type": "object", "properties": {
            "room": {"type": "string"}, "seen_in": {"type": "string"},
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "work": {"type": "string"}, "low": {"type": "number"},
                "high": {"type": "number"}}, "required": ["work", "low", "high"],
                "additionalProperties": False}}},
            "required": ["room", "seen_in", "items"], "additionalProperties": False}},
        "verify": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "scope", "rooms", "verify"], "additionalProperties": False,
}
MAX_PHOTOS = 12
MAX_PDFS = 2
MAX_SEND = 18 * 1024 * 1024


def request_scope(db, tenant_id, writer, prop_id: str) -> dict:
    from .runs import CommandError, create_run

    _, p = _find(db, tenant_id, prop_id)
    if not any(f["kind"] == "photo" for f in files(db, tenant_id, prop_id)):
        raise flip.Refused("upload photos first")
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "BUILD", "objective": f"Rehab scope from photos: {p['address']}"[:300],
            "idempotency_key": f"re-scope-{uuid.uuid4().hex}", "business_id": None},
            first_task={"kind": "re_photo_scope", "title": f"Rehab scope from photos: "
                        f"{p['address']}"[:200], "tool_scope": [],
                        "input": {"property_id": prop_id}})
    except CommandError as e:
        db.rollback()
        raise flip.Refused(e.message) from None
    return {"run_id": str(run.id), "how": "Jackson is looking at the photos. The scope shows "
            "here in a minute, labelled ESTIMATE FROM PHOTOS ONLY."}


def scope_handler(ctx):
    from .models_ai.base import ModelRequest
    from .worker import NonRetryableError, TaskResult

    pid = str((ctx.input or {}).get("property_id") or "")
    with ctx.db_session() as db:
        r = db.scalar(select(MemoryRecord).where(
            MemoryRecord.tenant_id == ctx.tenant_id, MemoryRecord.key == f"{PROP_KEY}{pid}",
            MemoryRecord.status == "active"))
        if r is None:
            raise NonRetryableError("property not found")
        p = json.loads(r.content)
        fs = db.scalars(select(PropertyFile).where(
            PropertyFile.tenant_id == ctx.tenant_id, PropertyFile.property_id == pid,
            PropertyFile.removed.is_(False), PropertyFile.kind.in_(("photo", "pdf")))
            .order_by(PropertyFile.created_at.desc())).all()
        photos = [f for f in fs if f.kind == "photo"][:MAX_PHOTOS]
        pdfs = [f for f in fs if f.kind == "pdf"][:MAX_PDFS]
        sent, total = [], 0
        for f in photos + pdfs:
            if total + f.size > MAX_SEND:
                continue
            total += f.size
            sent.append((f.name, f.media_type, base64.b64encode(f.data).decode()))
        db.rollback()
    if not any(mt.startswith("image/") for _, mt, _ in sent):
        raise NonRetryableError("no photos to look at")
    facts = p.get("facts") or {}
    user = json.dumps({"address": p["address"], "sqft": facts.get("sqft"),
                       "year_built": facts.get("year_built"),
                       "files_in_order": [n for n, _, _ in sent]})
    resp = ctx.call_model("standard", ModelRequest(
        system=SCOPE_SYSTEM, user=user, max_tokens=6000, json_schema=SCOPE_SCHEMA,
        attachments=tuple({"media_type": mt, "data": d} for _, mt, d in sent)))
    at = _now().isoformat(timespec="seconds")
    if resp.mode != "live":
        out = {"mode": "MOCK", "at": at, "rooms": [], "total": None, "verify": [],
               "photos": len(sent), "label": SCOPE_LABEL,
               "summary": "MOCK: no AI model is connected (ANTHROPIC_API_KEY), so no scope "
                          "was drafted and no numbers were made up."}
    else:
        got = json.loads(resp.text)
        rooms = []
        for rm in got.get("rooms") or []:
            items = []
            for it in rm.get("items") or []:
                lo, hi = max(0, float(it["low"])), max(0, float(it["high"]))
                if hi < lo:
                    lo, hi = hi, lo
                items.append({"work": str(it["work"])[:200], "low": round(lo, -1),
                              "high": round(hi, -1)})
            rooms.append({"room": str(rm["room"])[:80], "seen_in": str(rm["seen_in"])[:120],
                          "items": items, "low": sum(i["low"] for i in items),
                          "high": sum(i["high"] for i in items)})
        total = {"low": round(sum(r_["low"] for r_ in rooms), -2),
                 "high": round(sum(r_["high"] for r_ in rooms), -2)} if rooms else None
        out = {"mode": "live", "at": at, "summary": str(got.get("summary") or "")[:600],
               "scope": got.get("scope"), "rooms": rooms, "total": total,
               "verify": [str(v)[:200] for v in got.get("verify") or []][:20],
               "photos": len(sent), "model": resp.model, "label": SCOPE_LABEL}
    with ctx.db_session() as db:  # the worker may only insert: the newest row wins
        db.add(MemoryRecord(tenant_id=ctx.tenant_id, kind="project_state",
                            epistemic="hypothesis", key=f"{SCOPE_KEY}{pid}", impact="low",
                            source_type="agent", content=json.dumps(out)))
        db.commit()
    return TaskResult({"property_id": pid, "mode": out["mode"],
                       "summary": f"rehab scope from {len(sent)} file(s) ({out['mode']})"})


# --- the one-page report ---

def _m(x) -> str:
    return f"${x:,.0f}" if isinstance(x, int | float) else "not known yet"


def report_md(v: dict) -> str:
    a, f = v["analysis"], v.get("facts") or {}
    src = v.get("facts_src") or {}
    lines = [f"# Property report: {v['address']}", "",
             f"Stage: {v['stage_label']} · Source: {v['source_label']}"
             + (f" · Seller: {v['seller']['name']}" if v.get("seller") else "")
             + f" · County: {v.get('county') or 'not set'}", "",
             "Every number below is either a public record, something you typed, or an "
             "ESTIMATE labelled as one. Nothing is invented.", "", "## Facts"]
    for k, label in {**{k: x[0] for k, x in FACTS.items()}, **TEXT_FACTS}.items():
        if k in f:
            val = f[k] if isinstance(f[k], str) else f"{f[k]:,.0f}"
            lines.append(f"- {label}: {val} ({src.get(k, '')})")
    if a["public"]["assessment"]:
        lines.append(f"- County assessment page: {a['public']['assessment']}")
    lines += ["", f"## Comps ({a['comp_mode']})"]
    if a["comps"]:
        for c in a["comps"]:
            lines.append(f"- {c['address']}: {_m(c['sale_price'])} on {c['sale_date']}"
                         + (f", {c['sqft']:,} sqft" if c.get("sqft") else "")
                         + f". Source: {c.get('link') or c['source']}")
    else:
        lines.append("- None yet. " + NO_COMPS)
    lines += ["", "## Numbers"]
    arv = a["arv"]
    lines.append(f"- ARV: {_m(arv['low'])} to {_m(arv['high'])}, middle {_m(arv['base'])} "
                 f"(confidence {arv['confidence']}; {arv.get('why') or arv['from']})"
                 if arv else "- ARV: not enough comps yet (needs 3)")
    rh = a["rehab"]
    lines.append(f"- Rehab: {_m(rh['low'])} to {_m(rh['high'])} ({rh['from']}). ESTIMATE."
                 if rh else "- Rehab: type the sqft or upload photos")
    mo = a["months"]
    lines.append(f"- Timeline: {mo['low']} to {mo['high']} months for this scope (assumption)")
    if a["mao_70"]:
        m = a["mao_70"]
        lines.append(f"- Max offer by the 70% rule: {_m(m['low'])} to {_m(m['high'])}, "
                     f"middle {_m(m['base'])}")
    d = a["deal"]
    if d and "error" not in d:
        lines.append(f"- At the asking price: projected profit {_m(d['profit'])}, verdict "
                     f"'{d['verdict']}'")
        lines += [f"  - {x}" for x in d["flags"]]
        w = d.get("waterfall")
        if w:
            i, f, r, g = w["inputs"], w["fee"], w["return"], w["gate"]
            lines += ["", "## Deal structure (PROJECTED, fixed-return funding)",
                      f"- **{g['words']}**",
                      f"- Worst case used: sale {_m(g['worst_sale_price'])} (ARV less "
                      f"{g['inputs_used']['haircut_pct']:g}%), rehab "
                      f"{g['inputs_used']['overrun_pct']:g}% over, "
                      f"{g['inputs_used']['days']:g} days of holding",
                      f"- {g['max_fee_words']}",
                      f"- She funds {_m(w['funds_required'])}: {_m(w['price_line'])} "
                      f"(purchase, rehab, buffer) + {_m(f['amount'])} {f['name']}",
                      f"- Her fixed return {r['pct']:g}% ({r['is']}) = {_m(r['usd'])}: "
                      f"{_m(w['investor_payout'])} at the sale closing whatever the price; "
                      f"{r['annualized_simple_pct']}% a year simple over {i['days']:g} days",
                      f"- Team margin {_m(w['team_margin'])}; team after costs "
                      f"{_m(w['team_profit'])}; her payout is covered down to a "
                      f"{_m(w['breakeven']['her_payback'])} sale",
                      f"- 60-day fit: {w['timeline']['fit']}",
                      f"- {f['note']}"]
    ps = a["photo_scope"]
    if ps:
        lines += ["", f"## Rehab scope from photos ({ps['label']})", "", ps["summary"]]
        for rm in ps["rooms"]:
            lines.append(f"- {rm['room']} ({rm['seen_in']}): {_m(rm['low'])} to "
                         f"{_m(rm['high'])}")
            lines += [f"  - {i['work']}: {_m(i['low'])} to {_m(i['high'])}"
                      for i in rm["items"]]
    lines += ["", "## Inspector and contractor checklist"] + [f"- [ ] {x}" for x in
                                                             a["inspect"]]
    lines += ["", "## What we still need"] + [f"- {x}" for x in a["need"]]
    if v.get("notes"):
        lines += ["", "## Notes"] + [f"- {n['at'][:10]}: {n['text']}" for n in v["notes"]]
    if v.get("files"):
        lines += ["", "## Files"] + [f"- {x['name']} ({x['kind']})" for x in v["files"]]
    lines += ["", flip.NOT_ADVICE]
    return "\n".join(lines) + "\n"


# --- to the Deal Desk, and manual entry ---

def gate_of(deal: dict) -> dict:
    """ADR-213: the protected return gate for the audit log: the status and the exact
    inputs it used."""
    w = deal["analysis"].get("waterfall")
    if not w:
        return {}
    g = w["gate"]
    return {"gate": {"status": g["status"], "words": g["words"],
                     "max_fee_words": g["max_fee_words"], "worst_net": g["worst_net"],
                     "payout": g["payout"]},
            "gate_status": g["status"], "gate_inputs": g["inputs_used"]}


def to_deal(db, tenant_id, user_id, prop_id: str, raw: dict | None = None) -> dict:
    """Send the record's numbers to the Flip Deal Desk (the investor memo lives there).
    Uses the middle ARV and rehab unless Steady typed his own."""
    raw = raw or {}
    r, p = _find(db, tenant_id, prop_id)
    a = analysis(db, tenant_id, p)
    f = p.get("facts") or {}
    if not a["arv"] or not a["rehab"] or f.get("asking_price") is None:
        raise flip.Refused("needs an ARV (3 comps or your number), a rehab number and the "
                           "asking price first")
    form = {"address": p["address"], "asking_price": f["asking_price"],
            "arv": a["arv"]["base"], "rehab": a["rehab"]["base"],
            "months": a["months"]["base"], "selling_pct": a["pa"]["selling_pct"],
            "holding_monthly": a["pa"]["holding_monthly"],
            "closing_buy": a["pa"]["closing_buy"], "investor_terms": "flat",
            "wf": {"scope": p.get("scope") or "mid", "days": waterfall.DEFAULT_DAYS},
            "source": SOURCES[p["source"]], "deal_source": DEAL_SOURCE[p["source"]],
            **{k: v for k, v in raw.items() if v not in (None, "")}}
    if p.get("deal_id"):
        deal = flip.update(db, tenant_id, user_id, p["deal_id"], form)
    else:
        deal = flip.save(db, tenant_id, user_id, form)
        p["deal_id"] = deal["id"]
        _put(db, tenant_id, user_id, f"{PROP_KEY}{prop_id}", p, r)
    return deal


def manual(db, tenant_id, user_id, raw: dict) -> dict:
    """A deal Steady found without Jackson: he types the numbers, and it gets the same
    property record, analysis and Deal Desk entry as any Jackson deal (source manual)."""
    if any(raw.get(k) in (None, "") for k in ("asking_price", "arv", "rehab")):
        # ADR-227: just an address is enough. Jackson adds it, finds comps for the ARV and
        # estimates the rehab; it goes to the Deal Desk once there's a price to judge.
        if len(" ".join(str(raw.get("address") or "").split())) < 5:
            raise flip.Refused("address: the property's street address")
        rec = intake(db, tenant_id, user_id, {
            "address": raw["address"], "source": raw.get("deal_source") or "manual",
            "county": raw.get("county"), "scope": raw.get("scope"), "note": raw.get("notes"),
            **{k: raw.get(k) for k in ("asking_price", "arv", "rehab", "sqft")
               if raw.get(k) not in (None, "")}})[0]
        return {"property": rec, "deal": None}
    flip.clean(raw)  # address, asking price, ARV and rehab are required here
    facts = {k: raw.get(k) for k in ("asking_price", "arv", "rehab", "sqft", "beds",
                                      "baths", "annual_tax") if raw.get(k) not in (None, "")}
    src = raw.get("deal_source") or "manual"
    if src not in ("manual", "akeem", "other"):
        raise flip.Refused("deal_source: manual, akeem or other")
    rec = intake(db, tenant_id, user_id, {"address": raw["address"], "source": src,
                                          "county": raw.get("county"),
                                          "scope": raw.get("scope"), "note": raw.get("notes"),
                                          "seller_id": raw.get("seller_id"), **facts})[0]
    if rec["source"] != src and rec.get("deal_id"):
        raise flip.Refused("that address is already on file; open it instead")
    deal = to_deal(db, tenant_id, user_id, rec["id"], {
        k: raw.get(k) for k in ("offer_price", "investor_terms", "investor_split_pct",
                                "investor_rate_pct", "months", "closing_buy",
                                "holding_monthly", "selling_pct") if raw.get(k) not in
        (None, "")})
    return {"property": view(db, tenant_id, rec["id"]), "deal": deal}

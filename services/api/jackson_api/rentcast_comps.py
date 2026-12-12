"""ADR-226: paid comps for counties with no free sale records, from RentCast's value API.

Off until the owner signs up and sets two Railway variables:
- RENTCAST_API_KEY: the key from RentCast's dashboard (sent only in the X-Api-Key header);
- RENTCAST_MONTHLY_CALLS: how many lookups a month Jackson may make. Set it to the plan's
  included lookups (Growth: 5,000) and Jackson never runs into overage charges on its own.

Used only where no free source exists (Cumberland, Dauphin, Franklin, Lancaster, Lebanon,
Perry and the rest of Pennsylvania outside Philadelphia, York and Adams). One lookup =
one call to GET /v1/avm/value, which returns RentCast's value range and the listings it
compared. Those comps are listings (asking prices, some sold, some not), not closed MLS
sales, and every answer says so. Nothing is made up: a failed lookup says it failed.

Calls are counted per tenant per month in a MemoryRecord; at the limit Jackson stops and
says so, it never raises the limit.
"""

import json
import os
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from .models import MemoryRecord

URL = "https://api.rentcast.io/v1/avm/value"
SOURCE = "RentCast value estimate (nearby listings, not closed MLS sales)"
COMP_COUNT = 15
MAX_RADIUS_MILES = 2
DAYS_OLD = 365


def key() -> str | None:
    return (os.environ.get("RENTCAST_API_KEY") or "").strip() or None


def monthly_limit() -> int | None:
    try:
        n = int(os.environ.get("RENTCAST_MONTHLY_CALLS") or "")
    except ValueError:
        return None
    return n if n > 0 else None


def status(db=None, tenant_id=None) -> dict:
    if not key():
        return {"mode": "off", "line": "RentCast isn't connected: no RENTCAST_API_KEY."}
    if monthly_limit() is None:
        return {"mode": "needs_limit", "line": "RentCast key set, but RENTCAST_MONTHLY_CALLS "
                "isn't, so Jackson makes no paid lookups."}
    used = used_this_month(db, tenant_id) if db is not None and tenant_id else None
    return {"mode": "ready", "used": used, "limit": monthly_limit(),
            "line": f"RentCast on: up to {monthly_limit():,} lookups a month."}


def _month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


def _row(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id,
        MemoryRecord.key == f"rentcast:calls:{_month()}",
        MemoryRecord.status == "active")).first()


def used_this_month(db, tenant_id) -> int:
    r = _row(db, tenant_id)
    return int(json.loads(r.content).get("calls", 0)) if r is not None else 0


def take(db, tenant_id) -> bool:
    """Count one lookup if the month's limit allows it. False means: don't call."""
    limit = monthly_limit()
    if not key() or limit is None:
        return False
    r = _row(db, tenant_id)
    used = int(json.loads(r.content).get("calls", 0)) if r is not None else 0
    if used >= limit:
        return False
    if r is None:
        db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                            key=f"rentcast:calls:{_month()}", impact="low",
                            source_type="tool", content=json.dumps({"calls": 1})))
    else:
        r.content = json.dumps({"calls": used + 1})
    db.flush()
    return True


def comps(address: str, sqft: float | None, client: httpx.Client) -> dict:
    """RentCast's value range and its comparables, in flip_research's comp shape."""
    out = {"source": SOURCE, "subject": None, "comps": [], "note": "", "sqft": sqft,
           "basis": "per_sqft", "paid": True}
    params = {"address": address, "compCount": COMP_COUNT, "maxRadius": MAX_RADIUS_MILES,
              "daysOld": DAYS_OLD}
    if sqft:
        params["squareFootage"] = sqft
    try:
        r = client.get(URL, params=params, headers={"X-Api-Key": key() or "",
                                                     "Accept": "application/json"},
                       timeout=20)
        r.raise_for_status()
        body = r.json()
        subj = body.get("subjectProperty") or {}
        if subj:
            out["subject"] = {"address": subj.get("formattedAddress"),
                              "sqft": subj.get("squareFootage"),
                              "county": subj.get("county")}
            if not sqft and subj.get("squareFootage"):
                out["sqft"] = float(subj["squareFootage"])
        for c in body.get("comparables") or []:
            try:
                price, area = float(c["price"]), float(c.get("squareFootage") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            if price < 20_000 or area <= 0:
                continue
            seen = c.get("removedDate") or c.get("lastSeenDate") or c.get("listedDate") or ""
            out["comps"].append({
                "address": c.get("formattedAddress"), "sale_price": round(price),
                "sale_date": str(seen)[:10], "sqft": round(area),
                "per_sqft": round(price / area), "link": None,
                "status": c.get("status"), "distance": c.get("distance")})
        if body.get("price"):
            out["estimate"] = {"value": round(float(body["price"])),
                               "low": round(float(body.get("priceRangeLow") or 0)) or None,
                               "high": round(float(body.get("priceRangeHigh") or 0)) or None}
        out["note"] = ("Paid comps from RentCast: nearby listings (asking prices), not closed "
                       "sales. Check the ARV against Akeem's MLS comps.")
        if not out["comps"]:
            out["note"] = "RentCast found no comparable listings with a size and price here."
    except (httpx.HTTPError, ValueError, KeyError) as e:
        out["note"] = (f"RentCast didn't answer ({type(e).__name__}). Type the ARV from "
                       "Akeem's comps.")
    return out

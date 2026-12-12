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
    # ADR-227: a key pasted with quotes or spaces around it is the commonest 401
    return (os.environ.get("RENTCAST_API_KEY") or "").strip().strip("'\"").strip() or None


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
    err = last_error(db, tenant_id) if db is not None and tenant_id else None
    return {"mode": "ready", "used": used, "limit": monthly_limit(), "last_error": err,
            "line": (f"RentCast on: up to {monthly_limit():,} lookups a month."
                     + (f" Last problem ({err['at'][:10]}): {err['line']}" if err else ""))}


ERR_KEY = "rentcast:last_error"


def _err_row(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == ERR_KEY,
        MemoryRecord.status == "active")).first()


def last_error(db, tenant_id) -> dict | None:
    """ADR-227: the last settings problem RentCast reported (cleared by a good lookup)."""
    r = _err_row(db, tenant_id)
    if r is None:
        return None
    body = json.loads(r.content)
    return body or None


def note_result(db, tenant_id, err: dict | None) -> None:
    """Keep a config/busy/server problem so the screen can say it; a good answer clears it.
    An address RentCast doesn't know isn't a settings problem, so it changes nothing."""
    if err is not None and err.get("kind") == "address":
        return
    r = _err_row(db, tenant_id)
    body = ({k: err.get(k) for k in ("code", "kind", "line")}
            | {"at": datetime.now(UTC).isoformat(timespec="seconds")}) if err else {}
    if r is None:
        if not body:
            return
        db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                            key=ERR_KEY, impact="low", source_type="tool",
                            content=json.dumps(body)))
    else:
        r.content = json.dumps(body)
    db.flush()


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
    except httpx.HTTPStatusError as e:
        out["error"] = explain(e.response)
        out["note"] = out["error"]["line"]
    except (httpx.HTTPError, ValueError, KeyError) as e:
        out["error"] = {"code": None, "kind": "busy", "retry": True,
                        "line": f"RentCast didn't answer ({type(e).__name__}): a network "
                                "problem, Jackson tries again on the next run."}
        out["note"] = out["error"]["line"]
    return out


# ADR-227: say what RentCast actually answered, so a wrong key, a plan without API access,
# a used-up month or an address it doesn't know never all read as "didn't answer".
CAUSES = {
    400: ("address", False, "RentCast didn't accept this address (400{msg}). Check the "
                            "street, town and ZIP."),
    401: ("config", True, "RentCast refused the key (401{msg}): RENTCAST_API_KEY in Railway "
                          "is wrong, has spaces or quotes around it, or the RentCast account "
                          "has no active API subscription."),
    402: ("config", True, "RentCast wants payment (402{msg}): the API plan's billing isn't "
                          "active."),
    403: ("config", True, "RentCast said no (403{msg}): the key works but the plan doesn't "
                          "include this lookup, or billing isn't active."),
    404: ("address", False, "RentCast has no record for this address (404), so no comps. "
                            "Type the ARV, or try the address with its ZIP."),
    429: ("busy", True, "RentCast says too many lookups (429{msg}): its limit is 20 a second; "
                        "if it says the month's requests are used up, the plan is at its "
                        "limit. Jackson stops for today and tries again tomorrow."),
}


def explain(resp: httpx.Response) -> dict:
    """The status, RentCast's own message (never the key), and what it means in plain words.
    kind: config (Steady's settings), address (this one address), busy, server."""
    code = resp.status_code
    msg = ""
    try:
        body = resp.json()
        if isinstance(body, dict):
            msg = str(body.get("message") or body.get("error") or body.get("detail") or "")
    except ValueError:
        msg = (resp.text or "")[:160]
    k = key()
    if k and k in msg:  # never echo the key, even if a service quotes it back
        msg = msg.replace(k, "[key]")
    msg = " ".join(msg.split())[:160]
    if code in CAUSES:
        kind, retry, words = CAUSES[code]
        line = words.format(msg=f": {msg}" if msg else "")
    elif code >= 500:
        kind, retry = "server", True
        line = f"RentCast had a server problem ({code}). Jackson tries again on the next run."
    else:
        kind, retry = "address", False
        line = f"RentCast answered {code}{': ' + msg if msg else ''}."
    return {"code": code, "kind": kind, "retry": retry, "message": msg, "line": line}


def _client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": "Jackson flip desk"})


def test(db, tenant_id, address: str, client: httpx.Client | None = None) -> dict:
    """ADR-227: one counted lookup, on Steady's tap, to see what RentCast says right now."""
    st = status(db, tenant_id)
    if st["mode"] != "ready":
        return {"ok": False, "code": None, "line": st["line"]}
    if not take(db, tenant_id):
        return {"ok": False, "code": None,
                "line": "This month's RentCast lookups are used up (RENTCAST_MONTHLY_CALLS)."}
    own = client is None
    cl = client or _client()
    try:
        c = comps(address, None, cl)
    finally:
        if own:
            cl.close()
    err = c.get("error")
    note_result(db, tenant_id, err)
    if err:
        return {"ok": False, "code": err["code"], "line": err["line"], "address": address}
    return {"ok": True, "code": 200, "address": address, "comps": len(c["comps"]),
            "line": f"RentCast works: {len(c['comps'])} comparable listing(s) for {address}"
                    + (f", its value about ${c['estimate']['value']:,}" if c.get("estimate")
                       else "") + ". One lookup used."}

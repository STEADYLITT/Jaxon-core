"""ADR-236: the licensed MLS feed, off until the broker has a data license.

The only legitimate ways Jackson gets MLS data:
1. An agent exports comps from the MLS and Steady imports the CSV on a deal (re_diligence).
2. The broker licenses data from Bright MLS (the MLS for central Pennsylvania) through
   Bright's data licensing team, which issues credentials for its RESO Web API, an OData
   feed of the standard RESO Property resource. Fees and terms are in Bright's contract;
   Jackson shows no price for it.

This module is that second path, built but switched off: with no BRIGHT_RESO_URL and
BRIGHT_RESO_TOKEN it makes no calls at all. It never signs in with a person's MLS login and
never scrapes an MLS website; sharing a login breaks MLS rules and puts the agent at risk.
Its query has not been run against Bright: when credentials arrive, test it first.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import httpx

URL_VAR, TOKEN_VAR = "BRIGHT_RESO_URL", "BRIGHT_RESO_TOKEN"
FIELDS = ("ListingKey", "StandardStatus", "UnparsedAddress", "PostalCode", "ListPrice",
          "ClosePrice", "CloseDate", "LivingArea", "BedroomsTotal", "BathroomsTotalInteger",
          "DaysOnMarket", "Latitude", "Longitude")
STATUS = {"Closed": "sold", "Active": "active", "Pending": "pending",
          "ActiveUnderContract": "pending"}
HOW = ("The broker asks Bright MLS's data licensing team for a data feed license for this "
       "app. Bright issues a RESO Web API address and token under a fee contract; put them "
       f"in Railway as {URL_VAR} and {TOKEN_VAR}.")


def status() -> dict:
    url, tok = os.environ.get(URL_VAR, "").strip(), os.environ.get(TOKEN_VAR, "").strip()
    if url and tok:
        return {"mode": "ready", "line": "Bright MLS feed credentials are set (not yet "
                "tested against Bright)."}
    return {"mode": "off", "line": "Off: no Bright MLS data license yet. " + HOW}


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def query(postal_code: str, months: int = 12, today: date | None = None,
          top: int = 200) -> dict:
    """OData params for sold, active and pending homes in one ZIP code."""
    today = today or date.today()
    since = (today - timedelta(days=31 * months)).isoformat()
    f = (f"PostalCode eq {_q(postal_code)} and PropertyType eq 'Residential' and "
         f"(StandardStatus eq 'Active' or StandardStatus eq 'Pending' or "
         f"StandardStatus eq 'ActiveUnderContract' or "
         f"(StandardStatus eq 'Closed' and CloseDate ge {since}))")
    return {"$filter": f, "$select": ",".join(FIELDS), "$top": str(top)}


def to_rows(payload: dict) -> list[dict]:
    """RESO Property records to the same rows an imported CSV gives."""
    out = []
    for p in (payload or {}).get("value") or []:
        st = STATUS.get(str(p.get("StandardStatus") or ""), "other")
        price = p.get("ClosePrice") if st == "sold" else p.get("ListPrice")
        if not p.get("UnparsedAddress") or not price:
            continue
        out.append({"address": p["UnparsedAddress"], "status": st, "price": round(price),
                    "date": str(p.get("CloseDate") or "")[:10] or None,
                    "sqft": round(p["LivingArea"]) if p.get("LivingArea") else None,
                    "beds": p.get("BedroomsTotal"), "baths": p.get("BathroomsTotalInteger"),
                    "dom": p.get("DaysOnMarket")})
    return out


def fetch(postal_code: str, client: httpx.Client | None = None) -> dict:
    """Comps for a ZIP from the licensed feed; refuses (no call) while it's off."""
    st = status()
    if st["mode"] != "ready":
        return {"ok": False, "rows": [], "line": st["line"]}
    url = os.environ[URL_VAR].rstrip("/") + "/Property"
    own = client is None
    client = client or httpx.Client(timeout=30)
    try:
        r = client.get(url, params=query(postal_code), headers={
            "Authorization": f"Bearer {os.environ[TOKEN_VAR]}", "Accept": "application/json"})
        if r.status_code != 200:
            return {"ok": False, "rows": [],
                    "line": f"Bright's feed answered {r.status_code}; check the credentials "
                            "and the license's allowed fields."}
        return {"ok": True, "rows": to_rows(r.json()), "line": "From the Bright MLS feed."}
    except (httpx.HTTPError, ValueError) as e:
        return {"ok": False, "rows": [], "line": f"Bright's feed didn't answer "
                f"({type(e).__name__})."}
    finally:
        if own:
            client.close()

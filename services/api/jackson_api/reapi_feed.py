"""ADR-237: comps from RealEstateAPI (REAPI), off until Steady adds a key.

PropStream and Propwire have no public API for comps, and Jackson doesn't scrape them (their
terms forbid it). RealEstateAPI sells the same kind of public-record data by API: its
PropertyComps endpoint (POST https://api.realestateapi.com/v3/PropertyComps, key in the
x-api-key header) returns sold homes near an address. Pricing is pay-as-you-go or a quote
from REAPI; Jackson shows no price for it.

Built and switched off: with no REALESTATEAPI_KEY it makes no calls. It runs only when
Steady presses "Pull comps" on a deal, one call per press, so it never spends on its own.
REAPI documents the request but not each comp's field names, so to_rows reads the common
names defensively. It has not been run against REAPI: test it on one deal first.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import httpx

KEY_VAR = "REALESTATEAPI_KEY"
URL = "https://api.realestateapi.com/v3/PropertyComps"
HOW = ("Sign up at RealEstateAPI (realestateapi.com), copy the API key from its dashboard, "
       f"and put it in Railway as {KEY_VAR}. REAPI prices by usage or by quote.")


def status() -> dict:
    if os.environ.get(KEY_VAR, "").strip():
        return {"mode": "ready", "line": "RealEstateAPI key is set (not yet tested against "
                "REAPI). Press Pull comps on a deal to get its sold comps."}
    return {"mode": "off", "line": "Off: no RealEstateAPI key. " + HOW}


def body(address: str, today: date | None = None, count: int = 20) -> dict:
    """Sold comps within half a mile from the last 12 months."""
    today = today or date.today()
    return {"address": address, "radius": 0.5, "comp_count": count,
            "sale_date_min": (today - timedelta(days=366)).isoformat(),
            "sale_date_max": today.isoformat()}


def _pick(d: dict, *names):
    for n in names:
        v = d.get(n)
        if v not in (None, ""):
            return v
    return None


def _addr(c: dict) -> str | None:
    a = c.get("address")
    if isinstance(a, dict):
        line = _pick(a, "address", "label", "street")
        place = " ".join(str(x) for x in (_pick(a, "city"), _pick(a, "state"),
                                          _pick(a, "zip")) if x)
        return ", ".join(x for x in (line, place) if x) or None
    return str(a).strip() if a else None


def to_rows(payload: dict) -> list[dict]:
    """REAPI comps to the same rows an imported CSV gives (sold, with a sale price)."""
    out = []
    for c in (payload or {}).get("data") or []:
        if not isinstance(c, dict):
            continue
        price = _pick(c, "lastSaleAmount", "lastSalePrice", "salePrice", "soldPrice")
        addr = _addr(c)
        try:
            price = float(str(price).replace(",", "").replace("$", "")) if price else None
        except ValueError:
            price = None
        if not addr or not price or price < 10_000:
            continue
        sqft = _pick(c, "squareFeet", "livingSquareFeet", "buildingSquareFeet", "sqft")
        out.append({"address": addr, "status": "sold", "price": round(price),
                    "date": str(_pick(c, "lastSaleDate", "saleDate", "soldDate") or "")[:10]
                    or None,
                    "sqft": round(float(sqft)) if sqft else None,
                    "beds": _pick(c, "bedrooms", "beds"),
                    "baths": _pick(c, "bathrooms", "baths"),
                    "dom": _pick(c, "daysOnMarket", "mlsDaysOnMarket")})
    return out


def fetch(address: str, client: httpx.Client | None = None,
          today: date | None = None) -> dict:
    """One PropertyComps call; refuses (no call) while it's off."""
    st = status()
    if st["mode"] != "ready":
        return {"ok": False, "rows": [], "line": st["line"]}
    own = client is None
    client = client or httpx.Client()
    try:
        r = client.post(URL, json=body(address, today),
                        headers={"x-api-key": os.environ[KEY_VAR].strip()}, timeout=30)
        if r.status_code in (401, 403):
            return {"ok": False, "rows": [], "line": "RealEstateAPI refused the key; check "
                    f"{KEY_VAR} in Railway."}
        r.raise_for_status()
        rows = to_rows(r.json())
    except (httpx.HTTPError, ValueError) as e:
        return {"ok": False, "rows": [], "line": f"RealEstateAPI didn't answer "
                f"({type(e).__name__}); try again later."}
    finally:
        if own:
            client.close()
    return {"ok": True, "rows": rows,
            "line": f"RealEstateAPI returned {len(rows)} sold comps." if rows else
            "RealEstateAPI returned no sold comps with a price for this address."}

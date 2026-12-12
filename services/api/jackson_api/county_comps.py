"""ADR-225: free sold comps outside Philadelphia, from counties that publish sale prices.

Two counties near Harrisburg publish each parcel's last sale date and price in open,
keyless map services (checked December 2026):
- York: York County Planning Commission open data, parcels updated weekly. It also has the
  living area, so comps carry $ per sqft and the subject's size can be filled in.
- Adams: the county's own CAMA parcels service. It has no living area, so the ARV range
  there comes from the sale prices themselves, not size-adjusted, and says so.

Cumberland, Dauphin, Franklin, Lancaster, Lebanon and Perry do not publish sale prices in a
free machine-readable form (they sell the data, or show it one parcel at a time), so they
still need the ARV typed from Akeem's MLS comps or BatchData (paid).

How a lookup runs: the US Census Bureau's free geocoder places the address (and names its
county when the ZIP table can't), then the county service is asked for residential parcels
within a mile whose last sale was $20,000+ in the last 12 months (24 when 12 finds fewer
than 3). Owner names and mailing addresses are never asked for. Nothing is made up: if a
lookup fails or finds nothing, the note says so.

A parcel's "last sale" is its most recent deed transfer of $20,000+; a sale between
relatives or a distressed sale can still slip through, so the range stays an ESTIMATE.
"""

from datetime import UTC, date, datetime, timedelta

import httpx

GEOCODER = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
RADIUS_MILES = 1
MIN_PRICE = 20_000
MAX_COMPS = 25

SOURCES = {
    "York": {
        "name": "York County Planning Commission open data (assessment records)",
        "url": "https://arcweb1.ycpc.org/server/rest/services/OPEN_DATA/Parcels/"
               "FeatureServer/0/query",
        "where": "CLASS = 'R' AND PRICE >= {min}",
        "fields": {"address": "PROPADR", "date": "SALEDT", "price": "PRICE",
                   "sqft": "RES_LIVING_AREA", "parcel": "PIDN"},
        "date_fmt": "%d-%b-%Y",  # 20-AUG-2026
    },
    "Adams": {
        "name": "Adams County assessment records (CAMA parcels)",
        "url": "https://mapping.adamscountypa.gov/arcgis/rest/services/AGOL/CAMA_Parcels/"
               "MapServer/0/query",
        "where": "PROPERTY_TYPE = 'R' AND SALE_PRICE >= {min}",
        "fields": {"address": "ADDRESS_2", "date": "SALE_DATE", "price": "SALE_PRICE",
                   "sqft": None, "parcel": "Parcel_ID"},
        "date_fmt": "%m/%d/%Y",  # 06/30/2021
    },
}
NO_FREE_SOURCE = ("{county} County doesn't publish sale prices for free, so there are no "
                  "free comps. Type the ARV from Akeem's MLS comps, or use BatchData comps "
                  "(paid, each run waits for the owner's yes).")


def free_counties() -> tuple:
    return tuple(SOURCES)


def _street(address: str) -> str:
    from .flip_research import opa_street

    return opa_street(address)


def geocode(address: str, client: httpx.Client) -> dict | None:
    """{lon, lat, county} from the Census Bureau geocoder, or None if it can't place it."""
    r = client.get(GEOCODER, params={"address": address, "benchmark": "Public_AR_Current",
                                     "vintage": "Current_Current", "layers": "Counties",
                                     "format": "json"}, timeout=15)
    r.raise_for_status()
    matches = (r.json().get("result") or {}).get("addressMatches") or []
    if not matches:
        return None
    m = matches[0]
    xy = m.get("coordinates") or {}
    counties = (m.get("geographies") or {}).get("Counties") or []
    county = None
    if counties and str(counties[0].get("STATE")) == "42":  # Pennsylvania
        county = counties[0].get("BASENAME")
    try:
        return {"lon": float(xy["x"]), "lat": float(xy["y"]), "county": county}
    except (KeyError, TypeError, ValueError):
        return None


def _date(raw, fmt: str) -> date | None:
    if raw in (None, ""):
        return None
    if isinstance(raw, (int, float)):  # epoch milliseconds, if a service ever sends them
        return datetime.fromtimestamp(raw / 1000, UTC).date()
    try:
        return datetime.strptime(str(raw).strip().title(), fmt).date()
    except ValueError:
        return None


def _query(client: httpx.Client, src: dict, lon: float, lat: float) -> list[dict]:
    f = src["fields"]
    out_fields = ",".join(v for v in f.values() if v)
    r = client.get(src["url"], params={
        "where": src["where"].format(min=MIN_PRICE), "outFields": out_fields,
        "geometry": f"{lon},{lat}", "geometryType": "esriGeometryPoint", "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects", "distance": str(RADIUS_MILES),
        "units": "esriSRUnit_StatuteMile", "returnGeometry": "false",
        "resultRecordCount": "2000", "f": "json"}, timeout=20)
    r.raise_for_status()
    body = r.json()
    if "error" in body or not isinstance(body.get("features"), list):
        raise ValueError("unexpected answer")
    return [ft.get("attributes") or {} for ft in body["features"]]


def comps(county: str, address: str, sqft: float | None, client: httpx.Client | None = None,
          today: datetime | None = None, where: dict | None = None) -> dict:
    """Sold residential parcels within a mile of the subject, in the comp shape that
    flip_research uses: {address, sale_price, sale_date, sqft, per_sqft, link}."""
    from . import flip_research

    src = SOURCES[county]
    own = client is None
    client = client or flip_research._client()
    out = {"source": src["name"], "subject": None, "comps": [], "note": "", "sqft": sqft,
           "basis": "per_sqft" if src["fields"]["sqft"] else "sale_price"}
    f = src["fields"]
    try:
        where = where or geocode(address, client)
        if not where:
            out["note"] = ("The Census Bureau's geocoder couldn't place this address, so "
                           "there are no comps. Check the spelling, or type the ARV.")
            return out
        rows = _query(client, src, where["lon"], where["lat"])
        street = _street(address)
        now = (today or datetime.now(UTC)).date()
        found = []
        for a in rows:
            addr = " ".join(str(a.get(f["address"]) or "").split()).upper()
            area = None
            if f["sqft"]:
                try:
                    area = float(a.get(f["sqft"]) or 0) or None
                except (TypeError, ValueError):
                    area = None
            if addr and addr == street:  # the subject itself: its size, never a comp
                out["subject"] = {"address": addr, "sqft": area}
                if area and not sqft:
                    sqft = area
                continue
            try:
                price = float(a.get(f["price"]) or 0)
            except (TypeError, ValueError):
                continue
            sold = _date(a.get(f["date"]), src["date_fmt"])
            if price < MIN_PRICE or not sold or sold > now or not addr:
                continue
            if f["sqft"] and not area:
                continue  # without a size a York sale can't give $ per sqft
            found.append({"address": addr, "sale_price": round(price),
                          "sale_date": sold.isoformat(),
                          "sqft": round(area) if area else None,
                          "per_sqft": round(price / area) if area else None,
                          "link": None, "parcel": str(a.get(f["parcel"]) or "") or None})
        found.sort(key=lambda c: c["sale_date"], reverse=True)
        months = 12
        pick = [c for c in found if c["sale_date"] >= (now - timedelta(days=372)).isoformat()]
        if len(pick) < 3:
            months = 24
            pick = [c for c in found if c["sale_date"] >= (now - timedelta(days=744))
                    .isoformat()]
        if sqft and f["sqft"]:  # like for like: within 25% of the subject's size
            close = [c for c in pick if 0.75 * sqft <= c["sqft"] <= 1.25 * sqft]
            if len(close) >= 3:
                pick = close
        out["comps"] = pick[:MAX_COMPS]
        out["sqft"] = sqft
        out["months"] = months
        if not out["comps"]:
            out["note"] = (f"No home sales of $20,000+ within {RADIUS_MILES} mile in the last "
                           f"{months} months in {county} County's records. Type the ARV from "
                           "Akeem's comps.")
        elif months == 24:
            out["note"] = "Few sales in the last 12 months, so this looks back 24 months."
        if out["comps"] and out["basis"] == "sale_price":
            out["note"] = ((out["note"] + " ") if out["note"] else "") + (
                f"{county} County's records have no living area, so the ARV range comes "
                "from the sale prices, not adjusted for size.")
    except (httpx.HTTPError, ValueError, KeyError) as e:
        out["note"] = (f"{county} County's public records didn't answer "
                       f"({type(e).__name__}). Type the ARV from Akeem's comps.")
    finally:
        if own:
            client.close()
    return out


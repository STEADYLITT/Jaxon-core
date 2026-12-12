"""ADR-214: Steady's target market, south-central Pennsylvania.

Six counties are the default everywhere real estate looks: Cumberland (Mechanicsburg, Camp
Hill, Shippensburg), Dauphin (Harrisburg), Perry, York, Lancaster and Franklin
(Chambersburg). They drive:
- the Lead Source Hub (the county source checklist and the ranking);
- the daily pipeline run (target-county leads first);
- the analyzer defaults (county from the ZIP, local transfer tax where known, where to
  look up the annual tax);
- the morning brief.

Where the numbers come from (Rule Zero):
- Distance: from the ZIP centroid of the lead's address to the Pennsylvania State Capitol
  in Harrisburg, straight-line miles. The ZIP table below is the USPS standard ZIPs of the
  six counties, from the open-source "zipcodes" dataset (MIT, data dated Oct 3, 2021).
  A lead with no ZIP falls back to its town name; with neither, it has no distance and
  says so.
- Price band: the neighborhood's median sale price when Steady types it for the ZIP
  (from Akeem's MLS or a public source he trusts). Until then the band is the lead's own
  ARV, else its list price, and it says which. No neighborhood price is invented.
- Source checklist: official county pages found by search in December 2026. Every link
  shows UNVERIFIED until Steady opens it and confirms it in the hub.

Lists come in by paste or CSV, and since ADR-221 the Deal Finder reads the sheriff's public
sale list for Dauphin, Cumberland and Franklin. Nothing is called, mailed, bid or bought.
"""

import json
import math
import re
from datetime import UTC, datetime

from sqlalchemy import select

from .models import MemoryRecord

KEY = "re:market"
TARGET = [  # county, the towns Steady named
    {"county": "Cumberland", "towns": ["Mechanicsburg", "Camp Hill", "Shippensburg"]},
    {"county": "Dauphin", "towns": ["Harrisburg"]},
    {"county": "Perry", "towns": []},
    {"county": "York", "towns": []},
    {"county": "Lancaster", "towns": []},
    {"county": "Franklin", "towns": ["Chambersburg"]},
]
TARGET_COUNTIES = tuple(t["county"] for t in TARGET)
HBG = (40.2645, -76.8833)  # Pennsylvania State Capitol, Harrisburg
HBG_NAME = "the State Capitol in Harrisburg"
RINGS = ((15, "within 15 miles"), (30, "15 to 30 miles"), (45, "30 to 45 miles"),
         (10_000, "over 45 miles"))
BANDS = ((150_000, "under $150k"), (250_000, "$150k to $250k"), (350_000, "$250k to $350k"),
         (10**12, "$350k and up"))
DIST_RULE = ("Distance: straight-line miles from the ZIP's center (else the town's) to "
             f"{HBG_NAME}. Not driving time.")
BAND_RULE = ("Price band: the neighborhood median you typed for the ZIP; until you type "
             "one, the lead's own ARV, else its list price, and it says which.")

ZIPS = {  # ZIP: (town, county, lat, lon); USPS standard ZIPs, centroid of the ZIP
    "17006": ("Blain", "Perry", 40.3091, -77.5041),
    "17007": ("Boiling Springs", "Cumberland", 40.1218, -77.1157),
    "17011": ("Camp Hill", "Cumberland", 40.2381, -76.9248),
    "17013": ("Carlisle", "Cumberland", 40.2317, -77.1999),
    "17015": ("Carlisle", "Cumberland", 40.1714, -77.2123),
    "17018": ("Dauphin", "Dauphin", 40.4069, -76.8840),
    "17019": ("Dillsburg", "York", 40.0912, -77.0251),
    "17020": ("Duncannon", "Perry", 40.4085, -77.0320),
    "17022": ("Elizabethtown", "Lancaster", 40.1680, -76.6074),
    "17023": ("Elizabethville", "Dauphin", 40.5815, -76.8068),
    "17024": ("Elliottsburg", "Perry", 40.4097, -77.3077),
    "17025": ("Enola", "Cumberland", 40.2920, -77.0001),
    "17028": ("Grantville", "Dauphin", 40.4132, -76.6770),
    "17030": ("Gratz", "Dauphin", 40.6079, -76.7054),
    "17032": ("Halifax", "Dauphin", 40.4808, -76.7823),
    "17033": ("Hershey", "Dauphin", 40.2640, -76.6319),
    "17034": ("Highspire", "Dauphin", 40.2080, -76.7855),
    "17036": ("Hummelstown", "Dauphin", 40.2864, -76.6992),
    "17037": ("Ickesburg", "Perry", 40.4536, -77.3802),
    "17040": ("Landisburg", "Perry", 40.3160, -77.3180),
    "17043": ("Lemoyne", "Cumberland", 40.2525, -76.8973),
    "17045": ("Liverpool", "Perry", 40.5826, -77.0082),
    "17047": ("Loysville", "Perry", 40.3650, -77.4262),
    "17048": ("Lykens", "Dauphin", 40.6034, -76.7200),
    "17050": ("Mechanicsburg", "Cumberland", 40.2470, -77.0232),
    "17053": ("Marysville", "Perry", 40.3281, -77.0245),
    "17055": ("Mechanicsburg", "Cumberland", 40.1752, -76.9935),
    "17057": ("Middletown", "Dauphin", 40.1884, -76.7292),
    "17061": ("Millersburg", "Dauphin", 40.5748, -76.9121),
    "17062": ("Millerstown", "Perry", 40.5514, -77.1165),
    "17065": ("Mount Holly Springs", "Cumberland", 40.1056, -77.1902),
    "17068": ("New Bloomfield", "Perry", 40.4079, -77.1843),
    "17070": ("New Cumberland", "Cumberland", 40.2073, -76.8601),
    "17074": ("Newport", "Perry", 40.4975, -77.1456),
    "17090": ("Shermans Dale", "Perry", 40.3404, -77.1981),
    "17098": ("Williamstown", "Dauphin", 40.5890, -76.6190),
    "17101": ("Harrisburg", "Dauphin", 40.2608, -76.8871),
    "17102": ("Harrisburg", "Dauphin", 40.2711, -76.8973),
    "17103": ("Harrisburg", "Dauphin", 40.2741, -76.8628),
    "17104": ("Harrisburg", "Dauphin", 40.2556, -76.8619),
    "17109": ("Harrisburg", "Dauphin", 40.2900, -76.8214),
    "17110": ("Harrisburg", "Dauphin", 40.3181, -76.8793),
    "17111": ("Harrisburg", "Dauphin", 40.2685, -76.7891),
    "17112": ("Harrisburg", "Dauphin", 40.3622, -76.8069),
    "17113": ("Harrisburg", "Dauphin", 40.2243, -76.8343),
    "17129": ("Harrisburg", "Dauphin", 40.2688, -76.8842),
    "17201": ("Chambersburg", "Franklin", 39.9311, -77.6586),
    "17202": ("Chambersburg", "Franklin", 39.9263, -77.6943),
    "17214": ("Blue Ridge Summit", "Franklin", 39.7400, -77.4658),
    "17217": ("Concord", "Franklin", 40.2733, -77.6834),
    "17219": ("Doylesburg", "Franklin", 40.2246, -77.7129),
    "17220": ("Dry Run", "Franklin", 40.1811, -77.7291),
    "17221": ("Fannettsburg", "Franklin", 40.0598, -77.8157),
    "17222": ("Fayetteville", "Franklin", 39.8877, -77.4885),
    "17224": ("Fort Loudon", "Franklin", 39.9826, -77.8498),
    "17225": ("Greencastle", "Franklin", 39.7992, -77.7534),
    "17232": ("Lurgan", "Franklin", 40.1092, -77.6428),
    "17236": ("Mercersburg", "Franklin", 39.8295, -77.9725),
    "17237": ("Mont Alto", "Franklin", 39.8408, -77.5541),
    "17240": ("Newburg", "Cumberland", 40.1504, -77.5718),
    "17241": ("Newville", "Cumberland", 40.1740, -77.4073),
    "17244": ("Orrstown", "Franklin", 40.0798, -77.6856),
    "17246": ("Pleasant Hall", "Franklin", 40.0225, -77.7134),
    "17252": ("Saint Thomas", "Franklin", 39.9123, -77.8082),
    "17257": ("Shippensburg", "Cumberland", 40.0406, -77.4975),
    "17262": ("Spring Run", "Franklin", 40.1803, -77.7092),
    "17265": ("Upperstrasburg", "Franklin", 40.0345, -77.7863),
    "17266": ("Walnut Bottom", "Cumberland", 40.0853, -77.4125),
    "17268": ("Waynesboro", "Franklin", 39.7972, -77.5924),
    "17271": ("Willow Hill", "Franklin", 40.1120, -77.7837),
    "17302": ("Airville", "York", 39.8187, -76.4246),
    "17309": ("Brogue", "York", 39.8693, -76.4528),
    "17313": ("Dallastown", "York", 39.8803, -76.6532),
    "17314": ("Delta", "York", 39.7677, -76.3254),
    "17315": ("Dover", "York", 40.0285, -76.8729),
    "17319": ("Etters", "York", 40.1600, -76.8028),
    "17321": ("Fawn Grove", "York", 39.7585, -76.4474),
    "17322": ("Felton", "York", 39.8639, -76.5289),
    "17324": ("Gardners", "Cumberland", 40.0415, -77.2641),
    "17327": ("Glen Rock", "York", 39.7874, -76.7565),
    "17329": ("Glenville", "York", 39.7586, -76.8494),
    "17331": ("Hanover", "York", 39.7969, -76.9926),
    "17339": ("Lewisberry", "York", 40.1331, -76.8834),
    "17345": ("Manchester", "York", 40.0683, -76.7358),
    "17347": ("Mount Wolf", "York", 40.0641, -76.6862),
    "17349": ("New Freedom", "York", 39.7764, -76.6845),
    "17352": ("New Park", "York", 39.7647, -76.4945),
    "17356": ("Red Lion", "York", 39.8971, -76.5585),
    "17360": ("Seven Valleys", "York", 39.8614, -76.7562),
    "17361": ("Shrewsbury", "York", 39.7677, -76.6847),
    "17362": ("Spring Grove", "York", 39.8493, -76.8688),
    "17363": ("Stewartstown", "York", 39.7692, -76.5822),
    "17364": ("Thomasville", "York", 39.9272, -76.9003),
    "17365": ("Wellsville", "York", 40.0535, -76.9435),
    "17366": ("Windsor", "York", 39.9318, -76.5497),
    "17368": ("Wrightsville", "York", 39.9890, -76.5126),
    "17370": ("York Haven", "York", 40.1144, -76.7806),
    "17401": ("York", "York", 39.9611, -76.7340),
    "17402": ("York", "York", 39.9472, -76.6665),
    "17403": ("York", "York", 39.9171, -76.7123),
    "17404": ("York", "York", 40.0109, -76.7745),
    "17406": ("York", "York", 40.0185, -76.6559),
    "17407": ("York", "York", 39.8837, -76.7119),
    "17408": ("York", "York", 39.9436, -76.8040),
    "17501": ("Akron", "Lancaster", 40.1568, -76.2038),
    "17502": ("Bainbridge", "Lancaster", 40.0993, -76.6645),
    "17505": ("Bird In Hand", "Lancaster", 40.0708, -76.2029),
    "17509": ("Christiana", "Lancaster", 39.9206, -76.0324),
    "17512": ("Columbia", "Lancaster", 40.0472, -76.4819),
    "17516": ("Conestoga", "Lancaster", 39.9278, -76.3884),
    "17517": ("Denver", "Lancaster", 40.2431, -76.1273),
    "17518": ("Drumore", "Lancaster", 39.8135, -76.2625),
    "17519": ("East Earl", "Lancaster", 40.1386, -76.0254),
    "17520": ("East Petersburg", "Lancaster", 40.0963, -76.3510),
    "17522": ("Ephrata", "Lancaster", 40.1733, -76.1658),
    "17527": ("Gap", "Lancaster", 40.0219, -75.9871),
    "17529": ("Gordonville", "Lancaster", 40.0433, -76.1030),
    "17532": ("Holtwood", "Lancaster", 39.8579, -76.3040),
    "17535": ("Kinzers", "Lancaster", 40.0103, -76.0435),
    "17536": ("Kirkwood", "Lancaster", 39.8494, -76.0675),
    "17538": ("Landisville", "Lancaster", 40.0862, -76.4163),
    "17540": ("Leola", "Lancaster", 40.1010, -76.1879),
    "17543": ("Lititz", "Lancaster", 40.1791, -76.2906),
    "17545": ("Manheim", "Lancaster", 40.1697, -76.4381),
    "17547": ("Marietta", "Lancaster", 40.0733, -76.5849),
    "17551": ("Millersville", "Lancaster", 39.9817, -76.3781),
    "17552": ("Mount Joy", "Lancaster", 40.1136, -76.5062),
    "17554": ("Mountville", "Lancaster", 40.0388, -76.4273),
    "17555": ("Narvon", "Lancaster", 40.1202, -75.9694),
    "17557": ("New Holland", "Lancaster", 40.1205, -76.0689),
    "17560": ("New Providence", "Lancaster", 39.9107, -76.2304),
    "17562": ("Paradise", "Lancaster", 39.9772, -76.0957),
    "17563": ("Peach Bottom", "Lancaster", 39.7687, -76.1943),
    "17565": ("Pequea", "Lancaster", 39.9040, -76.3248),
    "17566": ("Quarryville", "Lancaster", 39.8639, -76.1480),
    "17569": ("Reinholds", "Lancaster", 40.2651, -76.0893),
    "17572": ("Ronks", "Lancaster", 40.0161, -76.1523),
    "17576": ("Smoketown", "Lancaster", 40.0357, -76.1915),
    "17578": ("Stevens", "Lancaster", 40.2267, -76.1790),
    "17579": ("Strasburg", "Lancaster", 39.9618, -76.1792),
    "17581": ("Terre Hill", "Lancaster", 40.1591, -76.0500),
    "17582": ("Washington Boro", "Lancaster", 39.9911, -76.4496),
    "17584": ("Willow Street", "Lancaster", 39.9662, -76.2578),
    "17601": ("Lancaster", "Lancaster", 40.0732, -76.3209),
    "17602": ("Lancaster", "Lancaster", 40.0115, -76.2495),
    "17603": ("Lancaster", "Lancaster", 40.0066, -76.3608),
    "17611": ("Lancaster", "Lancaster", 40.0100, -76.3700),
}

_TOWNS: dict[str, list[str]] = {}
for _z, (_t, _c, _la, _lo) in ZIPS.items():
    _TOWNS.setdefault(_t.upper(), []).append(_z)


def miles(a: tuple, b: tuple) -> float:
    """Great-circle miles between two (lat, lon) points."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def _zip_of(address: str) -> str | None:
    """The last 5-digit group that isn't the house number."""
    words = re.findall(r"\b\d{5}(?:-\d{4})?\b", address or "")
    first = (address or "").strip().split(" ", 1)[0]
    zips = [w[:5] for w in words if w != first]
    return zips[-1] if zips else None


_ENDS = ("ST", "STREET", "AVE", "AVENUE", "RD", "ROAD", "DR", "DRIVE", "LN", "LANE",
         "PL", "BLVD", "CT", "TER", "CIR", "PKWY", "HWY", "PIKE", "WAY", "ALY", "ROW", "SQ")


def _town_part(address: str) -> str:
    """The part of the address after the street, so 'Paradise Rd' isn't the town Paradise."""
    up = (address or "").upper()
    if "," in up:
        return " ".join(up.split(",")[1:])
    words = up.split()
    for i, w in enumerate(words):
        if w.strip(".") in _ENDS and i > 0:
            return " ".join(words[i + 1:])
    return ""


def locate(address: str) -> dict | None:
    """Where an address sits, from its ZIP (else its town name) in the six-county table.
    None when neither is in the table; nothing is guessed."""
    z = _zip_of(address)
    if z and z in ZIPS:
        t, c, la, lo = ZIPS[z]
        return {"zip": z, "town": t, "county": c, "point": (la, lo), "from": f"ZIP {z}"}
    up = _town_part(address)
    for town in sorted(_TOWNS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(town)}\b", up):
            zs = _TOWNS[town]
            counties = {ZIPS[x][1] for x in zs}
            la = sum(ZIPS[x][2] for x in zs) / len(zs)
            lo = sum(ZIPS[x][3] for x in zs) / len(zs)
            return {"zip": None, "town": town.title(),
                    "county": counties.pop() if len(counties) == 1 else None,
                    "point": (la, lo), "from": f"town {town.title()}"}
    return None


def county_from_address(address: str) -> str | None:
    loc = locate(address)
    return loc["county"] if loc else None


def ring(mi: float | None) -> str | None:
    if mi is None:
        return None
    return next(label for top, label in RINGS if mi <= top)


def band(value: float | None) -> tuple[int, str] | None:
    if not value:
        return None
    for i, (top, label) in enumerate(BANDS):
        if value < top:
            return i, label
    return None


# --- Steady's settings: target counties, neighborhood medians, confirmed links ---

def _row(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())).first()


def settings(db, tenant_id) -> dict:
    r = _row(db, tenant_id)
    s = json.loads(r.content) if r is not None else {}
    counties = [c for c in s.get("counties") or TARGET_COUNTIES if c]
    return {"counties": counties, "zip_medians": dict(s.get("zip_medians") or {}),
            "confirmed": dict(s.get("confirmed") or {}), "default": r is None or
            not s.get("counties")}


def _write(db, tenant_id, user_id, s: dict) -> None:
    old = _row(db, tenant_id)
    if old is not None:
        old.status = "superseded"
    body = {k: s[k] for k in ("counties", "zip_medians", "confirmed")}
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact", key=KEY,
                        impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body),
                        supersedes_id=old.id if old is not None else None))
    db.flush()


def save_settings(db, tenant_id, user_id, raw: dict) -> dict:
    from . import flip, flip_research

    s = settings(db, tenant_id)
    if "counties" in raw:
        got = raw["counties"]
        if not isinstance(got, list) or not got:
            raise flip.Refused("counties: a list of Pennsylvania counties")
        names = []
        for c in got:
            c = " ".join(str(c or "").split()).title().removesuffix(" County")
            if c not in flip_research.PA_COUNTIES:
                raise flip.Refused(f"counties: {c or 'blank'} isn't a Pennsylvania county")
            if c not in names:
                names.append(c)
        s["counties"] = names[:20]
    if "zip_medians" in raw:
        got = raw["zip_medians"]
        if not isinstance(got, dict):
            raise flip.Refused("zip_medians: {ZIP: median sale price}")
        meds = dict(s["zip_medians"])
        for z, v in got.items():
            z = str(z).strip()
            if not re.fullmatch(r"\d{5}", z):
                raise flip.Refused(f"zip_medians: {z} isn't a 5-digit ZIP")
            if v in (None, ""):
                meds.pop(z, None)
                continue
            n = flip._num(v, f"median for {z}", 1_000, 50_000_000)
            meds[z] = {"median": round(n), "note": " ".join(str(
                (raw.get("zip_notes") or {}).get(z) or "you typed it").split())[:120]}
        s["zip_medians"] = meds
    _write(db, tenant_id, user_id, s)
    return settings(db, tenant_id)


def confirm_source(db, tenant_id, user_id, county: str, source: str, ok: bool) -> dict:
    from . import flip

    if county not in SOURCES or source not in SOURCE_TYPES:
        raise KeyError(f"{county}:{source}")
    if not SOURCES[county].get(source, {}).get("url"):
        raise flip.Refused("there's no link to confirm for this one: add the page you use "
                           "in your notes")
    s = settings(db, tenant_id)
    k = f"{county}:{source}"
    if ok:
        s["confirmed"][k] = {"by": str(user_id), "at": datetime.now(UTC).date().isoformat()}
    else:
        s["confirmed"].pop(k, None)
    _write(db, tenant_id, user_id, s)
    return checklist(db, tenant_id)


def checklist(db, tenant_id) -> dict:
    s = settings(db, tenant_id)
    out = []
    for c in s["counties"]:
        src = SOURCES.get(c)
        if src is None:
            out.append({"county": c, "items": [], "note": "No checklist for this county "
                        "yet: search '[county] County PA sheriff sale' and use only the "
                        "county's own site."})
            continue
        items = []
        for k, label in SOURCE_TYPES.items():
            e = src.get(k) or {}
            conf = s["confirmed"].get(f"{c}:{k}")
            items.append({"key": k, "label": label, "url": e.get("url"),
                          "where": e.get("where"), "how": e.get("how") or "not found yet",
                          "note": e.get("note"),
                          "status": "confirmed" if conf else (
                              "UNVERIFIED" if e.get("url") else "no link found"),
                          "confirmed_at": conf["at"] if conf else None})
        out.append({"county": c, "towns": next((t["towns"] for t in TARGET
                                                if t["county"] == c), []),
                    "seat": src.get("seat"), "items": items})
    n = sum(1 for c in out for i in c["items"] if i["url"])
    done = sum(1 for c in out for i in c["items"] if i["status"] == "confirmed")
    return {"counties": out, "links": n, "confirmed": done, "checked": CHECKED,
            "rule": "Every link stays UNVERIFIED until you open it and press Confirm. Lists "
                    "come in by download (CSV) or copy and paste into the hub; Jackson "
                    "doesn't scrape county sites.",
            "source_types": [{"key": k, "label": v} for k, v in SOURCE_TYPES.items()]}


# --- per lead ---

def market_of(ld: dict, st: dict) -> dict:
    loc = locate(ld.get("address") or "")
    county = ld.get("county") or (loc or {}).get("county")
    mi = round(miles(loc["point"], HBG), 1) if loc else None
    med = (st["zip_medians"].get(loc["zip"]) if loc and loc.get("zip") else None)
    if med:
        b, basis = band(med["median"]), f"neighborhood median ${med['median']:,} for ZIP " \
            f"{loc['zip']} ({med['note']})"
    elif ld.get("arv"):
        b, basis = band(ld["arv"]), "this lead's ARV (no neighborhood median typed yet)"
    elif ld.get("price"):
        b, basis = band(ld["price"]), "this lead's list price (no neighborhood median " \
            "typed yet)"
    else:
        b, basis = None, "no price yet"
    return {"county": county, "in_target": county in st["counties"] if county else None,
            "zip": (loc or {}).get("zip"), "town": (loc or {}).get("town"),
            "miles": mi, "ring": ring(mi),
            "located_from": (loc or {}).get("from") or "no ZIP or known town in the address",
            "band": b[1] if b else None, "band_i": b[0] if b else None,
            "band_basis": basis}


SORTS = {
    "score": "Jackson's score (deal math, distress, urgency, data)",
    "distance": "Closest to Harrisburg first (target counties first)",
    "band": "Lowest neighborhood price band first, then closest to Harrisburg",
}


def sort_key(by: str):
    far = 10**6

    def k(ld):
        m = ld.get("market") or {}
        out = 0 if m.get("in_target") else 1
        mi = m.get("miles") if m.get("miles") is not None else far
        bi = m.get("band_i") if m.get("band_i") is not None else 99
        if by == "distance":
            return (out, mi, -ld.get("score", 0), ld["address"])
        if by == "band":
            return (out, bi, mi, -ld.get("score", 0), ld["address"])
        return (-ld.get("score", 0), out, mi, ld["address"])
    return k


# --- the county source checklist (ADR-214) ---

CHECKED = "December 2026"
SOURCE_TYPES = {
    "sheriff": "Sheriff sale list",
    "tax_sale": "Tax Claim Bureau: upset, judicial and repository sales",
    "delinquent": "Delinquent tax",
    "probate": "Probate / Register of Wills",
    "code": "Code violations (by municipality)",
    "lis_pendens": "Pre-foreclosure (lis pendens) via the Prothonotary",
}
PASTE = "copy the rows and paste them into the hub"
SEARCH = ("search-only lookup: no list to download; check one address or name at a time "
          "and paste what you need")
SOURCES = {  # found by search in December 2026; the county pages were not opened from here
    "Cumberland": {
        "seat": "Carlisle",
        "sheriff": {"url": "https://www.cumberlandcountypa.gov/2230/Sheriffs-Real-Estate-"
                           "Sales", "where": "Sheriff's real estate sales",
                    "how": "Sale listings online (filter by date, one handbill per case): "
                           + PASTE,
                    "note": "Also: sheriff.cumberlandcountypa.gov/Sheriff.SaleListing/"
                            "PropertySales"},
        "tax_sale": {"url": "https://www.cumberlandcountypa.gov/2282/County-Repository-"
                            "Sales", "where": "Repository sales",
                     "how": "Repository list is a PDF: " + PASTE + ". The upset sale list "
                            "goes online about 45 days before the sale",
                     "note": "Upset sale page: cumberlandcountypa.gov/2735; the 2025 upset "
                             "sale used Bid4Assets"},
        "delinquent": {"url": "https://www.cumberlandcountypa.gov/4113/Delinquent-Real-"
                              "Estate-Tax", "where": "Delinquent real estate tax",
                       "how": SEARCH},
        "probate": {"url": "https://www.cumberlandcountypa.gov/125/Register-of-Wills",
                    "where": "Register of Wills",
                    "how": SEARCH + " (estates from 1994 on; older ones in person)"},
        "code": {"url": "https://carlislepa.org/residents/code_enforcement.php",
                 "where": "Carlisle Borough codes",
                 "how": "No published violation list found: ask the codes office for "
                        "open violations or condemned properties, then paste",
                 "note": "Mechanicsburg, Camp Hill, Shippensburg: no enforcement page "
                         "found, ask the borough office"},
        "lis_pendens": {"url": "https://www.cumberlandcountypa.gov/3805",
                        "where": "Prothonotary records",
                        "how": SEARCH + " (OnBase viewer; docket entries free, images "
                               "$0.08 a page)"},
    },
    "Dauphin": {
        "seat": "Harrisburg",
        "sheriff": {"url": "https://www.dauphincounty.gov/government/publicly-elected-"
                           "officials/sheriff/sheriff-real-estate-sales",
                    "where": "Sheriff real estate sales",
                    "how": "HTML sale listing (sheriffportal.dauphinc.org/salelisting, "
                           "printable 'Crier Report'): " + PASTE,
                    "note": "In person, Thursdays 10 a.m.; full payment the same day"},
        "tax_sale": {"url": "https://www.dauphincounty.gov/government/support-services/"
                            "property-taxes/tax-claim/upset-sale", "where": "Upset sale",
                     "how": "The year's upset sale list (likely a PDF): " + PASTE,
                     "note": "Judicial sale and repository pages sit beside it under "
                             "Tax Claim"},
        "delinquent": {"url": "https://dauphinpa.devnetwedge.com/",
                       "where": "County property search", "how": SEARCH},
        "probate": {"url": "https://www.dauphincounty.gov/government/publicly-elected-"
                           "officials/register-of-wills-clerk-of-orphans-court",
                    "where": "Register of Wills",
                    "how": SEARCH + " (dauphin.pa.publicsearch.us)"},
        "code": {"url": "https://harrisburgpa.gov/services/codes/index.php",
                 "where": "Harrisburg Bureau of Codes",
                 "how": "No public violation list found: ask the Bureau of Codes for "
                        "open violations or condemned properties, then paste"},
        "lis_pendens": {"url": "https://www.dauphincounty.gov/government/publicly-elected-"
                               "officials/prothonotary/searchable-civil-records",
                        "where": "Prothonotary civil records",
                        "how": SEARCH + " (moving to a new case system; some records "
                               "may be missing)"},
    },
    "Perry": {
        "seat": "New Bloomfield",
        "sheriff": {"url": "https://perryco.org/departments/sheriffs-office/terms-"
                           "conditions", "where": "Sheriff's terms of sale",
                    "how": "No online list found: call the Sheriff's Office "
                           "(717-582-2131) for the sale list, then paste"},
        "tax_sale": {"url": "https://perryco.org/departments/tax-claim",
                     "where": "Tax Claim", "how": "No list found online (the page looked "
                     "out of date): request the sale list, then paste"},
        "delinquent": {"url": "https://perryco.org/departments/tax-claim",
                       "where": "Tax Claim", "how": "No online lookup found: phone or "
                       "written request"},
        "probate": {"url": "https://perryco.org/departments/orphans-court",
                    "where": "Register & Recorder", "how": "No online estate search "
                    "found: in person"},
        "code": {"how": "No code enforcement page found for Newport or Marysville: ask the "
                        "borough office"},
        "lis_pendens": {"url": "https://perryco.org/Prothonotary", "where": "Prothonotary",
                        "how": "No online docket found: in person"},
    },
    "York": {
        "seat": "York",
        "sheriff": {"url": "https://yorkcountypa.gov/999/See-the-Sheriffs-Sale-Listings",
                    "where": "Sheriff's sale listings",
                    "how": "HTML listing with one poster per property: " + PASTE,
                    "note": "Online auction on RealAuction (york.pa.realforeclose.com)"},
        "tax_sale": {"how": "Official page not found by search: Tax Claim Bureau, 28 E "
                            "Market St, Room 105, York (717-771-9232). Ask for the sale "
                            "list, then paste"},
        "delinquent": {"how": "Not found by search: ask the Tax Claim Bureau"},
        "probate": {"url": "https://yorkcountypa.gov/932/Search-Estate-Records",
                    "where": "Search estate records", "how": SEARCH},
        "code": {"url": "https://www.yorkcity.org/decd/housing-services/blight/",
                 "where": "City of York blight",
                 "how": "No violation list published: ask Permits & Inspections for open "
                        "violations or blighted properties, then paste"},
        "lis_pendens": {"url": "https://prothysearchnew.yorkcountypa.gov",
                        "where": "Prothonotary search",
                        "how": SEARCH + " (by case number, name or address)"},
    },
    "Lancaster": {
        "seat": "Lancaster",
        "sheriff": {"url": "https://co.lancaster.pa.us/1292/REAL-ESTATE-UNIT",
                    "where": "Sheriff Real Estate Unit",
                    "how": "Sale schedule and listings online: " + PASTE,
                    "note": "Last Wednesday, every other month; ads in the Lancaster Law "
                            "Review and LNP"},
        "tax_sale": {"url": "https://lancastercountypa.gov/2694/Tax-Claim-Bureau",
                     "where": "Tax Claim Bureau",
                     "how": "Repository list is a PDF: " + PASTE,
                     "note": "Upset, continued and judicial sales run on GovDeals"},
        "delinquent": {"url": "https://lancasterpa.devnetwedge.com/",
                       "where": "Property tax inquiry", "how": SEARCH},
        "probate": {"url": "https://lancastercountypa.gov/897/Search-Probate-Records",
                    "where": "Search probate records",
                    "how": SEARCH + " (documents pay per page)"},
        "code": {"url": "https://www.cityoflancasterpa.gov/departments/department-of-"
                        "community-planning-economic-development/bureau-of-property-"
                        "maintenance-housing-inspections/",
                 "where": "City of Lancaster property maintenance",
                 "how": "No violation list published: ask the bureau for open "
                        "violations, then paste",
                 "note": "Manheim Township: no page found"},
        "lis_pendens": {"url": "https://co.lancaster.pa.us/m/faq?cat=18",
                        "where": "Prothonotary FAQ (links the civil records search)",
                        "how": SEARCH + " (cases since July 1987)"},
    },
    "Franklin": {
        "seat": "Chambersburg",
        "sheriff": {"url": "https://sheriffportal.franklincountypa.gov/Sheriff.SaleListing/"
                           "PropertySales", "where": "Sheriff sale listings",
                    "how": "HTML listing with one poster per property: " + PASTE,
                    "note": "Online sale through Bid4Assets"},
        "tax_sale": {"url": "https://franklincountypa.gov/tax-claim/",
                     "where": "Tax Claim", "how": "Sale list posted on the page (format not "
                     "confirmed) and advertised in the Public Opinion, Record Herald and "
                     "law journal: " + PASTE,
                     "note": "Upset sale in September, judicial sale 2 to 3 months later"},
        "delinquent": {"url": "https://franklincountypa.gov/tax-claim/",
                       "where": "Tax Claim", "how": "No online lookup found: payoff by "
                       "phone (717-261-3884)"},
        "probate": {"url": "https://franklincountypa.gov/departments/register-recorder/",
                    "where": "Register & Recorder",
                    "how": "Some estate papers on LANDEX (a paid subscription); older "
                           "indexes at the County Archives"},
        "code": {"url": "https://www.chambersburgpa.gov/government/landuse.html",
                 "where": "Chambersburg Land Use & Codes",
                 "how": "No violation list published: ask the codes office, then paste"},
        "lis_pendens": {"url": "https://franklincountypa.gov/departments/prothonotary/",
                        "where": "Prothonotary",
                        "how": "Online access appears to be INFOCON (fee-based, not "
                               "confirmed); otherwise in person"},
    },
}

ASSESSMENT = {  # where to read a property's annual tax (for the holding cost)
    "Cumberland": "https://www.cumberlandcountypa.gov/3517/Map-Services",
    "Dauphin": "https://dauphinpa.devnetwedge.com/",
    "Perry": "https://perryco.org/departments/tax-assessment/",
    "York": "https://assessmentpublic.yorkcountypa.gov/",
    "Lancaster": "https://lancasterpa.devnetwedge.com/",
    "Franklin": "https://franklincountypa.gov/tax-assessment/",
}
COUNTY_MILLAGE = {  # only rates seen on the county's own documents
    "Lancaster": {"mills": 3.201, "year": 2026,
                  "source": "https://www.lancastercountypa.gov/DocumentCenter/View/18652/"
                            "Resolution-No-79-of-2025"},
}
LOCAL_RTT = {  # (county, town): local share of realty transfer tax, % (municipal + school)
    ("Lancaster", "Lancaster"): {
        "pct": 1.0, "words": "City of Lancaster 0.5% + School District of Lancaster 0.5%",
        "source": "https://cityoflancasterpa.gov/wp-content/uploads/2024/10/PA-Tax-"
                  "Education-Home-Rule.pdf"},
}
COUNTY_RTT_NOTE = {
    "Cumberland": ("Cumberland County says the local 1% is split between the school district "
                   "and the municipality (cumberlandcountypa.gov/4872)."),
}


def local_rtt(address: str, county: str | None) -> dict | None:
    loc = locate(address)
    if not loc:
        return None
    hit = LOCAL_RTT.get((county or loc["county"], loc["town"]))
    return {**hit, "town": loc["town"]} if hit else None


def tax_help(county: str | None) -> str | None:
    if county not in ASSESSMENT:
        return None
    m = COUNTY_MILLAGE.get(county)
    return (f"Annual tax: look up the property on {ASSESSMENT[county]} and type it here"
            + (f". {county} County's own rate is {m['mills']:g} mills for {m['year']} "
               f"({m['source']}); school and municipal rates add to it" if m else "")
            + ".")

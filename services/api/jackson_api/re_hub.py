"""ADR-192: the Real Estate Lead Source Hub. One inbox for every list Steady and Akeem
bring in:
- MLS exports from Akeem's own licensed access;
- sheriff-sale, tax-sale, foreclosure / lis pendens, probate and code-violation lists;
- absentee owners and driving-for-dollars notes.

Each row is de-duplicated by address. A lead on several lists keeps every source, which
counts as stacked distress. Each lead runs through the analyzer when it has the numbers,
and gets a score and a rank; the top ten make the daily best-deals list.

Rule Zero:
- Every value comes from the pasted list or from Steady's own typing.
- ARV is only proposed from public sold comps (ADR-190), each with its link.
- Owner names are kept only as the list printed them.
- MLS data arrives only by Akeem's own export; public records only by the official pages
  the county guides point to. The one automatic read is the Deal Finder (ADR-221): the
  sheriff's public sale list in Dauphin, Cumberland, Franklin, York, Lancaster and
  Perry, at most once a day.

Nothing is called, mailed, bid or bought.
"""

import csv
import io
import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from . import flip, re_market
from .flip_leads import LEAD_KEY
from .flip_leads import parse as simple_parse
from .models import MemoryRecord

LIST_TYPES = {  # key: (label, distress points)
    "sheriff": ("Sheriff sale list", 15),
    "foreclosure": ("Foreclosure / lis pendens / pre-foreclosure", 15),
    "tax": ("Tax-delinquent / tax sale (Tax Claim Bureau)", 12),
    "probate": ("Probate / estate notice", 12),
    "code": ("Code violations / unsafe building", 10),
    "absentee": ("Absentee owner", 6),
    "d4d": ("Driving for dollars", 6),
    "mls": ("MLS export (Akeem's own access)", 4),
    "wholesalers": ("Wholesaler deal", 4),
    "seller_form": ("Seller form on our site (they asked us to contact them)", 15),
    # ADR-238: a PropStream or Propwire seller list. The list itself scores nothing; each
    # row's own flags below count, so a row that is vacant, absentee and in pre-foreclosure
    # is on three lists at once (stacked).
    "export": ("PropStream / Propwire list (each row's own flags count)", 0),
    "vacant": ("Vacant", 8),
    "high_equity": ("High equity (50%+ by the list's estimate)", 8),
    "free_clear": ("Free and clear (no open loans on the list)", 10),
    "liens": ("Liens / judgments", 6),
    "bankruptcy": ("Bankruptcy", 10),
    "divorce": ("Divorce", 10),
    "expired": ("Expired, failed or withdrawn listing", 8),
    "landlord": ("Tired landlord", 6),
    "long_owned": ("Owned 15+ years", 4),
}
SCORE_RULE = ("Score out of 100, Jackson's ranking rule, not a valuation: deal math up to "
              "50 (margin of ARV, price under the 70% max), distress up to 30 (each list "
              "the address is on; stacked lists add up), urgency up to 10 (sale date within "
              "30 or 60 days), data up to 10 (price, size and ARV known).")
MAX_ROWS = 2000

_SUFFIX = {"STREET": "ST", "AVENUE": "AVE", "ROAD": "RD", "DRIVE": "DR", "LANE": "LN",
           "PLACE": "PL", "BOULEVARD": "BLVD", "COURT": "CT", "TERRACE": "TER",
           "CIRCLE": "CIR", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "PIKE": "PIKE",
           "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}
_ENDS = {"ST", "AVE", "RD", "DR", "LN", "PL", "BLVD", "CT", "TER", "CIR", "PKWY", "HWY",
         "PIKE", "WAY", "ALY", "ROW", "SQ"}

COLS = {  # header words -> field
    "address": ("property address", "site address", "situs", "street address", "address",
                "location", "street"),
    "city": ("municipality", "city", "town", "township"),
    "zip": ("zip code", "zip", "postal"),
    "price": ("list price", "asking", "price", "opening bid", "upset price", "upset",
              "minimum bid"),
    "sqft": ("total livable area", "living area", "sqft", "sq ft", "square feet", "gla"),
    "beds": ("bedrooms", "beds", "br"),
    "baths": ("bathrooms", "baths", "ba"),
    "year_built": ("year built", "yr built", "built"),
    "owner": ("owner name", "owner", "defendant", "decedent", "estate of", "taxpayer"),
    "sale_date": ("sale date", "auction date", "sale"),
    "case": ("docket", "case number", "case no", "case", "writ"),
    "dom": ("days on market", "dom", "cdom"),
    "arv": ("arv", "after repair value"),
    "rehab": ("rehab", "repair estimate", "repairs"),
    "judgment": ("judgment amount", "judgment", "debt"),
    "county": ("county",),
    "notes": ("notes", "remarks", "comments", "violation", "description"),
}
_NUM = ("price", "sqft", "beds", "baths", "year_built", "dom", "arv", "rehab", "judgment")
SKIP = {  # a header with one of these words is never that field
    "address": ("mailing", "mail ", "owner", "email"),
    "city": ("mailing", "mail "), "zip": ("mailing", "mail "),
    "price": ("last sale", "prior sale", "loan"),
    "sqft": ("lot",),
    "baths": ("balance", "bank", "probate"), "beds": ("balance",),
    "owner": ("occupied", "occupancy", "type", "mailing", "phone", "email", "first name",
              "last name", "owner 2"),
    "sale_date": ("last sale", "prior sale", "recording", "listing"),
}

# ADR-238: what a PropStream or Propwire export adds. Neither company publishes its exact
# column names, so these are matched loosely (lowercase, punctuation as spaces).
EXTRA = {
    "est_value": ("estimated value", "est value", "avm"),
    "equity_pct": ("equity percent", "equity pct"),
    "est_equity": ("estimated equity", "est equity", "equity amount", "equity"),
    "open_loans": ("remaining balance of open loans", "open loans balance", "remaining balance",
                   "open mortgage balance", "mortgage balance", "loan balance"),
    "ltv": ("loan to value", "ltv"),
    "owner_occupied": ("owner occupied",),
    "mailing": ("mailing address", "mailing street", "mail address"),
    "last_sale_date": ("last sale recording date", "last sale date", "sale recording date"),
    "last_sale_amount": ("last sale amount", "last sale price"),
    "years_owned": ("years owned", "length of ownership", "ownership length"),
}
EXTRA_SKIP = {"est_equity": ("percent", "pct", "high"), "est_value": ("assessed", "tax"),
              "owner_occupied": ("non",)}
FLAGS = (  # tag, header words; a header counts for its first tag only
    ("foreclosure", ("pre foreclosure", "preforeclosure", "foreclosure", "lis pendens",
                     "notice of default", "default amount", "auction date")),
    ("tax", ("tax delinquent", "tax default", "delinquent tax", "tax lien")),
    ("probate", ("probate", "deceased", "inherited")),
    ("vacant", ("vacant",)),
    ("absentee", ("absentee", "out of state owner", "non owner occupied")),
    ("bankruptcy", ("bankruptcy",)),
    ("divorce", ("divorce",)),
    ("landlord", ("tired landlord",)),
    ("free_clear", ("free and clear", "free clear")),
    ("high_equity", ("high equity",)),
    ("code", ("code violation",)),
    ("liens", ("involuntary lien", "judgment lien", "liens", "lien")),
)
FALSE = ("", "no", "n", "false", "0", "none", "null", "n a", "na", "unknown")
EXPIRED = ("expired", "failed", "withdrawn", "cancel", "off market")
CONTACT = ("phone", "email", "wireless", "landline", "mobile", "cell")
LOW_EQUITY = 20  # percent: under this a cash offer rarely works (often a short sale)


def _h(h: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", h.lower().replace("%", " percent ")).split())


def _pick(head: list[str], words: tuple, skip: tuple = (), used=()) -> int | None:
    for w in words:  # longest phrases first; exact header beats a header that contains it
        for exact in (True, False):
            i = next((i for i, h in enumerate(head) if i not in used and
                      (h == w if exact else w in h) and not any(x in h for x in skip)), None)
            if i is not None:
                return i
    return None


def _yes(v: str) -> bool:
    return _h(v) not in FALSE


def norm_key(address: str) -> str:
    """'45 Pine Road, York, PA 17401' and '45 PINE RD YORK PA' match: the street part up to
    its suffix, plus the ZIP when there is one."""
    a = re.sub(r"[^A-Z0-9 ]", " ", (address or "").upper())
    words = [_SUFFIX.get(w, w) for w in a.split()]
    zips = [w for w in words if re.fullmatch(r"\d{5}", w) and w != (words[0] if words else "")]
    street = []
    for w in words:
        street.append(w)
        if w in _ENDS and len(street) > 1:
            break
    else:
        street = [w for w in words if w not in ("PA", "PENNSYLVANIA") and w not in zips]
    return " ".join(street) + (f"|{zips[-1]}" if zips else "")


def _same(k1: str, k2: str) -> bool:
    s1, _, z1 = k1.partition("|")
    s2, _, z2 = k2.partition("|")
    return s1 == s2 and (not z1 or not z2 or z1 == z2)


def _num(v) -> float | None:
    s = re.sub(r"[^\d.]", "", str(v or ""))
    try:
        return float(s) if s and s != "." else None
    except ValueError:
        return None


_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul",
                                       "aug", "sep", "oct", "nov", "dec"), 1)}


def parse_date(s: str) -> str | None:
    s = (s or "").strip()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    try:
        if m:
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
        if m:
            y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            return date(y, int(m[1]), int(m[2])).isoformat()
        m = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", s)
        if m and m[1].lower() in _MONTHS:
            return date(int(m[3]), _MONTHS[m[1].lower()], int(m[2])).isoformat()
    except ValueError:
        return None
    return None


def parse_rows(text: str) -> list[dict]:
    """A CSV or tab export with a header row (any of the COLS words), else the simple
    'address, $price' lines of ADR-189. Only what the list printed is kept."""
    text = (text or "").strip()
    if not text:
        return []
    first = text.splitlines()[0]
    delim = "\t" if first.count("\t") > first.count(",") else ","
    head = [_h(h) for h in next(csv.reader([first], delimiter=delim))]
    cols = {}
    for field, words in COLS.items():  # a column is used once
        i = _pick(head, words, SKIP.get(field, ()), cols.values())
        if i is not None:
            cols[field] = i
    names = [i for i, h in enumerate(head) if ("first name" in h or "last name" in h) and
             ("owner" in h or h in ("first name", "last name")) and "2" not in h]
    ext = {}
    for field, words in EXTRA.items():
        i = _pick(head, words, EXTRA_SKIP.get(field, ()), list(cols.values()) +
                  list(ext.values()))
        if i is not None:
            ext[field] = i
    mail_more = [i for i, h in enumerate(head) if h in ("mailing city", "mailing zip",
                                                        "mailing zip code", "mail city",
                                                        "mail zip")]
    flags = []
    for i, h in enumerate(head):
        tag = next((t for t, ws in FLAGS if any(f" {w} " in f" {h} " for w in ws)), None)
        if tag and not any(c in h for c in CONTACT + ("factor", "score")):
            flags.append((i, tag))
    mls_status = next((i for i, h in enumerate(head) if h in ("mls status", "listing status")),
                      None)
    if "address" not in cols:  # plain lines; a leading date is the sale date
        out = []
        for ln in text.splitlines():
            first, _, rest = ln.partition(",")
            if "\t" in ln and not rest:
                first, _, rest = ln.partition("\t")
            when = parse_date(first) if rest else None
            for r in simple_parse(rest if when else ln):
                row = {"address": r["address"]}
                if r["price"]:
                    row["price"] = r["price"]
                if when:
                    row["sale_date"] = when
                out.append(row)
        return out[:MAX_ROWS]
    out = []
    for row in csv.reader(io.StringIO("\n".join(text.splitlines()[1:])), delimiter=delim):
        def get(f, row=row):
            i = cols.get(f)
            return row[i].strip() if i is not None and i < len(row) else ""
        addr = get("address")
        if len(addr) < 5 or not any(ch.isdigit() for ch in addr):
            continue
        for extra in ("city", "zip"):
            if get(extra) and get(extra).lower() not in addr.lower():
                addr = f"{addr}, {get(extra)}"
        r = {"address": " ".join(addr.split())[:200]}
        for f in _NUM:
            n = _num(get(f))
            if n is not None:
                r[f] = round(n, 1) if f == "baths" else round(n)
        for f in ("owner", "case", "notes", "county"):
            if get(f):
                r[f] = " ".join(get(f).split())[:300]
        if get("sale_date"):
            r["sale_date"] = parse_date(get("sale_date"))
        if names:
            who = " ".join(row[i].strip() for i in names if i < len(row) and row[i].strip())
            if who:
                r["owner"] = " ".join(who.split())[:300]
        if ext or flags or mls_status is not None:
            _export_row(r, row, ext, flags, mls_status, mail_more)
        out.append(r)
        if len(out) >= MAX_ROWS:
            break
    return out


def _export_row(r: dict, row: list[str], extra: dict, flags: list, mls_status,
                mail_more: list[int]) -> None:
    """ADR-238: a seller list row's equity and its own flags (stacked lists)."""
    def get(i):
        return row[i].strip() if i is not None and i < len(row) else ""
    tags = {t for i, t in flags if _yes(get(i))}
    if mls_status is not None and any(w in get(mls_status).lower() for w in EXPIRED):
        tags.add("expired")
    for f in ("est_value", "est_equity", "open_loans", "last_sale_amount"):
        n = _num(get(extra.get(f)))
        if n is not None:
            r[f] = round(n)
    if get(extra.get("last_sale_date")):
        r["last_sale_date"] = parse_date(get(extra["last_sale_date"]))
    occ = get(extra.get("owner_occupied"))
    if occ:
        r["owner_occupied"] = _yes(occ)
        if not r["owner_occupied"]:
            tags.add("absentee")
    mail = get(extra.get("mailing"))
    if mail:  # mailed somewhere else: absentee. The mailing address itself isn't kept.
        m = norm_key(" ".join([mail] + [get(i) for i in mail_more]))
        if not _same(m, norm_key(r["address"])):
            tags.add("absentee")
    pct = _num(get(extra.get("equity_pct")))
    value = r.get("est_value")
    if pct is None and value and r.get("est_equity") is not None:
        pct = r["est_equity"] / value * 100
    if pct is None and value and r.get("open_loans") is not None:
        pct = (value - r["open_loans"]) / value * 100
    ltv = _num(get(extra.get("ltv")))
    if pct is None and ltv is not None:
        pct = 100 - ltv
    if pct is not None:
        r["equity_pct"] = round(max(-100.0, min(100.0, pct)))
        if r["equity_pct"] >= 50:
            tags.add("high_equity")
    if r.get("open_loans") == 0 and value:
        tags.add("free_clear")
    years = _num(get(extra.get("years_owned")))
    if years is None and r.get("last_sale_date"):
        years = (datetime.now(UTC).date() - date.fromisoformat(r["last_sale_date"])).days / 365
    if years is not None and years >= 15:
        tags.add("long_owned")
    if tags:
        r["flags"] = sorted(tags)


def contact_columns(text: str) -> list[str]:
    """Phone and email columns in a list (skip-traced exports have them). Jackson leaves
    them out: a number goes in only through Trace owner, with its Do-Not-Call check."""
    first = (text or "").strip().splitlines()[:1]
    if not first:
        return []
    delim = "\t" if first[0].count("\t") > first[0].count(",") else ","
    head = next(csv.reader(first, delimiter=delim))
    return [h.strip() for h in head if any(c in _h(h) for c in CONTACT)]


# --- storage: each lead is a MemoryRecord; edits supersede ---

def _rows(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{LEAD_KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _lead(r: MemoryRecord) -> dict:
    d = json.loads(r.content)
    d.setdefault("sources", [d["source"]] if d.get("source") else [])
    d["id"] = r.key.removeprefix(LEAD_KEY)
    d.setdefault("key", norm_key(d["address"]))
    d.setdefault("status", "new")
    return d


def has_export_list(db, tenant_id) -> bool:
    """True once any lead came in on a PropStream / Propwire list (ADR-238)."""
    return any("export" in _lead(r)["sources"] for r in _rows(db, tenant_id))


def _save(db, tenant_id, user_id, lead: dict, old: MemoryRecord | None = None) -> None:
    body = {k: v for k, v in lead.items() if k not in ("id", "score", "why", "market")}
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{LEAD_KEY}{lead['id']}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(body),
                        supersedes_id=old.id if old is not None else None))


def analyze_lead(ld: dict) -> dict | None:
    """The ADR-186 math when the lead has a price, an ARV and a rehab number."""
    price = ld.get("price")
    arv = ld.get("arv")
    rehab = ld.get("rehab")
    if not (price and arv and rehab is not None):
        return None
    try:
        a = flip.analyze(flip.clean({"address": ld["address"], "asking_price": price,
                                     "arv": arv, "rehab": rehab,
                                     "selling_pct": ld.get("selling_pct") or 8,
                                     "months": ld.get("months") or 6}))
    except flip.Refused:
        return None
    return {"profit": a["profit"], "margin_pct": a["margin_pct"], "mao_70": a["mao_70"],
            "mao_profit_first": a["mao_profit_first"], "roi_pct": a["roi_pct"],
            "verdict": a["verdict"], "flags": a["flags"][:4],
            "assumed": "selling 8% and 6 months unless set; other costs blank (flagged)"}


def score(ld: dict, today: date | None = None) -> tuple[int, list[str]]:
    today = today or datetime.now(UTC).date()
    why, pts = [], 0
    a = ld.get("analysis")
    if a:
        m = max(0.0, min(a["margin_pct"], 25.0))
        p = round(m * 2)  # 25% margin of ARV = 50
        if ld.get("price") and ld["price"] <= a["mao_70"]:
            p = min(50, p + 10)
            why.append("price at or under the 70% max")
        pts += p
        why.append(f"deal math {p}/50 (margin {a['margin_pct']}%)")
    else:
        why.append("deal math 0/50: needs price, ARV and rehab")
        if ld.get("est_value") and not ld.get("arv"):
            why.append(f"the list's est. value ${ld['est_value']:,} is an as-is guess, "
                       "not an ARV")
    d = sum(LIST_TYPES.get(s, ("", 0))[1] for s in set(ld.get("sources") or []))
    d = min(d, 30)
    pts += d
    if d:
        why.append(f"distress {d}/30 ({', '.join(sorted(set(ld['sources'])))})")
    hits = [s for s in set(ld.get("sources") or []) if LIST_TYPES.get(s, ("", 0))[1]]
    if len(hits) >= 3:
        why.append(f"stacked on {len(hits)} lists")
    eq = ld.get("equity_pct")
    if eq is not None and eq < LOW_EQUITY:  # ADR-238
        pts -= 10
        why.append(f"low equity (~{eq}% by the list's estimate): little room for a cash "
                   "offer, often a short sale (-10)")
    if ld.get("sale_date"):
        try:
            days = (date.fromisoformat(ld["sale_date"]) - today).days
        except ValueError:
            days = None
        if days is not None and 0 <= days <= 30:
            pts += 10
            why.append(f"sale in {days} day(s)")
        elif days is not None and 30 < days <= 60:
            pts += 5
            why.append(f"sale in {days} days")
    data = sum(3 for k in ("price", "sqft", "arv") if ld.get(k)) + (1 if ld.get("rehab") else 0)
    pts += data
    return max(0, min(pts, 100)), why


def import_rows(db, tenant_id, user_id, text: str, list_type: str,
                county: str | None = None) -> dict:
    if list_type not in LIST_TYPES:
        raise KeyError(list_type)
    rows = parse_rows(text)
    have = [(r, _lead(r)) for r in _rows(db, tenant_id)]
    added = merged = 0
    today = datetime.now(UTC).date().isoformat()
    for row in rows:
        tags = set(row.pop("flags", None) or [])
        k = norm_key(row["address"])
        hit = next(((r, ld) for r, ld in have if _same(ld["key"], k)), None)
        if hit:
            r, ld = hit
            new = {**ld, "sources": sorted(set(ld["sources"]) | {list_type} | tags),
                   "updated": today}
            for f, v in row.items():  # fill blanks only; what was there stays
                if f != "address" and v not in (None, "") and new.get(f) in (None, ""):
                    new[f] = v
            new["analysis"] = analyze_lead(new)
            _save(db, tenant_id, user_id, new, r)
            have = [(x, y) for x, y in have if x is not r]
            merged += 1
            continue
        ld = {**row, "id": uuid.uuid4().hex[:12], "key": k,
              "sources": sorted({list_type} | tags),
              "source": list_type, "added": today, "updated": today, "status": "new"}
        if county and not ld.get("county"):
            ld["county"] = county
        if not ld.get("county"):  # ADR-214: from the ZIP or town in the six-county table
            ld["county"] = re_market.county_from_address(ld["address"])
        ld["analysis"] = analyze_lead(ld)
        _save(db, tenant_id, user_id, ld)
        have.append((None, ld))
        added += 1
    db.flush()
    return {"read": len(rows), "added": added, "merged": merged,
            "contacts_left_out": contact_columns(text)}


def hub(db, tenant_id, today: date | None = None, sort: str = "score") -> dict:
    today = today or datetime.now(UTC).date()
    if sort not in re_market.SORTS:
        sort = "score"
    st = re_market.settings(db, tenant_id)
    leads = []
    for r in _rows(db, tenant_id):
        ld = _lead(r)
        ld["score"], ld["why"] = score(ld, today)
        ld["market"] = re_market.market_of(ld, st)
        leads.append(ld)
    live = [ld for ld in leads if ld["status"] != "dismissed"]
    live.sort(key=re_market.sort_key(sort))
    week = today + timedelta(days=7)
    sales = sorted((ld for ld in leads if ld.get("sale_date") and
                    today.isoformat() <= ld["sale_date"] <= week.isoformat()),
                   key=lambda x: x["sale_date"])
    counts = {k: sum(1 for ld in live if k in ld["sources"]) for k in LIST_TYPES}
    best = live[:10] if sort == "score" else sorted(live, key=re_market.sort_key("score"))[:10]
    return {"leads": live, "best": best, "sales_this_week": sales,
            "new_today": sum(1 for ld in live if ld.get("added") == today.isoformat()),
            "counts": counts, "total": len(live),
            "dismissed": len(leads) - len(live),
            "list_types": [{"key": k, "label": v[0]} for k, v in LIST_TYPES.items()],
            "score_rule": SCORE_RULE,
            "sort": sort, "sorts": [{"key": k, "label": v} for k, v in
                                    re_market.SORTS.items()],
            "market": {"counties": st["counties"], "default": st["default"],
                       "by_county": {c: sum(1 for ld in live if ld["market"]["county"] == c)
                                     for c in st["counties"]},
                       "outside": sum(1 for ld in live if ld["market"]["in_target"] is False),
                       "unplaced": sum(1 for ld in live if not ld["market"]["county"]),
                       "dist_rule": re_market.DIST_RULE, "band_rule": re_market.BAND_RULE,
                       "zip_medians": st["zip_medians"]},
            "rules": ["Plug in any list by paste or CSV upload. Duplicates merge by address.",
                      "A PropStream or Propwire seller list: each row's own flags "
                      "(pre-foreclosure, vacant, absentee, equity) count as lists, so "
                      "stacked rows rise. Phone and email columns are left out.",
                      "MLS rows only from Akeem's own export. The only automatic read "
                      "is the sheriff's public sale list (Deal Finder, ADR-221).",
                      "Owner names stay exactly as the list printed them. Nothing is "
                      "looked up about a person here (skip tracing is separate)."]}


def update(db, tenant_id, user_id, lead_id: str, raw: dict) -> dict:
    rows = [r for r in _rows(db, tenant_id) if r.key == f"{LEAD_KEY}{lead_id}"]
    if not rows:
        raise KeyError(lead_id)
    ld = _lead(rows[-1])
    if "status" in raw:
        if raw["status"] not in ("new", "watch", "dismissed", "deal"):
            raise flip.Refused("status: new, watch, dismissed or deal")
        ld["status"] = raw["status"]
    for f, hi in (("arv", 50_000_000), ("rehab", 10_000_000), ("price", 50_000_000),
                  ("sqft", 50_000)):
        if f in raw:
            v = flip._num(raw[f], f, 0, hi)
            ld[f] = round(v) if v is not None else None
            if f == "arv":
                ld["arv_is"] = "your estimate" if v is not None else None
            if f == "rehab":
                ld["rehab_is"] = "your number" if v is not None else None
    if "sqft" in raw and "rehab" not in raw and ld.get("sqft") and (
            ld.get("rehab") is None or str(ld.get("rehab_is") or "").startswith("ESTIMATE")):
        # the Home's Work it up: a typed size gives the same mid-scope rehab ESTIMATE the
        # daily run makes from a recorded size, so ARV + size is enough for a BUY or PASS
        from . import flip_research as fr

        ld["rehab"] = fr.rehab_range("mid", ld["sqft"])["base"]
        ld["rehab_is"] = "ESTIMATE: mid scope at $50/sqft on the size you typed"
        ld.pop("assumed_sqft", None)
    if "notes" in raw:
        ld["notes"] = " ".join(str(raw["notes"] or "").split())[:300]
    ld["analysis"] = analyze_lead(ld)
    ld["updated"] = datetime.now(UTC).date().isoformat()
    _save(db, tenant_id, user_id, ld, rows[-1])
    db.flush()
    return ld


def assumed_sqft(comps: list[dict]) -> int | None:
    """ADR-231: the median living area of at least 3 sold comps that record one, rounded to
    50 sqft; None when there aren't 3. Used only when the house's own size isn't on record,
    and always labelled as an assumption."""
    import statistics

    sizes = [c["sqft"] for c in comps if isinstance(c.get("sqft"), (int, float))
             and c["sqft"] > 0]
    return int(round(statistics.median(sizes) / 50) * 50) if len(sizes) >= 3 else None


def research(db, tenant_id, user_id, limit: int = 20, client=None) -> dict:
    """Propose ARV and a mid-scope rehab for leads with no ARV: public sold comps in
    Philadelphia (ADR-190), York and Adams (ADR-225); RentCast elsewhere when connected
    (ADR-226), inside its monthly limit. ADR-227: a settings or service problem stops the
    run and leaves the lead to retry; "stopped" says why."""
    from . import county_comps, rentcast_comps
    from . import flip_research as fr

    done = found = 0
    stop = None
    today = datetime.now(UTC).date().isoformat()
    # ADR-227: soonest sale first (sales that already happened last), so the leads that
    # matter this week get comps before the month's lookups run out
    rows = sorted(_rows(db, tenant_id), key=lambda r: (
        lambda d: (0, d) if d and d >= today else (1, d or "9999"))(
            json.loads(r.content).get("sale_date")))
    for r in rows:
        if done >= limit or stop:
            break
        ld = _lead(r)
        failed_before = str(ld.get("research_note") or "").startswith("RentCast didn't answer")
        if ld.get("arv") or ld["status"] == "dismissed" or (
                ld.get("researched") and not failed_before):  # ADR-227: retry those
            continue
        try:
            county = fr.county_for(ld["address"], ld.get("county") or None)
        except ValueError:
            county = None
        paid_on = rentcast_comps.status()["mode"] == "ready"  # ADR-226
        if not (fr.in_philadelphia(ld["address"]) or county in county_comps.SOURCES
                or paid_on):
            continue
        done += 1
        c = fr.free_comps(ld["address"], ld.get("sqft"), county, client,
                          paid=lambda: rentcast_comps.take(db, tenant_id))
        err = c.get("error")
        if c.get("paid"):
            rentcast_comps.note_result(db, tenant_id, err)
        if err and err.get("retry"):
            # ADR-227: a wrong key, a plan problem, a busy or broken service isn't this lead's
            # fault: leave it unresearched so the next run tries again, and stop this run so
            # one bad setting doesn't spend the month's lookups
            ld["research_note"] = err["line"]
            _save(db, tenant_id, user_id, ld, r)
            stop = err
            break
        sqft = ld.get("sqft") or c.get("sqft")
        assumed = None
        if not sqft and c.get("basis") != "sale_price":
            # ADR-231: the county has the comps' living area but not this house's: size it
            # like them (their median), say so on every number, and cap the confidence low
            assumed = assumed_sqft(c["comps"])
        rng = fr.comps_range(c, sqft or assumed)
        ld["researched"] = datetime.now(UTC).date().isoformat()
        n = len(c["comps"])
        ld["research_note"] = c["note"] or (
            f"{n} sold comp(s) found" if rng else
            "no sold homes nearby in the county records" if not n else
            f"{n} sold comp(s) nearby, but this house's living area (sqft) isn't in the "
            "county record, so Jackson can't size the ARV; type the sqft")
        ld["arv_basis"] = c.get("basis") or ("assumed_size" if assumed and rng else None)
        ld["assumed_sqft"] = assumed if rng else None
        ld["comps"] = [{**x, "source": c.get("source")} for x in c["comps"][:8]]
        ld["comps_source"] = c.get("source")
        if c.get("estimate"):  # ADR-227: RentCast's as-is value for the subject, labelled
            ld["market_value"] = {**c["estimate"], "source": c.get("source"),
                                  "date": ld["researched"]}
        if rng:
            found += 1
            ld.update(arv=rng["base"], arv_range=[rng["low"], rng["high"]],
                      arv_is=(f"ESTIMATE from {rng['from']} nearby listings (RentCast, "
                              "asking prices)" if c.get("paid") else
                              f"ESTIMATE from {rng['from']} public sold comps")
                      + (f" ({rng['basis']})" if rng.get("basis") else "")
                      + (f", assuming this house is about {assumed:,} sqft like them (its "
                         "size isn't in the county record)" if assumed else ""))
            if sqft:
                ld["sqft"] = round(sqft)
            if ld.get("rehab") is None and (sqft or assumed):
                ld["rehab"] = fr.rehab_range("mid", sqft or assumed)["base"]
                ld["rehab_is"] = ("ESTIMATE: mid scope at $50/sqft" + (
                    f" on an assumed {assumed:,} sqft" if assumed else ""))
        ld["analysis"] = analyze_lead(ld)
        _save(db, tenant_id, user_id, ld, r)
    db.flush()
    return {"looked_up": done, "arv_found": found} | (
        {"stopped": stop["line"]} if stop else {})


def to_record(db, tenant_id, user_id, lead_id: str) -> dict:
    """ADR-221: open a lead's property record (ADR-206), where comps, ARV and rehab are
    worked and the deal goes to the Deal Desk and, on Steady's tap, the investor portal.
    The lead keeps a link to the record and is marked as a deal. Opening it twice returns
    the same record."""
    from . import flip_research, re_intake  # re_intake imports this module

    rows = [r for r in _rows(db, tenant_id) if r.key == f"{LEAD_KEY}{lead_id}"]
    if not rows:
        raise KeyError(lead_id)
    ld = _lead(rows[-1])
    raw = {"address": ld["address"], "source": "lead_hub",
           "county": ld.get("county") if ld.get("county") in flip_research.PA_COUNTIES
           else None,
           **{k: ld[k] for k in ("sqft", "beds", "baths", "year_built", "arv", "rehab")
              if ld.get(k) not in (None, "")}}
    if ld.get("price"):
        raw["asking_price"] = ld["price"]
    raw["facts_src"] = {"arv": ld.get("arv_is"), "rehab": ld.get("rehab_is"),
                        "asking_price": "the lead list" if ld.get("price") else None}
    note = "; ".join(x for x in (
        ld.get("notes"), f"case {ld['case']}" if ld.get("case") else "",
        f"sale {ld['sale_date']}" if ld.get("sale_date") else "",
        f"judgment ${ld['judgment']:,}" if ld.get("judgment") else "") if x)
    if note:
        raw["note"] = f"From the Lead Hub ({', '.join(ld['sources'])}): {note}"
    rec = re_intake.intake(db, tenant_id, user_id, raw)[0]
    _save(db, tenant_id, user_id, {**ld, "status": "deal", "prop_id": rec["id"],
                                   "updated": datetime.now(UTC).date().isoformat()},
          rows[-1])
    db.flush()
    return rec

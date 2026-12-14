"""ADR-221: the Deal Finder. Jackson reads the county sheriff's public sale list itself
and puts every upcoming property in the Lead Hub, so Steady stops copying lists by hand.

Where it reads (each is a CountySuite Sheriff page made by Teleosoft, the same software in
every county; Dauphin, Cumberland and Franklin checked by hand Dec 11, 2026, ADR-221; York,
Lancaster and Perry Dec 13-14, 2026, ADR-234, same table: case, parties, attorney, address,
judgment, status, handbill):
- Dauphin:    https://sheriffportal.dauphinc.org/SaleListing/
- Cumberland: https://sheriff.cumberlandcountypa.gov/Sheriff.SaleListing/
- Franklin:   https://sheriffportal.franklincountypa.gov/Sheriff.SaleListing/
- York:       https://attorneyportal.yorkcountypa.gov/Sheriff.SaleListing/
- Lancaster:  https://portal.lancaster.pa.countysuite-azuregov.us/sheriff.salelisting/
- Perry:      https://portal.perry.pa.countysuite-azuregov.us/sheriff.salelisting/
Any other county (Adams sells on an auction site) stays paste-only, and the finder says so
instead of guessing.

How it reads:
- One page per county (the sale list page, which names every sale date), then one list per
  upcoming sale date, at most SALES_AHEAD dates. That's at most 3 requests per county.
- Automatically at most once a day, and only when Steady turns "find automatically" on.
  The button reads now.
- Only what the page prints: case number, the parties as printed, the address, the UPI
  parcel number, the judgment amount, the sale date, the status and the handbill link.
  Nothing is guessed. A page that doesn't answer is reported as not answering.
- Active and postponed sales become leads (list type "sheriff"). Cancelled, stayed and sold
  ones are counted, not added; one that is already a lead is named so he can drop it.

Nothing is called, mailed, bid or bought. Global Stop stops it.
"""

from __future__ import annotations

import csv
import html as htmllib
import io
import json
import os
import re
from datetime import UTC, date, datetime

import httpx
from sqlalchemy import select

from . import flip, re_hub, re_market
from .models import MemoryRecord, Tenant

SETTINGS_KEY = "re:finder:settings"
RUN_KEY = "re:find:"
SALES_AHEAD = 2
TIMEOUT = 20
UA = "Jackson deal finder (reads the public sheriff sale list, at most once a day)"
FEEDS = {  # county: the CountySuite Sheriff root (see the module notes for when checked)
    "Dauphin": "https://sheriffportal.dauphinc.org/SaleListing/",
    "Cumberland": "https://sheriff.cumberlandcountypa.gov/Sheriff.SaleListing/",
    "Franklin": "https://sheriffportal.franklincountypa.gov/Sheriff.SaleListing/",
    "York": "https://attorneyportal.yorkcountypa.gov/Sheriff.SaleListing/",  # ADR-234
    "Lancaster": "https://portal.lancaster.pa.countysuite-azuregov.us/sheriff.salelisting/",
    "Perry": "https://portal.perry.pa.countysuite-azuregov.us/sheriff.salelisting/",
}
NO_FEED = {
    "Adams": "Adams sells its sheriff sales on an online auction site, not a list Jackson "
             "can read. Paste or upload the list in the Lead Hub.",
}
KEEP = ("active", "postponed")
RULE = ("Reads only the sheriff's public sale list, at most once a day when automatic is on. "
        "Every lead keeps the case number, the handbill link and the page it came from. "
        "Nothing is guessed, called, mailed, bid or bought.")


class Stopped(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


# --- reading the page: only what it prints ---

_TAG = re.compile(r"<[^>]+>")


def _text(cell: str) -> list[str]:
    """A cell's lines, split at <br>, tags dropped, entities decoded, spaces squeezed."""
    parts = re.split(r"<br\s*/?>", cell, flags=re.I)
    out = [" ".join(htmllib.unescape(_TAG.sub(" ", p)).split()) for p in parts]
    return [p for p in out if p]


def parse_sales(page: str) -> list[dict]:
    """The sale dates in the page's 'Choose sheriff sale date' list."""
    m = re.search(r'<select[^>]*id="SaleId"[^>]*>(.*?)</select>', page or "", re.S | re.I)
    if not m:
        return []
    out = []
    for sid, label in re.findall(r'<option[^>]*value="(\d+)"[^>]*>([^<]*)</option>',
                                 m[1], re.I):
        when = re_hub.parse_date(htmllib.unescape(label))
        if when:
            out.append({"id": sid, "date": when, "label": " ".join(label.split())})
    return out


def parse_listing(page: str, root: str) -> list[dict]:
    """The rows of one sale's table. A row the page didn't fill in is skipped, not guessed."""
    host = re.match(r"https?://[^/]+", root)[0]
    out = []
    for body in re.findall(r"<tr[^>]*>(.*?)</tr>", page or "", re.S | re.I):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", body, re.S | re.I)
        if len(cells) < 6:
            continue  # header or an odd row
        case, parties, _attorney, addr, judgment, status = (_text(c) for c in cells[:6])
        if not addr or not any(ch.isdigit() for ch in addr[0]):
            continue
        street = addr[0]
        town = next((x for x in addr[1:] if re.search(r",\s*[A-Z]{2}\s+\d{5}", x)), "")
        upi = next((x.split(":", 1)[1].strip() for x in addr if x.upper().startswith(
            ("UPI", "PARCEL", "PIN")) and ":" in x), "")
        muni = next((x for x in addr[1:] if x != town and ":" not in x), "")
        vs = [p for p in parties if p.lower() not in ("vs.", "vs", "v.")]
        amount = re.sub(r"[^\d.]", "", judgment[0]) if judgment else ""
        link = re.search(r'href="([^"]*Poster/\d+)"', body)
        state = (status[0] if status else "").strip()
        out.append({
            "case": case[0] if case else "",
            "plaintiff": vs[0] if vs else "",
            "defendant": " ".join(vs[1:]) if len(vs) > 1 else "",
            "address": f"{street}, {town}" if town else street,
            "municipality": muni, "upi": upi,
            "judgment": float(amount) if amount.replace(".", "", 1).isdigit() else None,
            "status": state.lower(),
            "status_note": " ".join(status[1:]).strip("() ") if len(status) > 1 else "",
            "handbill": (host + link[1]) if link and link[1].startswith("/") else
                        (link[1] if link else ""),
        })
    return out


def _client():
    return httpx.Client(headers={"User-Agent": UA}, timeout=TIMEOUT, follow_redirects=True)


def fetch(county: str, today: date, client=None) -> dict:
    """One county: its upcoming sale dates and each one's rows, or what went wrong."""
    root = FEEDS[county]
    own = client is None
    client = client or _client()
    res = {"county": county, "source": root, "sales": [], "error": None}
    try:
        page = client.get(root + "PropertySales")
        page.raise_for_status()
        sales = [s for s in parse_sales(page.text) if s["date"] >= today.isoformat()]
        sales.sort(key=lambda s: s["date"])
        for s in sales[:SALES_AHEAD]:
            r = client.get(root + "PropertySales/SaleListingDetails", params={
                "activeOnly": "false", "crierSort": "false", "id": s["id"],
                "searchAllSales": "false", "searchText": ""})
            r.raise_for_status()
            res["sales"].append({**s, "rows": parse_listing(r.text, root)})
        if not sales:
            res["error"] = "the page lists no upcoming sale date"
    except httpx.HTTPStatusError as e:
        res["error"] = f"the county site answered {e.response.status_code}"
    except httpx.HTTPError as e:
        res["error"] = f"the county site didn't answer ({type(e).__name__})"
    finally:
        if own:
            client.close()
    return res


def to_csv(county: str, sale: dict, rows: list[dict]) -> str:
    """Lead Hub text in the columns re_hub.parse_rows reads."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Property Address", "Owner", "Sale Date", "Case", "Judgment", "County",
                "Notes"])
    for r in rows:
        when = sale["date"]  # a postponed sale moves to the date the page prints with it
        moved = re_hub.parse_date(r["status_note"]) if r["status"] == "postponed" else None
        if moved and moved > when:
            when = moved
        bits = [f"Sheriff sale {sale['date']}, {r['status']}"
                + (f" ({r['status_note']})" if r["status_note"] else ""),
                f"UPI {r['upi']}" if r["upi"] else "",
                r["municipality"], r["handbill"],
                f"Plaintiff: {r['plaintiff']}" if r["plaintiff"] else ""]
        w.writerow([r["address"], r["defendant"], when, r["case"],
                    "" if r["judgment"] is None else r["judgment"], county,
                    ". ".join(b for b in bits if b)])
    return buf.getvalue()


# --- settings and run records ---

def _rows(db, tenant_id, prefix: str):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{prefix}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _put(db, tenant_id, user_id, key: str, body: dict, old=None) -> None:
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=key, impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body),
                        supersedes_id=old.id if old is not None else None))


def settings(db, tenant_id) -> dict:
    r = next(iter(_rows(db, tenant_id, SETTINGS_KEY)), None)
    s = json.loads(r.content) if r is not None else {}
    # ADR-223: on in the deployed app unless Steady turned it off (it only reads public sale
    # lists). The Dockerfile sets DEAL_FINDER_AUTO=1; tests and local runs stay off, so
    # nothing calls a county site there.
    return {"auto": bool(s.get("auto", os.environ.get("DEAL_FINDER_AUTO", "0") == "1"))}


def save_settings(db, tenant_id, user_id, raw: dict) -> dict:
    if not isinstance(raw.get("auto"), bool):
        raise flip.Refused("auto: true or false")
    old = next(iter(_rows(db, tenant_id, SETTINGS_KEY)), None)
    _put(db, tenant_id, user_id, SETTINGS_KEY, {"auto": raw["auto"]}, old)
    db.flush()
    return settings(db, tenant_id)


def runs(db, tenant_id, n: int = 7) -> list[dict]:
    out = [json.loads(r.content) for r in _rows(db, tenant_id, RUN_KEY)]
    return sorted(out, key=lambda x: x["at"], reverse=True)[:n]


def ran_today(db, tenant_id, today: date | None = None) -> bool:
    today = today or _now().date()
    return any(r["date"] == today.isoformat() for r in runs(db, tenant_id))


def feeds(db, tenant_id) -> list[dict]:
    """Each target county and whether Jackson can read its list."""
    out = []
    for c in re_market.settings(db, tenant_id)["counties"]:
        if c in FEEDS:
            out.append({"county": c, "reads": True, "source": FEEDS[c]})
        else:
            out.append({"county": c, "reads": False, "source": None,
                        "why": NO_FEED.get(c, "No sheriff sale list Jackson can read for "
                                           "this county yet. Paste it in the Lead Hub.")})
    return out


def run(db, tenant_id, user_id, today: date | None = None, client=None,
        trigger: str = "button") -> dict:
    """Read each readable target county's upcoming sales into the Lead Hub."""
    today = today or _now().date()
    t = db.get(Tenant, tenant_id)
    if t is not None and t.stopped_at:
        raise Stopped("Global Stop is on: the deal finder doesn't run until you turn it off")
    leads = re_hub.hub(db, tenant_id, today)["leads"]
    counties = []
    for f in feeds(db, tenant_id):
        if not f["reads"]:
            counties.append({"county": f["county"], "read": False, "why": f["why"]})
            continue
        got = fetch(f["county"], today, client)
        one = {"county": f["county"], "read": got["error"] is None, "source": got["source"],
               "error": got["error"], "sales": [], "added": 0, "merged": 0,
               "skipped": 0, "now_off": []}
        for s in got["sales"]:
            keep = [r for r in s["rows"] if (r["status"].split() or [""])[0] in KEEP]
            off = [r for r in s["rows"] if (r["status"].split() or [""])[0] not in KEEP]
            out = re_hub.import_rows(db, tenant_id, user_id, to_csv(f["county"], s, keep),
                                     "sheriff", f["county"]) if keep else \
                {"added": 0, "merged": 0}
            one["added"] += out["added"]
            one["merged"] += out["merged"]
            one["skipped"] += len(off)
            for r in off:  # a sale that's off and is already a lead: name it
                k = re_hub.norm_key(r["address"])
                ld = next((x for x in leads if re_hub._same(
                    x.get("key") or re_hub.norm_key(x["address"]), k)), None)
                if ld:
                    one["now_off"].append({"lead_id": ld["id"], "address": ld["address"],
                                           "status": r["status"]})
            one["sales"].append({"date": s["date"], "listed": len(s["rows"]),
                                 "kept": len(keep)})
        counties.append(one)
    added = sum(c.get("added", 0) for c in counties)
    rec = {"date": today.isoformat(), "at": _now().isoformat(timespec="seconds"),
           "trigger": trigger, "counties": counties, "added": added,
           "merged": sum(c.get("merged", 0) for c in counties),
           "line": _line(counties, added)}
    key = f"{RUN_KEY}{today.isoformat()}"
    old = next((r for r in _rows(db, tenant_id, RUN_KEY) if r.key == key), None)
    _put(db, tenant_id, user_id, key, rec, old)
    db.flush()
    return rec


def _line(counties: list[dict], added: int) -> str:
    read = [c for c in counties if c.get("read")]
    bad = [c for c in counties if c.get("error")]
    s = (f"{added} new sheriff-sale lead(s) from {', '.join(c['county'] for c in read)}"
         if read else "No county list was read")
    if bad:
        s += "; " + "; ".join(f"{c['county']}: {c['error']}" for c in bad)
    return s


def board(db, tenant_id, today: date | None = None) -> dict:
    return {"settings": settings(db, tenant_id), "feeds": feeds(db, tenant_id),
            "runs": runs(db, tenant_id), "ran_today": ran_today(db, tenant_id, today),
            "rule": RULE}

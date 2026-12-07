"""ADR-189: where Akeem finds Pennsylvania flip leads. Public sources only, each with the
exact next step, plus a lead inbox he pastes addresses into (an MLS export, a sheriff or
tax-sale list, his driving-for-dollars notes).

Research only. Jackson never calls, texts, mails or visits anyone, never bids, and never
buys a list. Every fact below was checked against the public source named with it
(December 2026); rules change, so the source link is shown next to each.
"""

import csv
import io
import json
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from .models import MemoryRecord

DONE_KEY = "flip:source_done:"
LEAD_KEY = "flip:lead:"

SOURCES = [
    {"key": "mls", "title": "MLS: stale, as-is and expired listings",
     "who": "Akeem (licensed agent)",
     "where": "His MLS (Bright MLS in most of central and eastern PA; West Penn Multi-List "
              "around Pittsburgh)",
     "steps": ["Save a search: single-family, 60+ days on market, remarks containing "
               "'as-is', 'cash only', 'investor', 'estate', 'TLC' or 'handyman'.",
               "Save a second search: expired or withdrawn in the last 90 days.",
               "Export both as CSV (address and list price columns) and paste them into "
               "the lead inbox below."],
     "cadence": "weekly",
     "note": "MLS data stays inside the team: follow the MLS's own rules on exports.",
     "links": []},
    {"key": "sheriff", "title": "Sheriff sales (mortgage foreclosure and tax)",
     "who": "Steady or Akeem",
     "where": "Each county sheriff's sale list. Philadelphia: phillysheriff.com, sales on "
              "Bid4Assets.com/Philadelphia (mortgage foreclosure sale the first Tuesday of "
              "the month; tax sales several times a month). Allegheny: "
              "sheriffalleghenycounty.com and the WPRDC 'Current Bid List'.",
     "steps": ["Pick 2 or 3 target counties.",
               "Download this month's list and paste the addresses into the lead inbox.",
               "Drive by the ones that fit; many sales are postponed or bought back, so "
               "check the postponement list the week of the sale."],
     "cadence": "monthly",
     "note": "Sheriff sales are as-is, no inspection, cash with a deposit (Philadelphia: "
             "$10,000 for mortgage foreclosure, $1,500 for tax sales, plus a buyer's "
             "premium). Allegheny bidders register at least 7 days before. Get a title "
             "search before bidding. Bidding needs Steady's yes and her money: Jackson "
             "never bids.",
     "links": ["https://phillysheriff.com/frequently-asked-questions-about-online-"
               "sheriff-sales/",
               "https://catalog.data.gov/dataset/allegheny-county-sheriff-sales"]},
    {"key": "tax", "title": "County Tax Claim Bureau: upset, judicial and repository lists",
     "who": "Steady",
     "where": "The target county's Tax Claim Bureau website (outside Philadelphia), under "
              "the Real Estate Tax Sale Law (Act 542 of 1947). Many counties post a "
              "repository list of unsold properties (for example Berks and Adams).",
     "steps": ["Download the county's upset sale list (properties behind on taxes) and its "
               "repository list.",
               "Paste the addresses into the lead inbox.",
               "To bid at an upset or judicial sale, register at the bureau at least 10 "
               "days before the sale."],
     "cadence": "when the county posts (upset sales are often in the fall)",
     "note": "Repository properties can be bought by bid without a new public sale, at the "
             "county's minimum bid. Owners who are behind on taxes, and bidders who owe PA "
             "property taxes, can't buy. Check each county's own rules.",
     "links": ["https://www.berkspa.gov/Departments/Tax-Claim-Bureau/Repository-List",
               "https://delcopa.gov/Treasurer/judicialsales/RepositoryInstructions2025.pdf"]},
    {"key": "probate", "title": "Probate: estate notices",
     "who": "Steady",
     "where": "The county legal journal and a local newspaper. PA law has the estate's "
              "personal representative advertise once a week for 3 weeks after the "
              "Register of Wills grants letters (for example the Pittsburgh Legal Journal "
              "in Allegheny, The Legal Intelligencer in Philadelphia).",
     "steps": ["Read the target county's estate notices each week.",
               "Note the estate's attorney or personal representative named in the notice.",
               "Look the decedent's property up in the county's property search, then "
               "paste the address into the lead inbox."],
     "cadence": "weekly",
     "note": "Families are grieving: write to the personal representative or the estate's "
             "attorney, never pressure anyone, and take no for an answer.",
     "links": ["https://panewsmedia.org/legal-hotline-estate-notices/"]},
    {"key": "code", "title": "Code-violation and unsafe-building lists",
     "who": "Steady",
     "where": "Philadelphia: L&I Code Violations on OpenDataPhilly (CSV), plus Unsafe and "
              "Imminently Dangerous buildings. Pittsburgh: PLI/DOMI/ES Violations Report "
              "on WPRDC. Elsewhere: a Pennsylvania Right-to-Know request to the "
              "municipality's open records officer for open property-maintenance "
              "violations and condemned properties.",
     "steps": ["Download the CSV and keep open violations on residential properties.",
               "Paste the addresses into the lead inbox.",
               "For other towns, send the Right-to-Know request (the agency answers within "
               "5 business days or says why it needs more time)."],
     "cadence": "monthly",
     "note": "A violation is a sign, not proof the owner wants to sell.",
     "links": ["https://opendataphilly.org/datasets/licenses-and-inspections-code-"
               "violations/",
               "https://catalog.data.gov/dataset/pittsburgh-pli-violations-report"]},
    {"key": "d4d", "title": "Driving for dollars",
     "who": "Akeem or Steady",
     "where": "Target neighborhoods, from public roads",
     "steps": ["Drive a one-hour route each week.",
               "Note vacant signs: boarded windows, overgrown yard, piled-up mail, tarp "
               "on the roof, notices on the door. Take a photo from the street.",
               "Look the owner up in the county's property search and paste the address "
               "into the lead inbox."],
     "cadence": "weekly",
     "note": "Stay on public property: no trespassing, no knocking on vacant houses.",
     "links": []},
    {"key": "wholesalers", "title": "Wholesalers",
     "who": "Akeem",
     "where": "Local wholesalers' buyer lists (meet them at local real estate investor "
              "meetups)",
     "steps": ["Get on 3 to 5 local buyer lists.",
               "For each deal they send, ask for their PA real estate license number and "
               "check it on PALS (pals.pa.gov).",
               "Run the numbers yourself in the analyzer: never use their ARV or rehab "
               "number as-is."],
     "cadence": "ongoing",
     "note": "Since January 4, 2025, Pennsylvania's Act 52 of 2024 requires residential "
             "wholesalers to hold a real estate license and to disclose the wholesale "
             "nature of the deal to sellers.",
     "links": ["https://www.parealtors.org/?p=17330"]},
]
RULES = ["Public sources only. Jackson never buys a list or skip-traces (BatchData stays "
         "MOCK).",
         "Jackson never calls, texts, mails, visits or bids. If you call owners, check the "
         "Do Not Call registry first.",
         "A lead is an address and what you know. The numbers come later, from your own "
         "estimates in the analyzer."]


def _active(db, tenant_id, prefix):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{prefix}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def checklist(db, tenant_id) -> dict:
    done = {}
    for r in _active(db, tenant_id, DONE_KEY):
        done[r.key.removeprefix(DONE_KEY)] = json.loads(r.content)
    return {"sources": [{**s, "last_done": (done.get(s["key"]) or {}).get("at"),
                         "last_note": (done.get(s["key"]) or {}).get("note")}
                        for s in SOURCES],
            "rules": RULES}


def mark_done(db, tenant_id, user_id, key: str, note: str = "") -> dict:
    if key not in {s["key"] for s in SOURCES}:
        raise KeyError(key)
    for r in _active(db, tenant_id, f"{DONE_KEY}{key}"):
        r.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{DONE_KEY}{key}", impact="low", source_type="owner",
                        created_by_user=user_id,
                        content=json.dumps({"at": datetime.now(UTC).isoformat(
                            timespec="seconds"), "note": " ".join(note.split())[:300]})))
    db.flush()
    return checklist(db, tenant_id)


_PRICE = re.compile(r"^\$?\s*\d[\d,]*(\.\d+)?$")
# a trailing price: "$" or thousands commas or 6+ digits, so "PA 17401" stays in the address
_TAIL = re.compile(r"[,;]?\s*(\$\s*\d[\d,]*|\d{1,3}(?:,\d{3})+|\d{6,})\s*$")


def parse(text: str) -> list[dict]:
    """Rows of 'address, price' or a CSV with Address and Price columns. Nothing else is
    read or guessed: a row without a recognisable address is skipped."""
    text = (text or "").strip()
    if not text:
        return []
    lines = text.splitlines()
    out = []
    head = [h.strip().lower() for h in next(csv.reader([lines[0]]))]
    a_col = next((i for i, h in enumerate(head) if "address" in h), None)
    if a_col is not None:
        p_col = next((i for i, h in enumerate(head) if "price" in h), None)
        city = next((i for i, h in enumerate(head) if h in ("city", "municipality")), None)
        for row in csv.reader(io.StringIO("\n".join(lines[1:]))):
            if len(row) <= a_col or not row[a_col].strip():
                continue
            addr = row[a_col].strip()
            if city is not None and len(row) > city and row[city].strip():
                addr = f"{addr}, {row[city].strip()}"
            price = row[p_col].strip() if p_col is not None and len(row) > p_col else ""
            out.append({"address": addr, "price": price if _PRICE.match(price) else ""})
    else:
        for ln in lines:
            ln = ln.strip()
            if not ln:
                continue
            if "\t" in ln:  # a spreadsheet row: the last cell is the price if it's a number
                cells = [c.strip() for c in ln.split("\t") if c.strip()]
                price = cells[-1] if len(cells) > 1 and _PRICE.match(cells[-1]) else ""
                addr = ", ".join(cells[:-1] if price else cells)
            else:  # "address, $price": a ZIP code is never read as a price
                m = _TAIL.search(ln)
                price, addr = (m.group(1), ln[:m.start()]) if m else ("", ln)
            out.append({"address": addr.strip(" ,"), "price": price})
    clean = []
    for r in out:
        addr = " ".join(r["address"].split())[:200]
        if len(addr) >= 5 and any(ch.isdigit() for ch in addr):
            p = r["price"].replace("$", "").replace(",", "").replace(" ", "").strip()
            clean.append({"address": addr, "price": round(float(p)) if p else None})
    return clean[:500]


def leads(db, tenant_id) -> list[dict]:
    return [{"id": r.key.removeprefix(LEAD_KEY), **json.loads(r.content)}
            for r in _active(db, tenant_id, LEAD_KEY)]


def add_leads(db, tenant_id, user_id, text: str, source: str) -> dict:
    if source not in {s["key"] for s in SOURCES}:
        raise KeyError(source)
    have = {ld["address"].lower() for ld in leads(db, tenant_id)}
    added = 0
    rows = parse(text)
    for r in rows:
        if r["address"].lower() in have:
            continue
        have.add(r["address"].lower())
        db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                            key=f"{LEAD_KEY}{uuid.uuid4().hex[:12]}", impact="low",
                            source_type="owner", created_by_user=user_id,
                            content=json.dumps({**r, "source": source, "added": datetime.now(
                                UTC).date().isoformat()})))
        added += 1
    db.flush()
    return {"read": len(rows), "added": added, "skipped": len(rows) - added}


def drop_lead(db, tenant_id, lead_id: str) -> None:
    rows = _active(db, tenant_id, f"{LEAD_KEY}{lead_id}")
    if not rows:
        raise KeyError(lead_id)
    for r in rows:
        r.status = "superseded"
    db.flush()

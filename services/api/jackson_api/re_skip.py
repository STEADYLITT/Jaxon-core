"""ADR-193: skip tracing, the manual way first.

A provider-adapter interface lets a paid source (BatchData, or another later) plug in. With
no key it is MOCK and returns nothing about anyone. Even with a key, Jackson never runs it
from here: each paid lookup goes through the ADR-046 route and Steady's yes in Approvals.

Until then the work is manual and free:
- a queue of owners to trace, taken from the Lead Hub (ADR-192);
- a public-record checklist per lead: county assessment, Recorder of Deeds, court dockets,
  Register of Wills, tax claim, legal notices, each with the official link from the county
  guide;
- a record of what was found and exactly where (the page or the document);
- for each contact, a Do-Not-Call / consent flag, and plain rules on what is allowed.

Rule Zero: every name, phone, email and address is what Steady or Akeem typed from a public
record, with its source. Jackson never invents, guesses or looks up a person, never buys
credits and never bulk-searches people-search sites. Nothing is called, texted or mailed.
"""

import json
import re
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select

from . import flip, re_guides, re_hub
from .connectors import realestate as RE
from .models import MemoryRecord

TRACE_KEY = "re:trace:"
UJS = "https://ujsportal.pacourts.us/"
STEPS = [  # key, what to open, what to look for
    ("assessment", "County assessment / property search",
     "Owner of record and the tax-bill mailing address (an out-of-area mailing address "
     "means an absentee owner)."),
    ("recorder", "Recorder of Deeds",
     "The last deed: grantee names, date and price. Open mortgages and any lis pendens."),
    ("dockets", "Court dockets",
     "Foreclosure or lis pendens case: defendants, plaintiff's attorney, next date."),
    ("wills", "Register of Wills (probate)",
     "If the owner died: the estate, and the executor or administrator with their "
     "address of record."),
    ("tax", "Tax Claim Bureau / tax sale list",
     "Delinquent years and the amount, if the house is on a tax list."),
    ("notices", "Legal notices (legal journal)",
     "Estate notices and sheriff-sale ads name the personal representative or defendant "
     "and an attorney."),
]
STATUSES = ("queued", "tracing", "found", "not_found", "closed")
DNC = ("unknown", "clear", "listed")
CONSENT = ("none", "written")
DNC_DAYS = 31  # scrub against the Do-Not-Call list at least every 31 days
RULES = [
    "Mail to an owner's address of record is allowed, with your company name and a way to "
    "opt out.",
    "Calls: only to a number checked against the National and PA Do-Not-Call lists in the "
    "last 31 days, by a person (no autodialer, no prerecorded voice), 8 a.m. to 9 p.m.",
    "Texts: only with the person's written consent recorded here.",
    "Assigning or marketing a contract needs a PA license (Act 52 of 2024).",
    "[HAVE A LAWYER VERIFY] these rules before anyone calls, texts or mails: TCPA, the PA "
    "Telemarketer Registration Act and Act 52.",
]
NEVER = ("Jackson never buys skip-trace credits, never searches people-search sites in "
         "bulk, and never calls, texts or mails anyone.")


# --- provider adapters ---

class Provider:
    key = ""
    name = ""
    cost = ""

    def status(self) -> str:
        raise NotImplementedError

    def trace(self, lead: dict) -> dict:
        raise NotImplementedError

    def info(self) -> dict:
        return {"key": self.key, "name": self.name, "status": self.status(),
                "cost": self.cost}


class Manual(Provider):
    key = "manual"
    name = "Public records, by hand (free)"
    cost = "$0: your time on the county's official pages"

    def status(self) -> str:
        return "LIVE"

    def trace(self, lead: dict) -> dict:
        return {"provider": self.key, "people": [], "checklist": checklist(lead.get(
            "county"), lead.get("sources") or [])}


class BatchDataProvider(Provider):
    key = "batchdata"
    name = "BatchData skip trace (paid)"
    cost = ("Per matched record, at your BatchData plan's price "
            "(BATCHDATA_CENTS_PER_RECORD); check pricing on batchdata.com before saying yes")

    def status(self) -> str:
        return ("MOCK: no key" if not RE.configured() else
                "key set: runs only inside your cap (Paid data, ADR-198) and after your yes")

    def trace(self, lead: dict) -> dict:
        if not RE.configured():
            return {"provider": self.key, "mock": True, "people": [],
                    "note": "MOCK: BatchData isn't connected, so nothing was looked up and "
                            "no one is shown. Use the free checklist below."}
        return {"provider": self.key, "mock": False, "people": [], "needs_yes": True,
                "note": "BatchData is connected. A paid lookup runs only from Paid data, "
                        "inside your per-run and daily cap, and after your yes in Approvals "
                        "with the cost shown first. Nothing was looked up."}


PROVIDERS: dict[str, Provider] = {p.key: p for p in (Manual(), BatchDataProvider())}


def providers() -> list[dict]:
    return [p.info() for p in PROVIDERS.values()]


# --- checklist from the county guides ---

def _guide(county: str | None) -> dict | None:
    c = (county or "").strip().lower().removesuffix(" county")
    return next((g for g in re_guides.GUIDES if g["county"].lower() == c), None)


def checklist(county: str | None, sources: list[str]) -> list[dict]:
    g = _guide(county) or {}
    out = []
    for key, what, look in STEPS:
        url = None
        if key == "notices":
            url = (g.get("notices") or {}).get("url") or "https://www.palegalads.org/"
        elif key == "dockets":
            url = g.get("dockets") or UJS
        else:
            url = g.get(key)
        row = {"key": key, "what": what, "look_for": look, "url": url}
        if not url:
            row["hint"] = (f"Not in the guide for {county or 'this county'}: use only the "
                           "county's own site.")
        if key == "wills" and "probate" in sources:
            row["priority"] = True
        if key == "dockets" and {"foreclosure", "sheriff"} & set(sources):
            row["priority"] = True
        if key == "tax" and "tax" in sources:
            row["priority"] = True
        out.append(row)
    out.sort(key=lambda r: not r.get("priority"))
    return out


# --- contact rules ---

def contactable(c: dict, today: date | None = None) -> dict:
    """What the record allows, before a lawyer's check. Mail needs an address; calls need a
    recent DNC check; texts also need written consent."""
    today = today or datetime.now(UTC).date()
    fresh = False
    if c.get("dnc") == "clear" and c.get("dnc_checked"):
        try:
            fresh = 0 <= (today - date.fromisoformat(c["dnc_checked"])).days <= DNC_DAYS
        except ValueError:
            fresh = False
    call = bool(c.get("phone")) and fresh
    why = []
    if c.get("phone") and c.get("dnc") == "listed":
        why.append("on a Do-Not-Call list: do not call or text")
    elif c.get("phone") and not fresh:
        why.append(f"check the Do-Not-Call lists first (every {DNC_DAYS} days)")
    text = call and c.get("consent") == "written"
    if call and not text:
        why.append("no texts without written consent")
    return {"mail": bool(c.get("mail")), "call": call, "text": text, "why": why}


# --- storage ---

def _rows(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{TRACE_KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _save(db, tenant_id, user_id, t: dict, old: MemoryRecord | None = None) -> None:
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{TRACE_KEY}{t['lead_id']}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(t),
                        supersedes_id=old.id if old is not None else None))


def queue(db, tenant_id, user_id, lead_id: str) -> dict:
    """Put a Lead Hub lead on the trace queue. The owner name is only what the list said."""
    leads = {ld["id"]: ld for ld in (re_hub._lead(r) for r in re_hub._rows(db, tenant_id))}
    ld = leads.get(lead_id)
    if ld is None:
        raise KeyError(lead_id)
    if any(r.key == f"{TRACE_KEY}{lead_id}" for r in _rows(db, tenant_id)):
        return {"queued": False, "already": True}
    today = datetime.now(UTC).date().isoformat()
    t = {"lead_id": lead_id, "address": ld["address"], "county": ld.get("county"),
         "owner_on_list": ld.get("owner"), "sources": ld.get("sources") or [],
         "status": "queued", "steps": {}, "contacts": [], "added": today, "updated": today}
    _save(db, tenant_id, user_id, t)
    db.flush()
    return {"queued": True, "already": False}


def _clean_contact(raw: dict) -> dict:
    def s(k, n=200):
        return " ".join(str(raw.get(k) or "").split())[:n]
    c = {"id": str(raw.get("id") or uuid.uuid4().hex[:10])[:20], "name": s("name", 120),
         "role": s("role", 40) or "owner", "phone": s("phone", 30), "email": s("email", 120),
         "mail": s("mail"), "source": s("source", 300), "notes": s("notes", 300)}
    if not c["name"]:
        raise flip.Refused("a contact needs a name, as the record shows it")
    if not c["source"]:
        raise flip.Refused("say where you found this contact (the page or document)")
    if c["phone"] and len(re.sub(r"\D", "", c["phone"])) < 10:
        raise flip.Refused("phone: 10 digits")
    if c["email"] and "@" not in c["email"]:
        raise flip.Refused("email: that isn't an email address")
    c["kind"] = raw.get("kind") if raw.get("kind") in ("consumer", "business") else "consumer"
    tz = s("tz", 40)
    if tz:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise flip.Refused("time zone: like America/New_York") from None
    c["tz"] = tz
    c["consent_how"] = s("consent_how", 200)
    when = str(raw.get("consent_at") or "")
    c["consent_at"] = re_hub.parse_date(when) if when else None
    c["dnc"] = raw.get("dnc") if raw.get("dnc") in DNC else "unknown"
    c["consent"] = raw.get("consent") if raw.get("consent") in CONSENT else "none"
    when = str(raw.get("dnc_checked") or "")
    c["dnc_checked"] = re_hub.parse_date(when) if when else None
    if c["dnc"] == "clear" and not c["dnc_checked"]:
        raise flip.Refused("DNC clear: type the date you checked the lists")
    return c


def update(db, tenant_id, user_id, lead_id: str, raw: dict) -> dict:
    rows = [r for r in _rows(db, tenant_id) if r.key == f"{TRACE_KEY}{lead_id}"]
    if not rows:
        raise KeyError(lead_id)
    t = json.loads(rows[-1].content)
    if "status" in raw:
        if raw["status"] not in STATUSES:
            raise flip.Refused("status: " + ", ".join(STATUSES))
        t["status"] = raw["status"]
    for k, v in (raw.get("steps") or {}).items():
        if k not in {s[0] for s in STEPS}:
            raise flip.Refused(f"no such step: {k}")
        v = v or {}
        st = {"done": bool(v.get("done")),
              "found": " ".join(str(v.get("found") or "").split())[:500],
              "where": " ".join(str(v.get("where") or "").split())[:300]}
        if st["found"] and not st["where"]:
            raise flip.Refused("say where you found it (the page, document or docket number)")
        t["steps"][k] = st
        if t["status"] == "queued":
            t["status"] = "tracing"
    if "contact" in raw:
        c = _clean_contact(raw["contact"] or {})
        t["contacts"] = [x for x in t["contacts"] if x["id"] != c["id"]] + [c]
        t["status"] = "found"
    if raw.get("remove_contact"):
        t["contacts"] = [x for x in t["contacts"] if x["id"] != raw["remove_contact"]]
    t["updated"] = datetime.now(UTC).date().isoformat()
    _save(db, tenant_id, user_id, t, rows[-1])
    db.flush()
    return t


def board(db, tenant_id, today: date | None = None) -> dict:
    items = []
    for r in _rows(db, tenant_id):
        t = json.loads(r.content)
        t["checklist"] = checklist(t.get("county"), t.get("sources") or [])
        for c in t["contacts"]:
            c["allowed"] = contactable(c, today)
        items.append(t)
    order = {s: i for i, s in enumerate(("tracing", "queued", "found", "not_found", "closed"))}
    items.sort(key=lambda t: (order.get(t["status"], 9), t["added"]))
    return {"queue": items, "providers": providers(), "rules": RULES, "never": NEVER,
            "counts": {s: sum(1 for t in items if t["status"] == s) for s in STATUSES}}


def run_provider(db, tenant_id, lead_id: str, key: str) -> dict:
    p = PROVIDERS.get(key)
    if p is None:
        raise KeyError(key)
    t = next((json.loads(r.content) for r in _rows(db, tenant_id)
              if r.key == f"{TRACE_KEY}{lead_id}"), None)
    if t is None:
        raise KeyError(lead_id)
    return p.trace(t)

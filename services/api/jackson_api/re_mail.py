"""ADR-202: direct mail, the cold channel that needs no consent.

A mail batch is letters or postcards for every traced owner with a mailing address of
record who passes the compliance gate for mail (not opted out, Global Stop off, says who
it's from, has an opt-out line, the Act 52 placeholder when Steady wholesales). Anyone
who fails is left out with the reason.

Each piece goes into Preview for Steady's yes. Nothing is printed or mailed by Jackson:
Steady (or a mail vendor he picks) mails the approved pieces from the CSV, then presses
"Mark mailed" and types what it really cost per piece. Only approved pieces are marked
mailed; each one becomes a "sent" outcome on its lead, and the cost lands on the pipeline
board. Legal wording stays in [BRACKETS] for a lawyer to verify.
"""

import csv
import io
import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from . import booking, flip, re_gate, re_hub, re_outreach, re_skip
from .models import ContentItem, MemoryRecord

BATCH_KEY = "re:mail:"
FORMATS = {"letter": "Letter", "postcard": "Postcard"}
MAX_PIECES = 500
TAG = "ADR-202"


def _now() -> datetime:
    return datetime.now(UTC)


def postcard(kind: str, address: str, name: str | None = None) -> str:
    if kind == "mls":
        return ("MLS-listed: contact the listing agent only, through Akeem as a licensee. "
                "No postcard to the owner of a listed property.")
    _, why, _ = re_outreach.TYPES.get(kind, re_outreach.TYPES["general"])
    body = (f"Hi {{name}},\n{why} This is [YOUR NAME] with [COMPANY NAME], a local buyer. If "
            "you've thought about selling, we can make a written as-is cash offer. A cash "
            "offer is usually less than a fixed-up listing; you're free to say no.\n"
            f"Call or text [PHONE].\n{re_outreach.ACT52}\n{re_outreach.ASSIGN}\n"
            f"{re_outreach.OPT_OUT}\n"
            "Equal Housing Opportunity.")
    return re_outreach._fill(body, address, name)


def _fill(body: str, raw: dict, postal: str | None) -> str:
    for k, v in (("[YOUR NAME]", raw.get("sender_name")), ("[COMPANY NAME]", raw.get("company")),
                 ("[PHONE]", raw.get("phone")), ("[MAILING ADDRESS]", postal)):
        v = " ".join(str(v or "").split())[:120]
        if v:
            body = body.replace(k, v)
    return body


def _rows(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{BATCH_KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())).all()


def _save(db, tenant_id, user_id, b: dict, old=None) -> None:
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{BATCH_KEY}{b['id']}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(b),
                        supersedes_id=old.id if old else None))


def _find(db, tenant_id, batch_id: str):
    r = next((x for x in _rows(db, tenant_id) if x.key == f"{BATCH_KEY}{batch_id}"), None)
    if r is None:
        raise KeyError(batch_id)
    return r, json.loads(r.content)


def build(db, tenant_id, user_id, raw: dict) -> dict:
    fmt = str(raw.get("format") or "letter")
    if fmt not in FORMATS:
        raise flip.Refused("format: letter or postcard")
    try:
        most = int(raw["most"]) if raw.get("most") not in (None, "") else 50
    except (TypeError, ValueError):
        most = 0
    if not 1 <= most <= MAX_PIECES:
        raise flip.Refused(f"most pieces: 1 to {MAX_PIECES}")
    lead_ids = {str(x) for x in raw.get("lead_ids") or []}
    postal = booking.address(db, tenant_id)
    leads = {ld["id"]: ld for ld in (re_hub._lead(r) for r in re_hub._rows(db, tenant_id))}
    make = re_outreach.letter if fmt == "letter" else postcard
    batch = {"id": uuid.uuid4().hex[:10], "format": fmt, "status": "draft",
             "created": _now().isoformat(timespec="seconds"), "pieces": [], "left_out": []}
    seen = set()
    for t in re_skip.board(db, tenant_id)["queue"]:
        lead = leads.get(t["lead_id"])
        if lead is None or lead["status"] == "dismissed" or (lead_ids and
                                                             lead["id"] not in lead_ids):
            continue
        for c in t["contacts"]:
            if not c.get("mail") or len(batch["pieces"]) >= most:
                continue
            key = (c["mail"].lower(), lead["id"])
            if key in seen:
                continue
            seen.add(key)
            kind = re_outreach._kind(lead)
            if kind == "mls":
                batch["left_out"].append({"name": c["name"], "address": lead["address"],
                                          "why": ["listed on the MLS: the listing agent only"]})
                continue
            body = make(kind, lead["address"], c["name"]).replace(
                "My name is [YOUR NAME] and I buy",
                "This is [YOUR NAME] with [COMPANY NAME]. I buy")
            body = _fill(body, raw, postal)
            g = re_gate.evaluate(db, tenant_id, lead, c, "mail", body=body)
            if not g["ok"]:
                batch["left_out"].append({"name": c["name"], "address": lead["address"],
                                          "why": g["blocked_by"]})
                continue
            bad = re_outreach.check(body)
            if bad:
                raise flip.Refused(f"a piece has a claim we don't make: {bad}")
            title = (f"Seller {fmt} ({re_outreach.TYPES[kind][0]}): {lead['address']} to "
                     f"{c['name']} ({TAG} batch {batch['id']})")[:300]
            item = ContentItem(
                tenant_id=tenant_id, business_id=None, channel="email",
                kind=f"seller_{fmt}", title=title,
                body=f"{body}\n\nMail to: {c['name']}, {c['mail']}", hashtags=[], assets=[],
                status="in_review",
                review={"passed": True, "template": True, "gate": "mail passed",
                        "note": "Direct mail for you to mail yourself after your yes. Legal "
                                f"wording is {re_outreach.LAWYER}. Jackson never mails."})
            db.add(item)
            db.flush()
            batch["pieces"].append({"lead_id": lead["id"], "contact_id": c["id"],
                                    "name": c["name"], "mail": c["mail"],
                                    "address": lead["address"], "content_id": str(item.id),
                                    "mailed": False})
    if not batch["pieces"]:
        return {"batch": None, "left_out": batch["left_out"],
                "why": "no traced owner with a mailing address passed the gate"}
    _save(db, tenant_id, user_id, batch)
    db.flush()
    return {"batch": view(db, tenant_id, batch), "left_out": batch["left_out"]}


def _statuses(db, tenant_id, ids: list[str]) -> dict:
    if not ids:
        return {}
    rows = db.execute(select(ContentItem.id, ContentItem.status).where(
        ContentItem.tenant_id == tenant_id,
        ContentItem.id.in_([uuid.UUID(i) for i in ids]))).all()
    return {str(i): s for i, s in rows}


def view(db, tenant_id, b: dict) -> dict:
    st = _statuses(db, tenant_id, [p["content_id"] for p in b["pieces"]])
    pieces = [{**p, "preview": st.get(p["content_id"], "removed")} for p in b["pieces"]]
    ok = ("approved", "scheduled", "published")
    return {**b, "pieces": pieces, "label": FORMATS[b["format"]],
            "approved": sum(1 for p in pieces if p["preview"] in ok and not p["mailed"]),
            "waiting": sum(1 for p in pieces if p["preview"] == "in_review"),
            "mailed_n": sum(1 for p in pieces if p["mailed"])}


def batches(db, tenant_id) -> list[dict]:
    return [view(db, tenant_id, json.loads(r.content)) for r in _rows(db, tenant_id)[:10]]


def csv_for(db, tenant_id, batch_id: str) -> str:
    _, b = _find(db, tenant_id, batch_id)
    st = _statuses(db, tenant_id, [p["content_id"] for p in b["pieces"]])
    bodies = {str(i): body for i, body in db.execute(select(ContentItem.id, ContentItem.body)
              .where(ContentItem.id.in_([uuid.UUID(p["content_id"]) for p in b["pieces"]])))}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["name", "mailing_address", "property_address", "format", "your_yes", "text"])
    for p in b["pieces"]:
        w.writerow([p["name"], p["mail"], p["address"], b["format"],
                    "approved" if st.get(p["content_id"]) in ("approved", "scheduled",
                                                              "published") else
                    "NOT APPROVED - do not mail",
                    (bodies.get(p["content_id"]) or "").split("\n\nMail to:")[0]])
    return out.getvalue()


def mark_mailed(db, tenant_id, user_id, batch_id: str, raw: dict) -> dict:
    """Steady mailed the approved pieces. He types the real cost per piece."""
    from . import re_pipeline

    row, b = _find(db, tenant_id, batch_id)
    try:
        cents = round(float(str(raw.get("cost_per_piece") or "").replace("$", "")) * 100)
    except ValueError:
        raise flip.Refused("cost per piece: what one piece really cost, like 0.85") from None
    if not 0 <= cents <= 1000:
        raise flip.Refused("cost per piece: $0 to $10")
    st = _statuses(db, tenant_id, [p["content_id"] for p in b["pieces"]])
    ready = [p for p in b["pieces"] if not p["mailed"]
             and st.get(p["content_id"]) in ("approved", "scheduled", "published")]
    if not ready:
        raise flip.Refused("approve the pieces in Preview first; only approved pieces are "
                           "marked mailed")
    day = _now().date().isoformat()
    for p in ready:
        p["mailed"], p["mailed_on"] = True, day
        re_pipeline.log_outcome(db, tenant_id, user_id, {
            "lead_id": p["lead_id"], "kind": "sent", "channel": "mail",
            "note": f"{FORMATS[b['format']].lower()} mailed (batch {b['id']})"})
    if cents:
        re_pipeline.add_cost(db, tenant_id, user_id, "sent", cents * len(ready),
                             f"{len(ready)} {b['format']}(s) mailed, batch {b['id']}",
                             len(ready), provider="mail (cost typed by you)")
    b["status"] = "mailed" if all(p["mailed"] for p in b["pieces"]) else "partly mailed"
    _save(db, tenant_id, user_id, b, row)
    db.flush()
    return {"mailed": len(ready), "cost_cents": cents * len(ready),
            "batch": view(db, tenant_id, b)}


def overview(db, tenant_id) -> dict:
    with_mail = sum(1 for t in re_skip.board(db, tenant_id)["queue"]
                    for c in t["contacts"] if c.get("mail"))
    return {"owners_with_mail": with_mail, "formats": [{"key": k, "label": v}
                                                       for k, v in FORMATS.items()],
            "postal_address": booking.address(db, tenant_id),
            "batches": batches(db, tenant_id), "max": MAX_PIECES,
            "rules": ["Mail needs no consent, but it still passes the gate: not opted out, "
                      "says who it's from, has an opt-out line, and the Act 52 placeholder "
                      "when you wholesale.",
                      "Every piece waits in Preview for your yes. Jackson never prints or "
                      "mails; you or your mail vendor mail the approved pieces from the CSV.",
                      "After mailing, press Mark mailed and type what one piece really "
                      "cost; that goes on the pipeline board."]}

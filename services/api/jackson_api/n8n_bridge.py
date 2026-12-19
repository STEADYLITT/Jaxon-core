"""n8n as Jackson's hands (ADR-239).

Two halves:
- install: Jackson fills one of its own templates (n8n_templates/*.json) with this tenant's
  hook address and pushes it to n8n. n8n creates it switched OFF; only the owner turns it
  on. What is installed is remembered (MemoryRecord key n8n:wf:<template>).
- handle: n8n posts events to /hooks/n8n/{tenant} and Jackson files them where they belong
  (Lead Hub, CRM, Signal, the City). The hook only records things; it never texts, emails
  or pays anyone. Follow-ups go through Jackson's own gates and Approvals as before.
"""

from __future__ import annotations

import csv
import io
import json
import os
import secrets
import uuid
from datetime import UTC, datetime
from importlib import resources

from sqlalchemy import func, select

from .db import bind_tenant

KEY_VAR = "JACKSON_N8N_KEY"
HEADER = "X-Jackson-Key"
MIN_KEY = 24
DAILY_CAP = 500  # events a tenant takes from n8n per day; more are refused and logged
MAX_ROWS = 2000
EVENTS = ("seller.lead", "property.list", "ticket.new", "contact.new", "sales.reply",
          "marketing.week", "sales.run", "research.run", "offers.run", "delivery.run",
          "retention.run", "data.run", "n8n.error", "jackson.test")


class Refused(Exception):
    def __init__(self, code: int, reason: str):
        super().__init__(reason)
        self.code, self.reason = code, reason


# --- templates -----------------------------------------------------------------------

def templates() -> dict[str, dict]:
    out = {}
    for f in sorted(resources.files("jackson_api").joinpath("n8n_templates").iterdir()):
        if f.name.endswith(".json"):
            t = json.loads(f.read_text())
            out[t["meta"]["id"]] = t
    return out


def hook_path(tenant_id) -> str:
    return f"/hooks/n8n/{tenant_id}"


def hook_url(tenant_id) -> str | None:
    base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    return f"{base}{hook_path(tenant_id)}" if base.startswith("https://") else None


def key_ok() -> bool:
    return len(os.environ.get(KEY_VAR, "").strip()) >= MIN_KEY


def fill(template: dict, *, hook: str, cred_id: str, business: str | None = None,
         list_type: str | None = None) -> dict:
    """The template's workflow with this tenant's values in it. Every value goes in as a
    JSON string, so nothing an owner types can change the workflow's shape."""
    meta = template["meta"]
    s = json.dumps(template["workflow"])
    vals = {"__JACKSON_HOOK_URL__": hook, "__JACKSON_CRED_ID__": cred_id,
            "__BUSINESS__": business or meta.get("business") or "",
            "__LIST_TYPE__": list_type or (meta.get("settings") or {}).get("list_type", ""),
            "__WEBHOOK_PATH__": f"jackson-{secrets.token_hex(12)}"}
    for k, v in vals.items():
        s = s.replace(k, json.dumps(str(v))[1:-1])
    wf = json.loads(s)
    for n in wf["nodes"]:  # each trigger that listens on a web address gets its own id
        if n.get("webhookId") == "__WEBHOOK_ID__":
            n["webhookId"] = str(uuid.uuid4())
    return wf


def installed(db, tenant_id) -> dict[str, dict]:
    from .models import MemoryRecord

    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like("n8n:wf:%"),
        MemoryRecord.status == "active")).all()
    return {r.key.removeprefix("n8n:wf:"): {**json.loads(r.content), "_row": r} for r in rows}


def remember(db, tenant_id, user_id, template_id: str, body: dict) -> None:
    from .models import MemoryRecord

    old = installed(db, tenant_id).get(template_id, {}).get("_row")
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"n8n:wf:{template_id}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(body),
                        supersedes_id=old.id if old is not None else None))


def credential_id(db, tenant_id, user_id, client) -> str:
    """The 'Jackson' header credential in n8n, made once with JACKSON_N8N_KEY."""
    have = installed(db, tenant_id).get("_credential")
    if have and have.get("id"):
        return have["id"]
    c = client.create_header_credential("Jackson", HEADER, os.environ[KEY_VAR].strip())
    remember(db, tenant_id, user_id, "_credential", {"id": str(c["id"])})
    return str(c["id"])


# --- the hook --------------------------------------------------------------------------

def check_key(given: str | None) -> tuple[bool, str]:
    import hmac

    want = os.environ.get(KEY_VAR, "").strip()
    if len(want) < MIN_KEY:
        return False, f"{KEY_VAR} is not set (or shorter than {MIN_KEY} characters)"
    if not given:
        return False, f"no {HEADER} header"
    if not hmac.compare_digest(given.strip().encode(), want.encode()):
        return False, f"wrong {HEADER}"
    return True, "key OK"


def events_today(db, tenant_id) -> int:
    from .models import WebhookReceipt

    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(WebhookReceipt).where(
        WebhookReceipt.tenant_id == tenant_id, WebhookReceipt.source == "n8n",
        WebhookReceipt.received_at >= start, WebhookReceipt.status_code == 200)) or 0


def _txt(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def _business(db, tenant_id, slug: str):
    from .models import Business

    slug = _txt(slug, 100)
    if not slug:
        raise Refused(422, "the event names no business")
    b = db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                         Business.source_id == slug))
    if b is None:
        raise Refused(422, f"no business '{slug}' in Jackson (use its id from the seed list, "
                           "e.g. steady-trades-university or bidyard)")
    return b


def handle(db, tenant_id, kind: str, data: dict, source: str) -> dict:
    """File one n8n event. Returns a short line for the log. Raises Refused."""
    bind_tenant(db, tenant_id)
    if kind == "jackson.test":
        return {"ok": True, "recorded": "test event: key OK, nothing changed"}
    if kind == "seller.lead":
        return _seller_lead(db, tenant_id, data, source)
    if kind == "property.list":
        return _property_list(db, tenant_id, data)
    if kind == "ticket.new":
        return _ticket(db, tenant_id, data)
    if kind == "contact.new":
        return _contact(db, tenant_id, data, source)
    if kind == "sales.reply":
        return _sales_reply(db, tenant_id, data, source)
    if kind == "marketing.week":
        return _marketing_week(db, tenant_id)
    leg = {"sales.run": "sales", "research.run": "research", "offers.run": "offers",
           "delivery.run": "delivery", "retention.run": "retention",
           "data.run": "data"}.get(kind)
    if leg:
        from .mode import parked_leg

        if parked_leg(leg):  # ADR-258: marketing-only; nothing of that leg runs
            return {"ok": True, "recorded": f"{leg} leg is parked (Jackson is "
                                            "marketing-only): nothing ran"}
    if kind == "sales.run":
        return _sales_run(db, tenant_id)
    if kind == "research.run":
        return _research_run(db, tenant_id)
    if kind == "offers.run":
        return _offers_run(db, tenant_id)
    if kind == "delivery.run":
        return _delivery_run(db, tenant_id)
    if kind == "retention.run":
        return _retention_run(db, tenant_id)
    if kind == "data.run":
        return _data_run(db, tenant_id)
    if kind == "n8n.error":
        return _error(db, tenant_id, data)
    raise Refused(422, f"unknown event type '{_txt(kind, 64)}' (Jackson takes: "
                       f"{', '.join(EVENTS)})")


def _seller_lead(db, tenant_id, data: dict, source: str) -> dict:
    from . import flip, re_funnel
    from .governance import audit

    form = {"name": data.get("name"), "phone": data.get("phone"),
            "email": data.get("email"), "address": data.get("address"),
            "sms_consent": "on" if data.get("consent") is True else ""}
    where = _txt(data.get("where"), 100) or "Facebook/Instagram lead form"
    try:
        out = re_funnel.capture(db, tenant_id, form, where=where, consent_how=(
            f"answered yes to a text-consent question on our {where}"))
    except flip.Refused as e:
        raise Refused(422, str(e)) from None
    lead = out.get("lead") or {}
    if lead:
        audit(db, tenant_id, None, "re.n8n_lead", "Tenant", tenant_id,
              lead_id=lead.get("lead_id"), text_consent=lead.get("text_consent"),
              source=_txt(source, 80))
    db.commit()
    # No text is queued from here: n8n leads wait in the Lead Hub and Preview like any lead
    # Steady adds, and a text only goes through re_funnel's own gate when he sends it.
    return {"ok": True, "recorded": f"seller lead saved ({lead.get('lead_id', 'spam check')})"}


def _property_list(db, tenant_id, data: dict) -> dict:
    from . import re_hub

    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        raise Refused(422, "property.list needs rows (a list of the sheet's rows)")
    rows = [r for r in rows[:MAX_ROWS] if isinstance(r, dict)]
    cols = []
    for r in rows:
        for k in r:
            if k not in cols and isinstance(k, str):
                cols.append(k)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        w.writerow(["" if r.get(c) is None else str(r.get(c)) for c in cols])
    list_type = _txt(data.get("list_type") or "export", 32)
    try:
        out = re_hub.import_rows(db, tenant_id, None, buf.getvalue(), list_type,
                                 county=_txt(data.get("county"), 60) or None)
    except KeyError:
        raise Refused(422, f"unknown list_type '{list_type}'") from None
    except Exception as e:  # noqa: BLE001 - a bad sheet is the sender's problem, said plainly
        raise Refused(422, f"couldn't read the rows: {_txt(e, 200)}") from None
    db.commit()
    return {"ok": True, "recorded": f"list imported: {out['added']} new, {out['merged']} "
                                    f"merged of {out['read']} rows"}


def _ticket(db, tenant_id, data: dict) -> dict:
    from .routes_signal import TicketIn, open_ticket

    b = _business(db, tenant_id, data.get("business"))
    bname = b.name  # read before commit: a new transaction no longer sees tenant rows
    try:
        t = TicketIn(business_id=b.id, channel="email",
                     from_address=_txt(data.get("from"), 300) or "unknown sender",
                     subject=_txt(data.get("subject"), 300) or "(no subject)",
                     body=str(data.get("body") or "")[:4000] or "(empty)")
    except Exception as e:  # noqa: BLE001
        raise Refused(422, f"ticket.new: {_txt(e, 200)}") from None
    row = open_ticket(db, tenant_id, t)
    mood = row.mood
    db.commit()
    return {"ok": True, "recorded": f"ticket opened for {bname} (mood {mood})"}


def _contact(db, tenant_id, data: dict, source: str) -> dict:
    from sqlalchemy.exc import IntegrityError

    from .routes_crm import ContactIn, _build_contact

    b = _business(db, tenant_id, data.get("business"))
    bname = b.name  # read before commit/rollback: after it, tenant rows are out of sight
    name = _txt(data.get("name"), 200)
    if not (name and (data.get("email") or data.get("phone"))):
        raise Refused(422, "contact.new needs a name and an email or phone")
    try:
        body = ContactIn(name=name, company=_txt(data.get("company"), 200),
                         email=_txt(data.get("email"), 200) or None,
                         phone=_txt(data.get("phone"), 40) or None,
                         industry=_txt(data.get("industry"), 100),
                         source_type="inbound",
                         source_ref=_txt(f"{data.get('where') or 'n8n'} ({source})", 500),
                         lawful_basis="consent" if data.get("consent") is True
                         else "legitimate_interest",
                         business_id=b.id, notes=str(data.get("notes") or "")[:5000])
        c = _build_contact(tenant_id, body, None)
    except Exception as e:  # noqa: BLE001 - bad email/phone etc.
        raise Refused(422, f"contact.new: {_txt(e, 200)}") from None
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"ok": True, "recorded": f"already in the CRM for {bname} (not added twice)"}
    db.commit()
    basis = "consent" if body.lawful_basis == "consent" else "no contact consent"
    return {"ok": True, "recorded": f"contact added to {bname} ({basis})"}


def _sales_reply(db, tenant_id, data: dict, source: str) -> dict:
    """ADR-244: a reply to a Make It Command cold email, from Instantly via n8n. Filed in
    the CRM, opted out for good on STOP / not interested / bounce, and a reply drafted in
    Preview for an interested lead or a question. Nothing is sent."""
    from .make_it_sales import handle_reply

    b = _business(db, tenant_id, data.get("business"))
    try:
        return handle_reply(db, tenant_id, b, data, source)
    except ValueError as e:  # no usable email, or a bad field
        db.rollback()
        raise Refused(422, _txt(e, 200)) from None


def _marketing_week(db, tenant_id) -> dict:
    """ADR-247: a new week for the Marketing team. Drafts only if the Marketing Lead is
    switched on, and only the pieces whose agents are on. Nothing is posted or sent."""
    from .governance import audit
    from .marketing_team import weekly

    out = weekly(db, tenant_id)
    audit(db, tenant_id, None, "marketing_team.week", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _sales_run(db, tenant_id) -> dict:
    """ADR-248: the weekday Sales team run. Does nothing unless the Sales Manager is
    switched on, then only the pieces whose agents are on. Drafts only; nothing is sent."""
    from .governance import audit
    from .sales_team import daily

    out = daily(db, tenant_id)
    audit(db, tenant_id, None, "sales_team.run", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _research_run(db, tenant_id) -> dict:
    """ADR-249: a new week for the Research team. Scores ideas and writes the top-three
    report only if the Research Lead is switched on, and only the pieces whose agents are on.
    Nothing is launched, scraped, posted or sent (a trend pull, if switched on, waits for
    Steady's OK of its capped cost)."""
    from .governance import audit
    from .research_team import weekly

    out = weekly(db, tenant_id)
    audit(db, tenant_id, None, "research_team.week", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _offers_run(db, tenant_id) -> dict:
    """ADR-250: the Offers team's weekly check. Drafts only if the Offer Lead is switched
    on, and only the pieces whose agents are on. Nothing goes public, no product or payment
    link is created."""
    from .governance import audit
    from .offers_team import weekly

    out = weekly(db, tenant_id)
    audit(db, tenant_id, None, "offers_team.week", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _delivery_run(db, tenant_id) -> dict:
    """ADR-251: the Delivery team's check. Nothing unless the Delivery Lead is switched on,
    then only the agents that are on. Drafts only: nothing is sent, granted or charged."""
    from .delivery_team import run
    from .governance import audit

    out = run(db, tenant_id)
    audit(db, tenant_id, None, "delivery_team.run", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _retention_run(db, tenant_id) -> dict:
    """ADR-252: the Retention team's daily run. Only if the Retention Lead is switched on,
    and only the pieces whose agents are on: drafts in Preview and upsell picks on Sales'
    CRM list. Nothing is sent, posted or charged."""
    from .governance import audit
    from .retention_team import daily

    out = daily(db, tenant_id)
    audit(db, tenant_id, None, "retention_team.daily", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _data_run(db, tenant_id) -> dict:
    """ADR-253: the Data team's morning run. Runs only if the Data Analyst is switched on,
    and only the pieces whose agents are on. Reads rows; an alarm is an alert in Jackson,
    never a text or email."""
    from .data_team import morning
    from .governance import audit

    out = morning(db, tenant_id)
    audit(db, tenant_id, None, "data_team.morning", "Tenant", tenant_id,
          recorded=out["recorded"])
    db.commit()
    return out


def _error(db, tenant_id, data: dict) -> dict:
    from .city import emit

    wf, step = _txt(data.get("workflow"), 200), _txt(data.get("step"), 200)
    msg = _txt(data.get("message"), 300)
    emit(db, tenant_id, "n8n.error", from_=("system", "n8n"), payload={
        "workflow": wf, "step": step, "message": msg,
        "label": f"n8n workflow failed: {wf or 'unknown'} at {step or 'unknown step'}"})
    db.commit()
    return {"ok": True, "recorded": f"error shown: {wf} / {step}: {msg}"[:300]}

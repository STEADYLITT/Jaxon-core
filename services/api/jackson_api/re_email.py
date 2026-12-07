"""ADR-200: email sellers through Resend, with one approval per campaign and a daily cap.

How it works:
1. Steady (or Akeem) writes one email: a subject and a body with {first_name},
   {address}, {postal_address} and {unsubscribe_url} in it.
2. Jackson takes every skip-traced owner with an email and runs each through the
   compliance gate (ADR-199). Anyone who fails is left out, with the reason.
3. The rest become one campaign of prepared messages, status "prepared". Nothing is sent.
   Preview shows every message exactly: who it goes to, the subject, the body.
4. Steady presses Approve and send. That press is the approval (the same campaign route
   and database guard as every other campaign, ADR-168). Jackson sends at most the daily
   cap each day.
5. At send time, Jackson checks the gate again for each message (opt-outs since approval,
   address still valid). A message that no longer passes is skipped, with the reason.
6. Each sent email is logged as a "sent" outcome on the lead, so the pipeline board counts
   it. Replies are logged by a person (paste the reply): an opt-out reply suppresses the
   owner everywhere at once; any other reply moves the lead to "replied".

Without RESEND_API_KEY and RESEND_FROM the send is a labelled MOCK: nothing leaves.
Bounces and spam complaints come back through the Resend webhook (needs
RESEND_WEBHOOK_SECRET) and go on the suppression list.
"""

import os

from sqlalchemy import func, select

from . import booking, crm, flip, re_gate, re_hub, re_skip
from .models import Contact, OutreachCampaign, OutreachMessage

LIST = "re-sellers"
MAX_DAILY = 100  # the most Steady can set per day for seller email
MAX_TOTAL = 200  # the most messages in one campaign
DEFAULT_SUBJECT = "About {address}"
DEFAULT_BODY = (
    "Hi {first_name},\n\n"
    "This is {sender_name} with Steady Ventures. I'm a local buyer, and I'm writing about "
    "your property at {address}. If you've thought about selling, I can make a cash offer, "
    "buy as-is, and close on your timeline. We sign a purchase agreement with the right "
    "to assign it, so we may close ourselves or assign it to another buyer. No pressure "
    "either way.\n\n"
    "If you'd like a number, just reply to this email.\n\n"
    "{sender_name}\nSteady Ventures\n{postal_address}\n\n"
    "Don't want emails from us? Unsubscribe: {unsubscribe_url}\n")
SEND_STATES = ("approved", "sending")


def _is_re(k: OutreachCampaign) -> bool:
    return bool((k.audience or {}).get("re"))


def mode() -> str:
    from .connectors import email

    return "LIVE" if email.configured() else "MOCK"


def _sender_email(raw: dict) -> str:
    e = crm.norm_email(raw.get("sender_email"))
    if e:
        return e
    from email.utils import parseaddr

    return crm.norm_email(parseaddr(os.environ.get("RESEND_FROM") or "")[1]) or ""


def _targets(db, tenant_id, lead_ids: list[str] | None):
    leads = {ld["id"]: ld for ld in (re_hub._lead(r) for r in re_hub._rows(db, tenant_id))}
    for t in re_skip.board(db, tenant_id)["queue"]:
        if lead_ids and t["lead_id"] not in lead_ids:
            continue
        lead = leads.get(t["lead_id"])
        if lead is None or lead["status"] == "dismissed":
            continue
        for c in t["contacts"]:
            if c.get("email"):
                yield lead, c


def _upsert_contact(db, tenant_id, lead: dict, c: dict) -> Contact:
    email = crm.norm_email(c["email"])
    phone = crm.norm_phone(c.get("phone"))
    key = crm.dedupe_key(c["name"], "", email, phone)
    row = db.scalar(select(Contact).where(Contact.tenant_id == tenant_id,
                                          Contact.dedupe_key == key))
    if row is None:
        row = Contact(tenant_id=tenant_id, name=c["name"][:200], company="", email=email,
                      phone=phone, region="US",
                      timezone=re_gate.tz_for(c, lead) or "America/New_York",
                      industry="real_estate_seller", source_type="public_record",
                      source_ref=(c.get("source") or "public record")[:500],
                      lawful_basis="legitimate_interest", stage="new", score=0,
                      score_detail={}, dedupe_key=key,
                      notes=f"Owner of {lead['address']} (Real Estate, ADR-200)")
        db.add(row)
        db.flush()
    return row


def build(db, tenant_id, user_id, raw: dict) -> dict:
    """Make one prepared campaign from every gate-passing traced owner. Sends nothing."""
    try:
        daily = int(raw.get("daily_cap") or 0)
    except (TypeError, ValueError):
        daily = 0
    if not 1 <= daily <= MAX_DAILY:
        raise flip.Refused(f"daily cap: a whole number from 1 to {MAX_DAILY} emails a day")
    try:
        total = int(raw.get("max_total") or daily)
    except (TypeError, ValueError):
        total = 0
    if not 1 <= total <= MAX_TOTAL:
        raise flip.Refused(f"most in this campaign: 1 to {MAX_TOTAL}")
    subject_t = " ".join(str(raw.get("subject") or DEFAULT_SUBJECT).split())[:200]
    body_t = str(raw.get("body") or DEFAULT_BODY)[:5000]
    sender_name = " ".join(str(raw.get("sender_name") or "").split())[:100]
    if not sender_name:
        raise flip.Refused("sender name: the person signing the email, like Steady")
    sender_email = _sender_email(raw)
    if not sender_email:
        raise flip.Refused("sender email: an address on your Resend verified domain "
                           "(or set RESEND_FROM)")
    postal = booking.address(db, tenant_id) or ""
    lead_ids = [str(x) for x in (raw.get("lead_ids") or [])] or None
    ok, left_out, seen = [], [], set()
    for lead, c in _targets(db, tenant_id, lead_ids):
        em = crm.norm_email(c["email"])
        if not em or em in seen:
            continue
        seen.add(em)
        extra = {"address": lead["address"], "postal_address": postal,
                 "sender_name": sender_name}
        subj = crm.render(subject_t, {"name": c["name"]}, extra)[:300]
        g = re_gate.evaluate(db, tenant_id, lead, c, "email", body=body_t, subject=subj,
                             ignore_time=True)
        if not g["ok"]:
            left_out.append({"name": c["name"], "address": lead["address"],
                             "why": g["blocked_by"]})
            continue
        ok.append((lead, c, em, extra, subj))
    if not ok:
        return {"campaign_row": None, "left_out": left_out,
                "why": "no traced owner with an email passed the gate"}
    ok = ok[:total]
    k = OutreachCampaign(
        tenant_id=tenant_id, name=f"Seller email: {subject_t}"[:200], channel="email",
        sender_name=sender_name, sender_email=sender_email, postal_address=postal,
        subject_template=subject_t, body_template=body_t, daily_limit=daily, status="draft",
        audience={"list": LIST, "re": {}})
    db.add(k)
    db.flush()
    mapping = {}
    for lead, c, _em, _extra, _subj in ok:
        row = _upsert_contact(db, tenant_id, lead, c)
        mapping[str(row.id)] = [lead["id"], c["id"], lead["address"]]
    k.audience = {**k.audience, "re": mapping}
    db.flush()
    return {"campaign_row": k, "left_out": left_out}


def prepare_extra(audience: dict, contact_id) -> dict | None:
    """For crm.prepare_handler: the property address for {address}, and who it maps to.
    None means this contact isn't on the campaign's gate-checked list."""
    pair = (audience.get("re") or {}).get(str(contact_id))
    if not pair:
        return None
    return {"address": pair[2], "lead_id": pair[0], "re_contact_id": pair[1]}


def campaign(db, k: OutreachCampaign) -> dict:
    rows = db.scalars(select(OutreachMessage).where(OutreachMessage.campaign_id == k.id)
                      .order_by(OutreachMessage.created_at)).all()
    n = {}
    for m in rows:
        n[m.status] = n.get(m.status, 0) + 1
    status = "preparing" if k.status == "draft" else k.status
    return {"id": str(k.id), "name": k.name, "status": status, "daily_cap": k.daily_limit,
            "owners": len((k.audience or {}).get("re") or {}),
            "sender": f"{k.sender_name} <{k.sender_email}>", "counts": n,
            "approved": k.approved_by is not None,
            "approved_at": k.approved_at.isoformat(timespec="seconds") if k.approved_at
            else None,
            "messages": [{"id": str(m.id), "to": m.to_address, "subject": m.subject,
                          "body": m.body, "status": m.status,
                          "lead_id": (m.review or {}).get("lead_id"),
                          "contact_id": (m.review or {}).get("re_contact_id"),
                          "problems": (m.review or {}).get("problems") or [],
                          "skipped": (m.review or {}).get("skipped"),
                          "sent_at": m.sent_at.isoformat(timespec="seconds") if m.sent_at
                          else None} for m in rows]}


def campaigns(db, tenant_id) -> list[dict]:
    ks = db.scalars(select(OutreachCampaign).where(
        OutreachCampaign.tenant_id == tenant_id, OutreachCampaign.channel == "email",
        OutreachCampaign.audience["list"].as_string() == LIST).order_by(
        OutreachCampaign.created_at.desc()).limit(10)).all()
    return [campaign(db, k) for k in ks if _is_re(k)]


def overview(db, tenant_id) -> dict:
    postal = booking.address(db, tenant_id)
    unsub = len(os.environ.get("UNSUBSCRIBE_SECRET") or "") >= 32 and bool(
        os.environ.get("PUBLIC_BASE_URL"))
    with_email = sum(1 for _ in _targets(db, tenant_id, None))
    return {"mode": mode(), "postal_address": postal, "unsubscribe_ready": unsub,
            "owners_with_email": with_email, "default_subject": DEFAULT_SUBJECT,
            "default_body": DEFAULT_BODY, "max_daily": MAX_DAILY, "max_total": MAX_TOTAL,
            "sender_email": _sender_email({}),
            "campaigns": campaigns(db, tenant_id),
            "needs": [n for n, ok in (
                ("RESEND_API_KEY and RESEND_FROM (until then sending is MOCK)",
                 mode() == "LIVE"),
                ("UNSUBSCRIBE_SECRET and PUBLIC_BASE_URL", unsub),
                ("your mailing address (sales kit card)", bool(postal))) if not ok]}


# --- called by the send worker (crm.send_handler) for Real Estate campaigns ---

def send_check(db, tenant_id, audience: dict, contact_id) -> str | None:
    """Re-run the gate right before sending. Returns why not, or None when it may go."""
    pair = (audience.get("re") or {}).get(str(contact_id))
    if not pair:
        return "not on this campaign's approved list"
    try:
        lead, c = re_gate._find(db, tenant_id, pair[0], pair[1])
    except KeyError:
        return "the lead or owner was removed after approval"
    g = re_gate.evaluate(db, tenant_id, lead, c, "email", ignore_time=True)
    return "; ".join(g["blocked_by"]) or None


def record_sent(db, tenant_id, audience: dict, contact_id, connector: str) -> None:
    """Insert-only: a 'sent' outcome on the lead (the worker may add memory, never edit)."""
    from . import re_pipeline

    pair = (audience.get("re") or {}).get(str(contact_id))
    if not pair:
        return
    try:
        re_pipeline.log_outcome(db, tenant_id, None, {
            "lead_id": pair[0], "kind": "sent", "channel": "email",
            "note": f"seller email sent by Jackson ({connector})"})
    except (KeyError, flip.Refused):
        pass


# --- replies, logged by a person ---

def log_reply(db, tenant_id, user_id, raw: dict) -> dict:
    lead_id, contact_id = str(raw.get("lead_id") or ""), str(raw.get("contact_id") or "")
    text = " ".join(str(raw.get("text") or "").split())
    if not text:
        raise flip.Refused("paste what they wrote back")
    from . import re_pipeline

    lead, c = re_gate._find(db, tenant_id, lead_id, contact_id)
    if re_gate.is_opt_out(text):
        out = re_gate.opt_out(db, tenant_id, user_id, lead_id, contact_id, text,
                              "replied to email")
        return {"kind": "opted_out", **out}
    e = re_pipeline.log_outcome(db, tenant_id, user_id, {
        "lead_id": lead_id, "kind": "replied", "channel": "email",
        "note": f"{c['name']}: {text}"[:300]})
    return {"kind": "replied", "outcome": e}


def sent_today(db, tenant_id) -> int:
    from datetime import UTC, datetime

    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(OutreachMessage).join(
        OutreachCampaign, OutreachCampaign.id == OutreachMessage.campaign_id).where(
        OutreachMessage.tenant_id == tenant_id, OutreachMessage.status == "sent",
        OutreachMessage.sent_at >= start,
        OutreachCampaign.audience["list"].as_string() == LIST)) or 0


def pipeline_counts(db, tenant_id) -> dict:
    """Queued = prepared and waiting for the yes; approved = said yes, not sent yet."""
    rows = db.execute(select(OutreachCampaign.status, OutreachMessage.status, func.count())
                      .join(OutreachCampaign, OutreachCampaign.id == OutreachMessage.campaign_id)
                      .where(OutreachMessage.tenant_id == tenant_id,
                             OutreachCampaign.audience["list"].as_string() == LIST)
                      .group_by(OutreachCampaign.status, OutreachMessage.status)).all()
    q = sum(n for ks, ms, n in rows if ks == "prepared" and ms == "queued")
    a = sum(n for ks, ms, n in rows if ks in SEND_STATES and ms == "queued")
    return {"queued": q, "approved": a}


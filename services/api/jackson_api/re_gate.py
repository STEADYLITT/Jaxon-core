"""ADR-199: the compliance gate. Every Real Estate outbound passes it first: mail, email,
text, call and AI-voice call. Anything that fails is blocked, and the gate says why. Every
decision goes in the audit log.

What it checks, per channel:
- **Every channel:**
  - Global Stop is off;
  - the person isn't on the internal suppression list (opt-outs are permanent and stored
    hashed);
  - the Act 52 wholesale disclosure placeholder is in the words when wholesaling is on.
- **Mail:**
  - a mailing address of record;
  - who it's from;
  - an opt-out line.
- **Email:**
  - a valid address;
  - the CAN-SPAM postal address is set (ADR-185);
  - unsubscribe links can be made (UNSUBSCRIBE_SECRET and PUBLIC_BASE_URL);
  - the words carry the postal address and the unsubscribe link;
  - the subject doesn't pretend to be a reply.
- **Call:**
  - a phone number;
  - a National and PA Do-Not-Call check that came back clear within 31 days;
  - 8 a.m. to 9 p.m. in the recipient's time zone;
  - the script says who is calling, from which company, and why.
- **Text:**
  - everything a call needs;
  - a written-consent record (when, and how it was given);
  - a 10DLC / A2P-registered sending number (the owner's attestation);
  - STOP wording.
- **AI-voice call:**
  - everything a call needs;
  - written consent for an artificial voice;
  - the owner's record that a lawyer reviewed it (the FCC treats AI voices as "artificial
    voice" under the TCPA);
  - the AI disclosure in the script.
  - The default for cold consumers is a human dial or mail, never an AI call.

Business vs consumer is recorded and shown. Jackson still applies the consumer rules to
both. Whether business lines are exempt is a [HAVE A LAWYER VERIFY] question, not
Jackson's call.

The national and PA Do-Not-Call registry adapter is MOCK until Steady has registry access.
Until then, a check is the date he or Akeem checked the lists by hand.

Legal words here are placeholders marked [HAVE A LAWYER VERIFY], never Jackson's legal
advice.
"""

import json
import os
import re
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select

from . import booking, crm, flip, re_hub, re_skip
from .models import AuditEvent, MemoryRecord, Tenant

SETTINGS_KEY = "re:gate"
CHANNELS = {"mail": "Letter or postcard", "email": "Email", "text": "Text message",
            "call": "Phone call (dialed by a person)",
            "ai_call": "AI-voice call (artificial voice)"}
LAWYER = "[HAVE A LAWYER VERIFY]"
QUIET = (8, 21)  # 8:00 a.m. to 8:59 p.m., recipient's local time
STATE_TZ = {"PA": "America/New_York", "NJ": "America/New_York", "NY": "America/New_York",
            "DE": "America/New_York", "MD": "America/New_York", "OH": "America/New_York",
            "WV": "America/New_York", "VA": "America/New_York", "DC": "America/New_York"}
OPT_OUT_PHRASES = ("stop", "stopall", "unsubscribe", "cancel", "end", "quit", "revoke",
                   "optout", "opt out", "opt-out", "remove me", "take me off",
                   "don't call", "dont call", "do not call", "don't text", "dont text",
                   "do not text", "don't contact", "do not contact", "stop calling",
                   "stop texting", "leave me alone", "no more", "lose my number")
DISCLOSURES = {
    "call_opening": "Hi, this is [YOUR NAME] with [COMPANY NAME]. I'm calling about the "
                    "property at [ADDRESS]; we buy houses under agreements with the right to "
                    "assign. Is now an OK time? " + LAWYER,
    "ai_voice": "[AI VOICE DISCLOSURE: this call uses an artificial voice on behalf of "
                "[COMPANY NAME]; say STOP or press 9 to opt out " + LAWYER + "]",
    "act52": "[ACT 52 WHOLESALE DISCLOSURE: we intend to assign or market our equitable "
             "interest in this contract, we are not your agent, and you may consult a "
             "licensee or lawyer. HAVE A PA LAWYER VERIFY THE EXACT WORDING]",
    "text_stop": "Reply STOP to opt out. " + LAWYER,
    "email_footer": "[COMPANY NAME] · {postal_address} · Unsubscribe: {unsubscribe_url}",
    "mail_opt_out": "[OPT-OUT: call or write and we'll stop " + LAWYER + "]",
}


def _now() -> datetime:
    return datetime.now(UTC)


# --- settings: the owner's attestations ---

def settings(db, tenant_id) -> dict:
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == SETTINGS_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()))
    base = {"a2p_registered": False, "a2p_campaign": "", "wholesaling": False,
            "ai_voice_lawyer_ok": False, "ai_voice_note": ""}
    return {**base, **(json.loads(r.content) if r is not None else {})}


def set_settings(db, tenant_id, user_id, raw: dict) -> dict:
    cur = settings(db, tenant_id)
    for k in ("a2p_registered", "wholesaling", "ai_voice_lawyer_ok"):
        if k in raw:
            cur[k] = bool(raw[k])
    for k in ("a2p_campaign", "ai_voice_note"):
        if k in raw:
            cur[k] = " ".join(str(raw[k] or "").split())[:200]
    if cur["a2p_registered"] and not cur["a2p_campaign"]:
        raise flip.Refused("A2P registered: type the campaign ID from your provider")
    if cur["ai_voice_lawyer_ok"] and not cur["ai_voice_note"]:
        raise flip.Refused("lawyer reviewed AI calls: type who reviewed it and when")
    cur["updated"] = _now().isoformat(timespec="seconds")
    cur["by"] = str(user_id) if user_id else None
    old = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == SETTINGS_KEY,
        MemoryRecord.status == "active")).all()
    for o in old:
        o.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=SETTINGS_KEY, impact="high", source_type="owner",
                        created_by_user=user_id, content=json.dumps(cur)))
    db.flush()
    return cur


# --- pieces ---

def registry() -> dict:
    """National + PA Do-Not-Call registry adapter. MOCK until registry access exists."""
    return {"mode": "MOCK", "line": "MOCK: no registry access is connected. A Do-Not-Call "
            "check is the date you or Akeem checked the National and PA lists by hand "
            "(every 31 days). Nothing is scrubbed automatically.",
            "needs": "an FTC National Do-Not-Call Registry account (your SAN) and PA's "
                     "list access, then a scrub provider " + LAWYER}


def tz_for(c: dict, lead: dict) -> str | None:
    if c.get("tz"):
        return c["tz"]
    m = re.search(r",\s*([A-Z]{2})\b", (lead.get("address") or "").upper())
    st = m[1] if m else "PA"  # the hub is Pennsylvania-first
    return STATE_TZ.get(st)


def in_hours(tz: str | None, now: datetime) -> tuple[bool, str]:
    if not tz:
        return False, "time zone unknown: record it on the contact"
    try:
        local = now.astimezone(ZoneInfo(tz))
    except ZoneInfoNotFoundError:
        return False, f"time zone {tz} isn't known"
    ok = QUIET[0] <= local.hour < QUIET[1]
    return ok, (f"{local:%-I:%M %p} there ({tz})" + ("" if ok else
                ": outside 8 a.m. to 9 p.m., wait"))


def dnc_fresh(c: dict, today: date) -> tuple[bool, str]:
    if c.get("dnc") == "listed":
        return False, "on a Do-Not-Call list (or flagged by the provider): never call or text"
    if c.get("dnc") != "clear" or not c.get("dnc_checked"):
        return False, f"not checked against the National and PA lists in the last " \
                      f"{re_skip.DNC_DAYS} days"
    try:
        days = (today - date.fromisoformat(c["dnc_checked"])).days
    except ValueError:
        return False, "the DNC check date can't be read"
    if not 0 <= days <= re_skip.DNC_DAYS:
        return False, f"last DNC check {days} days ago: check again (every {re_skip.DNC_DAYS})"
    return True, f"checked clear {c['dnc_checked']}"


def consent_ok(c: dict) -> tuple[bool, str]:
    if c.get("consent") != "written":
        return False, "no written consent recorded"
    if not c.get("consent_how") or not c.get("consent_at"):
        return False, "consent needs its record: when, and how it was given"
    return True, f"written consent {c['consent_at']}: {c['consent_how'][:80]}"


def mail_key(mail: str | None) -> str | None:
    v = " ".join(str(mail or "").lower().replace(",", " ").split())
    return f"mail:{v}" if v else None


def suppressed(db, tenant_id, c: dict, channel: str) -> bool:
    ch = {"mail": None, "email": "email", "text": "sms", "call": "call",
          "ai_call": "call"}[channel]
    addrs = []
    if c.get("email"):
        addrs.append(("email", crm.norm_email(c["email"])))
    if c.get("phone"):
        addrs.append(("phone", crm.norm_phone(c["phone"])))
    if c.get("mail"):  # ADR-202: a mail-only owner's opt-out covers the postal address
        addrs.append(("mail", mail_key(c["mail"])))
    for kind, a in addrs:
        if not a:
            continue
        if crm.is_suppressed(db, tenant_id, "all", a):
            return True
        if ch and ((ch == "email") == (kind == "email")) and crm.is_suppressed(
                db, tenant_id, ch, a):
            return True
    return False


def _identity(body: str) -> bool:
    return bool(re.search(r"this is .{2,60}? (with|from) .{2,60}", body, re.I | re.S))


# --- the gate ---

def evaluate(db, tenant_id, lead: dict, c: dict, channel: str, body: str | None = None,
             subject: str | None = None, now: datetime | None = None,
             ignore_time: bool = False) -> dict:
    if channel not in CHANNELS:
        raise flip.Refused("channel: " + ", ".join(CHANNELS))
    now = now or _now()
    st = settings(db, tenant_id)
    checks = []

    def add(key, label, ok, why):
        checks.append({"key": key, "label": label, "ok": bool(ok), "why": why})

    t = db.get(Tenant, tenant_id)
    add("stop", "Global Stop is off", not (t and t.stopped_at),
        "Global Stop is on" if t and t.stopped_at else "off")
    sup = suppressed(db, tenant_id, c, channel)
    add("suppression", "Not opted out", not sup,
        "opted out: on the internal suppression list, permanently" if sup else "not on it")
    add("kind", "Business or consumer", True,
        f"{c.get('kind') or 'consumer'}: consumer rules applied either way {LAWYER}")
    if body is not None and st["wholesaling"]:
        has = "ACT 52" in body.upper()
        add("act52", "Act 52 wholesale disclosure", has,
            "present" if has else "wholesaling is on: add the Act 52 disclosure placeholder")
    if channel == "mail":
        add("address", "Mailing address of record", c.get("mail"),
            "recorded" if c.get("mail") else "record a mailing address from a public record")
        if body is not None:
            low = body.lower()
            add("from", "Says who it's from", "[company name]" in low or _identity(body),
                "present" if ("[company name]" in low or _identity(body)) else
                "add your name and company")
            oo = "opt-out" in low or "opt out" in low or "stop hearing" in low
            add("opt_out", "Opt-out line", oo, "present" if oo else "add how to opt out")
    elif channel == "email":
        em = crm.norm_email(c.get("email"))
        add("address", "Valid email address", em, "valid" if em else "no valid email")
        postal = booking.address(db, tenant_id)
        add("postal", "CAN-SPAM postal address", postal,
            "set" if postal else "type your mailing address once (sales kit card, ADR-185)")
        unsub = len(os.environ.get("UNSUBSCRIBE_SECRET") or "") >= 32 and bool(
            os.environ.get("PUBLIC_BASE_URL"))
        add("unsubscribe", "Unsubscribe links can be made", unsub,
            "ready" if unsub else "needs UNSUBSCRIBE_SECRET and PUBLIC_BASE_URL in Railway")
        if body is not None:
            has = ("{unsubscribe_url}" in body or "/u/" in body) and (
                "{postal_address}" in body or (postal and postal in body))
            add("footer", "Footer: postal address and unsubscribe link", has,
                "present" if has else "add " + DISCLOSURES["email_footer"])
        if subject is not None:
            bad = bool(re.match(r"\s*(re|fw|fwd)\s*:", subject, re.I)) or not subject.strip()
            add("subject", "Honest subject line", not bad,
                "ok" if not bad else "the subject can't be empty or pretend to be a reply")
    else:  # text, call, ai_call
        ph = crm.norm_phone(c.get("phone"))
        add("phone", "Phone number", ph, "valid" if ph else "no valid phone number")
        ok, why = dnc_fresh(c, now.date())
        add("dnc", "National and PA Do-Not-Call check", ok, why)
        if not ignore_time:
            ok, why = in_hours(tz_for(c, lead), now)
            add("hours", "8 a.m. to 9 p.m. their time", ok, why)
        if body is not None:
            add("identity", "Says who is calling and from which company", _identity(body),
                "present" if _identity(body) else "start with: " + DISCLOSURES["call_opening"])
        if channel == "text":
            ok, why = consent_ok(c)
            add("consent", "Written consent to text", ok, why)
            add("a2p", "10DLC / A2P-registered sending number", st["a2p_registered"],
                f"registered: {st['a2p_campaign']}" if st["a2p_registered"] else
                "finish 10DLC brand and campaign registration, then record it here")
            if body is not None:
                has = "stop" in body.lower()
                add("stop_words", "STOP wording", has,
                    "present" if has else "add: " + DISCLOSURES["text_stop"])
        if channel == "ai_call":
            ok, why = consent_ok(c)
            add("consent", "Written consent to an artificial-voice call", ok, why)
            add("lawyer", "A lawyer reviewed AI calls (FCC: AI voice is artificial voice "
                "under the TCPA)", st["ai_voice_lawyer_ok"],
                st["ai_voice_note"] if st["ai_voice_lawyer_ok"] else
                f"blocked until a lawyer reviews AI-voice calling {LAWYER}")
            if body is not None:
                has = "artificial" in body.lower() or "AI VOICE" in body.upper()
                add("ai_disclosure", "AI-voice disclosure", has,
                    "present" if has else "add: " + DISCLOSURES["ai_voice"])
    blocked = [f"{x['label']}: {x['why']}" for x in checks if not x["ok"]]
    return {"ok": not blocked, "channel": channel, "checks": checks, "blocked_by": blocked}


def _find(db, tenant_id, lead_id: str, contact_id: str) -> tuple[dict, dict]:
    lead = next((re_hub._lead(r) for r in re_hub._rows(db, tenant_id)
                 if r.key == f"{re_hub.LEAD_KEY}{lead_id}"), None)
    if lead is None:
        raise KeyError(lead_id)
    t = next((json.loads(r.content) for r in re_skip._rows(db, tenant_id)
              if r.key == f"{re_skip.TRACE_KEY}{lead_id}"), None)
    c = next((x for x in (t or {}).get("contacts", []) if x["id"] == contact_id), None)
    if c is None:
        raise KeyError(contact_id)
    return lead, c


def check(db, tenant_id, user_id, lead_id: str, contact_id: str, channel: str,
          body: str | None = None, subject: str | None = None,
          now: datetime | None = None) -> dict:
    """The gate, with its audit record. Who and what, never the number or address itself."""
    lead, c = _find(db, tenant_id, lead_id, contact_id)
    out = evaluate(db, tenant_id, lead, c, channel, body, subject, now)
    db.add(AuditEvent(tenant_id=tenant_id, actor_user_id=user_id, action="re.gate_checked",
                      entity_type="Tenant", entity_id=tenant_id,
                      data={"lead_id": lead_id, "contact_id": contact_id,
                            "address": lead["address"], "channel": channel,
                            "ok": out["ok"], "blocked_by": out["blocked_by"]}))
    db.flush()
    out["lead"] = {"id": lead_id, "address": lead["address"]}
    out["contact"] = {"id": contact_id, "name": c["name"], "kind": c.get("kind") or
                      "consumer"}
    return out


def is_opt_out(text: str) -> bool:
    """'STOP', 'please stop', "don't call me", 'remove me from your list'... A whole short
    reply of one stop word counts; the clear words count anywhere."""
    low = " ".join(re.sub(r"[^a-z' -]", " ", (text or "").lower().replace("\u2019", "'"))
                   .split())
    if low.strip(" .!") in OPT_OUT_PHRASES:
        return True
    words = set(low.split())
    if words & {"stop", "stopall", "unsubscribe", "optout", "revoke"}:
        return True
    return any(p in low for p in OPT_OUT_PHRASES if " " in p or "'" in p or "-" in p)


def cleared(db, tenant_id, lead: dict, c: dict) -> bool:
    """For the pipeline board: may this contact be reached on at least one channel now,
    leaving out the time of day?"""
    return any(evaluate(db, tenant_id, lead, c, ch, ignore_time=True)["ok"]
               for ch in ("mail", "call", "email", "text"))


def opt_out(db, tenant_id, user_id, lead_id: str, contact_id: str, text: str = "",
            how: str = "said so") -> dict:
    """Immediate and permanent: the phone and email go on the suppression list for every
    channel, the lead gets a 'dead' outcome, and it's audited."""
    from . import re_pipeline

    if text and not is_opt_out(text):
        return {"opted_out": False, "why": "that reply doesn't read as an opt-out; if they "
                "asked to stop, press Opt out"}
    lead, c = _find(db, tenant_id, lead_id, contact_id)
    added = 0
    for a in (crm.norm_phone(c.get("phone")), crm.norm_email(c.get("email")),
              mail_key(c.get("mail"))):
        if a and not crm.is_suppressed(db, tenant_id, "all", a):
            from .models import Suppression

            db.add(Suppression(tenant_id=tenant_id, channel="all",
                               value_hash=crm.address_hash(a), reason="re_opt_out"))
            added += 1
    re_pipeline.log_outcome(db, tenant_id, user_id, {
        "lead_id": lead_id, "kind": "dead", "channel": "other",
        "note": f"{c['name']} opted out ({how})"})
    db.add(AuditEvent(tenant_id=tenant_id, actor_user_id=user_id, action="re.opt_out",
                      entity_type="Tenant", entity_id=tenant_id,
                      data={"lead_id": lead_id, "contact_id": contact_id, "how": how[:100],
                            "suppressed": added}))
    db.flush()
    return {"opted_out": True, "suppressed": added, "address": lead["address"]}


def log(db, tenant_id, limit: int = 30) -> list[dict]:
    rows = db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id,
        AuditEvent.action.in_(("re.gate_checked", "re.opt_out", "re.gate_settings"))).order_by(
        AuditEvent.created_at.desc()).limit(limit)).all()
    return [{"at": r.created_at.isoformat(timespec="seconds"), "action": r.action,
             **{k: v for k, v in (r.data or {}).items() if k != "contact_id"}} for r in rows]


def overview(db, tenant_id) -> dict:
    return {"settings": settings(db, tenant_id), "registry": registry(),
            "channels": [{"key": k, "label": v} for k, v in CHANNELS.items()],
            "disclosures": DISCLOSURES, "log": log(db, tenant_id),
            "rules": [
                "Every outbound passes this gate first. A failed check blocks it and says "
                "why; every decision is in the log.",
                "Opt-outs ('stop', 'don't call', 'remove me', unsubscribe) are immediate "
                "and permanent for every channel.",
                "Calls and texts: 8 a.m. to 9 p.m. in the recipient's time zone, after a "
                "National and PA Do-Not-Call check in the last 31 days.",
                "Texts: written consent on record and a 10DLC/A2P-registered number.",
                "AI-voice calls: only with written consent and a lawyer's review; cold "
                "consumers get a person dialing or a letter, never an AI call.",
                f"All legal wording is a placeholder: {LAWYER}"]}

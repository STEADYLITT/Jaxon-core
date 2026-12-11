"""ADR-201: the call sheet, and texts and AI-voice calls through Twilio, each with a yes.

The call sheet comes first. Steady or Akeem dial by hand and log what happened:
- one ranked list: callbacks due first, then the best leads;
- per row: the owner, phone, property facts, the compliance gate for a call right now,
  the script, answers to common objections, disposition buttons, a note and a callback
  time;
- "Do not call" from the sheet is an opt-out on every channel at once.

Texts and AI-voice calls go out through Twilio, and only like this:
- the owner turns each on (the kill switch) and sets a per-day cap; both start off;
- each one passes the gate when asked for and again right before it goes (consent and
  A2P registration for texts; consent plus a lawyer's review for AI voice, because the
  FCC treats AI voices as artificial voice under the TCPA; DNC; 8 a.m. to 9 p.m. their
  time; Global Stop);
- each one waits in Approvals showing exactly who, what and when;
- without TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER it is a labelled
  MOCK: nothing leaves.

For cold consumers the default is a person dialing, or a letter, never an AI call.
"""

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from . import crm, flip, re_gate, re_hub, re_outreach, re_skip
from .models import MemoryRecord

SETTINGS_KEY = "re:dial"
CALL_KEY = "re:call:"
DIALED_KEY = "re:dialed:"
MAX_TEXTS = 200
MAX_AI_CALLS = 50
SENDS = {"text": "Text message", "ai_call": "AI-voice call"}
DISPOSITIONS = {
    "no_answer": "No answer",
    "voicemail": "Left voicemail",
    "not_interested": "Talked: not interested",
    "callback": "Call back later",
    "interested": "Interested",
    "appointment": "Appointment set",
    "wrong_number": "Wrong number",
    "do_not_call": "Asked not to be called (opt out)",
}
CONNECTED = ("not_interested", "callback", "interested", "appointment")
OBJECTIONS = [
    ("I'm not interested.", "Understood. Can I ask, is that not now, or not ever? If it "
     "ever changes, I'm the person to call. Thanks for your time."),
    ("How did you get my number?", "From public property records and a phone lookup for "
     "the owner of the address. If you'd like, I'll take your number off our list right "
     "now."),
    ("Your offer will be too low.", "That's fair to ask. We buy as-is for cash, so our "
     "offer is usually below a fixed-up listing price. Listing with an agent may get you "
     "more. I can show you the numbers so you can decide."),
    ("I need to talk to my family.", "Of course. When would be a good time for me to call "
     "back? I'll put it on my calendar."),
    ("I'm going to list with an agent.", "That may get you the most money. If it doesn't "
     "sell, or you'd rather skip repairs and showings, keep my number."),
    ("Is this a scam?", "Fair question. I'm [YOUR NAME] with [COMPANY NAME]; you can look "
     "us up, and nothing happens without a written contract you can have a lawyer read."),
    ("Stop calling me.", "Understood, I'm taking you off our list now. Sorry to bother "
     "you. (Press 'Do not call'.)"),
]
DEFAULTS = {"texts_on": False, "ai_calls_on": False, "texts_per_day": 0,
            "ai_calls_per_day": 0}


def _now() -> datetime:
    return datetime.now(UTC)


def _records(db, tenant_id, prefix: str):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{prefix}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _put(db, tenant_id, user_id, key: str, body: dict, old=None) -> None:
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact", key=key,
                        impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body), supersedes_id=old.id if old else None))


# --- the kill switch and caps (owner only) ---

def settings(db, tenant_id) -> dict:
    rows = _records(db, tenant_id, SETTINGS_KEY)
    rows = [r for r in rows if r.key == SETTINGS_KEY]
    return {**DEFAULTS, **(json.loads(rows[-1].content) if rows else {})}


def set_settings(db, tenant_id, user_id, raw: dict) -> dict:
    st = settings(db, tenant_id)
    for k in ("texts_on", "ai_calls_on"):
        if k in raw:
            st[k] = bool(raw[k])
    for k, top in (("texts_per_day", MAX_TEXTS), ("ai_calls_per_day", MAX_AI_CALLS)):
        if k in raw:
            try:
                v = int(raw[k] or 0)
            except (TypeError, ValueError):
                raise flip.Refused(f"{k.replace('_', ' ')}: a whole number") from None
            if not 0 <= v <= top:
                raise flip.Refused(f"{k.replace('_', ' ')}: 0 to {top}")
            st[k] = v
    if st["texts_on"] and not st["texts_per_day"]:
        raise flip.Refused("set a texts-per-day cap before turning texts on")
    if st["ai_calls_on"] and not st["ai_calls_per_day"]:
        raise flip.Refused("set an AI-calls-per-day cap before turning AI calls on")
    old = next((r for r in _records(db, tenant_id, SETTINGS_KEY) if r.key == SETTINGS_KEY),
               None)
    _put(db, tenant_id, user_id, SETTINGS_KEY, st, old)
    db.flush()
    return st


def mode() -> str:
    from .connectors import telephony

    return "LIVE" if telephony.configured() else "MOCK"


def dialed(db, tenant_id, day: str | None = None) -> list[dict]:
    out = [json.loads(r.content) for r in _records(db, tenant_id, DIALED_KEY)]
    return [x for x in out if day is None or x["date"] == day]


def used_today(db, tenant_id, channel: str, today: str | None = None) -> int:
    today = today or _now().date().isoformat()
    return sum(1 for x in dialed(db, tenant_id, today) if x["channel"] == channel)


# --- the call sheet ---

def calls(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in _records(db, tenant_id, CALL_KEY)]


def _facts(lead: dict) -> list[str]:
    a = lead.get("analysis") or {}
    out = [x for x in (
        f"Price {lead['price']:,}" if lead.get("price") else "",
        f"ARV {lead['arv']:,}" + (" (estimate)" if lead.get("arv_is") else "")
        if lead.get("arv") else "",
        f"Rehab {lead['rehab']:,}" if lead.get("rehab") is not None else "",
        f"Max offer (70% rule) {a['mao_70']:,}" if a.get("mao_70") else "",
        f"Sale date {lead['sale_date']}" if lead.get("sale_date") else "",
        "Lists: " + ", ".join(lead.get("sources") or []) if lead.get("sources") else "")
        if x]
    return out


def sheet(db, tenant_id, now: datetime | None = None) -> list[dict]:
    now = now or _now()
    today = now.date()
    leads = {ld["id"]: ld for ld in (re_hub._lead(r) for r in re_hub._rows(db, tenant_id))}
    log = calls(db, tenant_id)
    rows = []
    for t in re_skip.board(db, tenant_id, today)["queue"]:
        lead = leads.get(t["lead_id"])
        if lead is None or lead["status"] == "dismissed":
            continue
        for c in t["contacts"]:
            if not c.get("phone"):
                continue
            mine = [x for x in log if x["contact_id"] == c["id"] and x["lead_id"] == lead["id"]]
            last = mine[-1] if mine else None
            if last and last["disposition"] in ("do_not_call", "wrong_number"):
                continue
            gate = re_gate.evaluate(db, tenant_id, lead, c, "call", now=now)
            due = bool(last and last.get("callback_at")
                       and last["callback_at"] <= now.isoformat(timespec="minutes"))
            rows.append({
                "lead_id": lead["id"], "contact_id": c["id"], "name": c["name"],
                "phone": c["phone"], "dial": crm.norm_phone(c["phone"]) or "",
                "address": lead["address"], "kind": c.get("kind"),
                "score": re_hub.score(lead, today)[0], "facts": _facts(lead),
                "gate": {"ok": gate["ok"], "blocked_by": gate["blocked_by"]},
                "script": re_outreach.call_script(re_outreach._kind(lead), lead["address"],
                                                  c["name"]),
                "last": last, "tries": len(mine), "callback_due": due,
                "callback_at": last.get("callback_at") if last else None})
    rows.sort(key=lambda r: (not r["callback_due"], not r["gate"]["ok"], -r["score"]))
    return rows


def log_call(db, tenant_id, user_id, raw: dict) -> dict:
    from . import re_pipeline

    disp = str(raw.get("disposition") or "")
    if disp not in DISPOSITIONS:
        raise flip.Refused("disposition: " + ", ".join(DISPOSITIONS))
    lead_id, contact_id = str(raw.get("lead_id") or ""), str(raw.get("contact_id") or "")
    lead, c = re_gate._find(db, tenant_id, lead_id, contact_id)
    if disp not in ("wrong_number", "do_not_call"):
        g = re_gate.evaluate(db, tenant_id, lead, c, "call", ignore_time=True)
        if not g["ok"]:
            raise flip.Refused("this number may not be called: " + "; ".join(g["blocked_by"]))
    cb = str(raw.get("callback_at") or "").strip()
    if disp == "callback":
        try:
            cb = datetime.fromisoformat(cb).isoformat(timespec="minutes")
        except ValueError:
            raise flip.Refused("callback time: like 2026-12-08T10:00") from None
    else:
        cb = ""
    e = {"id": uuid.uuid4().hex[:12], "lead_id": lead_id, "contact_id": contact_id,
         "address": lead["address"], "name": c["name"], "disposition": disp,
         "note": " ".join(str(raw.get("note") or "").split())[:500], "callback_at": cb or None,
         "at": _now().isoformat(timespec="seconds")}
    _put(db, tenant_id, user_id, f"{CALL_KEY}{e['id']}", e)
    if disp == "do_not_call":
        re_gate.opt_out(db, tenant_id, user_id, lead_id, contact_id, how="said so on a call")
    elif disp in CONNECTED or disp == "voicemail":
        re_pipeline.log_outcome(db, tenant_id, user_id, {
            "lead_id": lead_id, "kind": "sent", "channel": "call",
            "note": f"call: {DISPOSITIONS[disp]}"})
        if disp == "appointment":
            re_pipeline.log_outcome(db, tenant_id, user_id, {
                "lead_id": lead_id, "kind": "appointment", "channel": "call",
                "note": e["note"] or "set on a call"})
    db.flush()
    return e


# --- texts and AI-voice calls: each one through Approvals ---

def _allowed(db, tenant_id, channel: str, lead, c, body: str, now=None) -> None:
    st = settings(db, tenant_id)
    on, cap = {"text": (st["texts_on"], st["texts_per_day"]),
               "ai_call": (st["ai_calls_on"], st["ai_calls_per_day"])}[channel]
    if not on:
        raise flip.Refused(f"{SENDS[channel]}s are switched off (owner's kill switch)")
    if used_today(db, tenant_id, channel) >= cap:
        raise flip.Refused(f"today's cap of {cap} {SENDS[channel].lower()}s is used up")
    g = re_gate.evaluate(db, tenant_id, lead, c, channel, body=body, now=now)
    if not g["ok"]:
        raise flip.Refused("blocked by the compliance gate: " + "; ".join(g["blocked_by"]))


def request(db, tenant_id, writer, raw: dict) -> dict:
    from .runs import CommandError, create_run

    channel = str(raw.get("channel") or "")
    if channel not in SENDS:
        raise flip.Refused("channel: text or ai_call")
    body = str(raw.get("body") or "").strip()
    if not body:
        raise flip.Refused("write the exact words first")
    if channel == "text" and len(body) > 480:
        raise flip.Refused("a text can be 480 characters at most")
    lead_id, contact_id = str(raw.get("lead_id") or ""), str(raw.get("contact_id") or "")
    lead, c = re_gate._find(db, tenant_id, lead_id, contact_id)
    _allowed(db, tenant_id, channel, lead, c, body)
    title = f"{SENDS[channel]} to {c['name']} about {lead['address']}"
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "BUILD", "objective": title[:300],
            "idempotency_key": f"re-dial-{uuid.uuid4().hex}", "business_id": None},
            first_task={"kind": "re_dial", "title": title[:200], "tool_scope": [],
                        "input": {"channel": channel, "lead_id": lead_id,
                                  "contact_id": contact_id, "body": body}})
    except CommandError as e:
        db.rollback()
        raise flip.Refused(e.message) from None
    return {"run_id": str(run.id), "how": "Waiting for your yes in Approvals. It shows "
            "exactly who, what and when. The gate is checked again right before it goes."}


def _last4(phone: str | None) -> str:
    digits = "".join(ch for ch in phone or "" if ch.isdigit())
    return f"…{digits[-4:]}" if digits else "no number"


def dial_handler(ctx):
    """Worker: one approved text or AI-voice call. Adds rows only (never edits memory)."""
    from .connectors import telephony
    from .policy import Action, Category
    from .worker import TaskResult
    from .worker_errors import NonRetryableError

    inp = ctx.input or {}
    channel, body = inp["channel"], inp["body"]
    with ctx.db_session() as db:
        try:
            lead, c = re_gate._find(db, ctx.tenant_id, inp["lead_id"], inp["contact_id"])
            _allowed(db, ctx.tenant_id, channel, lead, c, body)
        except (KeyError, flip.Refused) as e:
            raise NonRetryableError(str(e)) from None
        db.rollback()
    when = "right after your yes, if it is still 8 a.m. to 9 p.m. their time"
    desc = (f"{SENDS[channel]} to {c['name']} ({_last4(c.get('phone'))}) about "
            f"{lead['address']}, {when}. Words: \"{body}\"")
    ctx.authorize(Action(Category.OUTBOUND_CAMPAIGN, desc[:900], channel=channel,
                         target=f"re:{inp['lead_id']}"))
    with ctx.db_session() as db:  # again: an opt-out or the clock may have moved
        try:
            lead, c = re_gate._find(db, ctx.tenant_id, inp["lead_id"], inp["contact_id"])
            _allowed(db, ctx.tenant_id, channel, lead, c, body)
        except (KeyError, flip.Refused) as e:
            raise NonRetryableError(f"not sent: {e}") from None
        if telephony.configured():
            tw = telephony.twilio()
            ref = tw.sms(c["phone"], body) if channel == "text" else tw.call(c["phone"], body)
            backend = "twilio"
        else:
            ref, backend = f"mock-{channel}-{uuid.uuid4().hex[:10]}", "mock"
        today = _now().date().isoformat()
        rec = {"id": uuid.uuid4().hex[:12], "channel": channel, "lead_id": inp["lead_id"],
               "contact_id": inp["contact_id"], "address": lead["address"], "date": today,
               "backend": backend, "ref": ref, "at": _now().isoformat(timespec="seconds")}
        _put(db, ctx.tenant_id, None, f"{DIALED_KEY}{ctx.run_id}", rec)
        from . import re_pipeline

        re_pipeline.log_outcome(db, ctx.tenant_id, None, {
            "lead_id": inp["lead_id"], "kind": "sent",
            "channel": "text" if channel == "text" else "call",
            "note": f"{SENDS[channel]} sent by Jackson ({backend})"})
        db.commit()
    return TaskResult({"channel": channel, "sent": True, "connector": backend})


def overview(db, tenant_id, now: datetime | None = None) -> dict:
    today = (now or _now()).date().isoformat()
    st = settings(db, tenant_id)
    return {"mode": mode(), "settings": st, "sheet": sheet(db, tenant_id, now),
            "dispositions": [{"key": k, "label": v} for k, v in DISPOSITIONS.items()],
            "objections": [{"q": q, "a": a} for q, a in OBJECTIONS],
            "log": list(reversed(calls(db, tenant_id)))[:30],
            "sent": list(reversed(dialed(db, tenant_id)))[:30],
            "today": {"texts": used_today(db, tenant_id, "text", today),
                      "ai_calls": used_today(db, tenant_id, "ai_call", today)},
            "rules": [
                "People dial from this sheet. Each row shows whether the call gate passes "
                "right now (DNC in the last 31 days, 8 a.m. to 9 p.m. their time, not opted "
                "out, Global Stop off).",
                "Texts need written consent and your 10DLC/A2P registration; AI-voice calls "
                "need written consent and a lawyer's review. Both start switched off, have a "
                "per-day cap, and each one waits for your yes in Approvals.",
                "For cold consumers: a person dials, or send a letter. Never an AI call.",
                "'Do not call' is an opt-out on every channel, for good."],
            "date": today}


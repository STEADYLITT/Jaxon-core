"""ADR-248: the Sales team (the Sales leg), every piece switched off.

Jackson's Sales leg as ten named agents: a Sales Manager and nine workers. Much of the
work already exists and stays exactly as it is; this file is a coordinating layer over it:
- Cold Emailer = the Make It Command 3-email sequence drafts (make_it_sales, ADR-244).
- Reply Sorter and Reply Writer = make_it_sales.handle_reply, fed by the n8n workflows
  sales-instantly-poll / sales-instantly-replies (event sales.reply, ADR-244/245). They run
  when those workflows run; the switches here don't change them.
- Call Booker and Call Prep read the CRM (Contact) and use the booking link and mailing
  address Steady saved (booking, ADR-184/185) and the consult questions (consult_kit,
  ADR-178).
- Checkout Sender uses the payment link Jackson already knows (payments.checkout_for,
  ADR-141). It reads only what's saved; it never asks Whop or creates a product.

New here:
- `clean()` (Lead Cleaner): which new leads are opted out, have a bad email or repeat a
  company. Opt-outs and bad emails are always left out of a lead list, switch or not.
- `build_list()` (Lead List Builder): clean new leads from the CRM into one held lead-list
  draft for Steady to upload to Instantly himself.
- `nudges()`, `briefs()`, `checkouts()`: email drafts and held call briefs in Preview.
- `report()` (Sales Manager): read-only numbers from the CRM, and a "pause" suggestion by
  Jackson's own rule below.

Every output is a draft in Preview or a read-only report. Email drafts can't be posted
(the content routes refuse email: email_is_yours); lead lists and briefs are held, so they
can't be approved at all. Nothing is sent, called, texted, charged or posted.

Switches (MemoryRecord `sales_team:switch:<agent>`) are OFF until Steady turns one on.
The weekday n8n run (`sales-run`, event `sales.run`) does nothing unless the Sales Manager
is on, and then only the pieces whose agents are on. "Run once now" runs every piece once,
on his press, whatever the switches say.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from .models import Business, Contact, ContentItem, MemoryRecord, Suppression

TAG = "ADR-248"
PREFIX = "Sales team"
SWITCH = "sales_team:switch:"
BUSINESS = "Steady Ventures"  # the LLC; Make It Command is its brand (make_it_sales)

# Jackson's rules (not a vendor's): change them here.
DAILY_CAP = 30  # leads per list: Instantly's slow-ramp guide, about 30 a day per inbox
NUDGE_AFTER_DAYS = 2  # interested or asked, no call booked after this many days -> nudge
PAUSE_MIN_REPLIES = 10  # don't judge a campaign on fewer replies than this
PAUSE_SHARE = 0.5  # half or more of the replies are STOP / not interested -> suggest pause


class Refused(ValueError):
    pass


# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = it can't be switched on here).
# via: "n8n" = it already runs through an n8n workflow, not through this switch.

AGENTS = [
    {"key": "lead", "name": "Sales Manager", "brain": "AI",
     "job": "Reads the CRM and reports new leads, replies, opt-outs, booked calls and "
            "proposals; suggests pausing the campaign when most replies are STOP or not "
            "interested (Jackson's rule). It can't pause Instantly itself.",
     "auto": "Every weekday at 9 AM (n8n workflow sales-run) runs the pieces whose agents "
             "are on and logs the day's numbers.",
     "keys": [], "needs": ["the n8n workflow sales-run installed and turned on"]},
    {"key": "lead_list_builder", "name": "Lead List Builder", "brain": "Automation",
     "job": f"Takes up to {DAILY_CAP} clean new Steady Ventures leads from your CRM (by "
            "business type and town if you say) and puts them in one lead-list draft for "
            "you to upload to Instantly.",
     "auto": f"Each weekday makes one lead list of up to {DAILY_CAP} leads not on an "
             "earlier list.",
     "keys": ["INSTANTLY_API_KEY"],
     "needs": ["Instantly connected to Jackson (not set) to pull more leads when your list "
               "runs out"]},
    {"key": "lead_cleaner", "name": "Lead Cleaner", "brain": "Automation",
     "job": "Checks new leads for past opt-outs, bad emails and repeat companies. Opt-outs "
            "and bad emails never go on a lead list, switch or not; it never deletes a "
            "contact.",
     "auto": "Adds its counts to the day's numbers.", "keys": [], "needs": []},
    {"key": "cold_emailer", "name": "Cold Emailer", "brain": "Automation",
     "job": "The 3-email Make It Command sequence (day 1, 3, 8) as drafts in Preview. You "
            "load it into Instantly and Instantly sends it; Jackson never sends email.",
     "auto": None, "keys": ["INSTANTLY_API_KEY"],
     "needs": ["an Instantly account connected to Jackson (INSTANTLY_API_KEY not set)",
               "sending domains with warmed inboxes",
               "your booking link and mailing address in the drafts"]},
    {"key": "reply_sorter", "name": "Reply Sorter", "brain": "AI", "via": "n8n",
     "job": "Sorts each Instantly reply (interested, question, not now, STOP, bounce...), "
            "files it in the CRM and opts out STOP, not interested and bounces for good.",
     "auto": None, "keys": ["JACKSON_N8N_KEY"],
     "needs": ["runs through the n8n workflow sales-instantly-poll (or "
               "sales-instantly-replies), not this switch",
               "your Instantly login in n8n"]},
    {"key": "reply_writer", "name": "Reply Writer", "brain": "AI", "via": "n8n",
     "job": "Drafts an answer in Preview for each interested lead or question, with your "
            "booking link. Press Improve in Preview to have Claude rewrite one. You send it "
            "from Instantly's inbox.",
     "auto": None, "keys": ["ANTHROPIC_API_KEY"],
     "needs": ["runs with the Reply Sorter (n8n), not this switch",
               "sending by itself isn't built: you answer from Instantly"]},
    {"key": "call_booker", "name": "Call Booker", "brain": "Automation",
     "job": f"Drafts a short follow-up with your booking link for anyone who said "
            f"interested or asked a question {NUDGE_AFTER_DAYS}+ days ago and hasn't "
            "booked. One per person.",
     "auto": "Each weekday drafts the follow-ups that are due.",
     "keys": ["GHL_API_KEY"],
     "needs": ["GoHighLevel (not connected) for the calendar, reminders and no-show "
               "follow-ups"]},
    {"key": "call_prep", "name": "Call Prep", "brain": "AI",
     "job": "A one-page brief for each booked call (CRM stage: meeting): who they are, what "
            "they said, what to pitch and the consult questions. Held in Preview, never "
            "sent.",
     "auto": "Each weekday writes the briefs for newly booked calls.", "keys": [],
     "needs": ["reading their website isn't wired (Apify costs per run): the brief uses "
               "what's in the CRM, so look at their site yourself"]},
    {"key": "checkout_sender", "name": "Checkout Sender", "brain": "Automation",
     "job": "Drafts a payment-link email for each lead at the proposal stage, using the "
            "checkout link Jackson has for Steady Ventures. It never charges anyone or marks "
            "a deal won.",
     "auto": "Each weekday drafts the payment-link emails that are due.",
     "keys": ["WHOP_API_KEY"],
     "needs": ["a checkout link for Steady Ventures (More > Payments)",
               "you mark the deal won when the money shows up"]},
    {"key": "callback_caller", "name": "Callback Caller", "brain": "AI voice",
     "job": "Would call back only people with written call consent on file. Off: no calls "
            "are made from Jackson.",
     "auto": None,
     "keys": ["RETELL_API_KEY", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
              "TWILIO_FROM_NUMBER"],
     "needs": ["a Retell account (not connected)",
               "written call consent on file for each person (none is called without it)",
               "your yes before any call"]},
]
BY_KEY = {a["key"]: a for a in AGENTS}
PIECES = {"lead_list_builder": "list", "lead_cleaner": "clean", "call_booker": "nudge",
          "call_prep": "brief", "checkout_sender": "checkout"}
AGENT_OF = {"lead_list": "lead_list_builder", "nudge": "call_booker", "brief": "call_prep",
            "checkout": "checkout_sender"}

HELD = {
    "lead_list": "a lead list, not an email: upload it to Instantly yourself",
    "brief": "a call brief for you: read it before the call, it is never sent",
}


# --- switches -----------------------------------------------------------------------------

def _switch_rows(db, tenant_id) -> dict[str, MemoryRecord]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{SWITCH}%"),
        MemoryRecord.status == "active")).all()
    return {r.key.removeprefix(SWITCH): r for r in rows}


def switches(db, tenant_id) -> dict[str, bool]:
    """Every agent's switch; no row = OFF."""
    rows = _switch_rows(db, tenant_id)
    out = {}
    for a in AGENTS:
        r = rows.get(a["key"])
        try:
            out[a["key"]] = bool(r is not None and json.loads(r.content).get("on") is True)
        except (ValueError, AttributeError):
            out[a["key"]] = False
    return out


def can_switch(agent: dict) -> bool:
    return agent["auto"] is not None


def set_switch(db, tenant_id, user_id, key: str, on: bool) -> bool:
    agent = BY_KEY.get(key)
    if agent is None:
        raise Refused(f"no agent '{key[:40]}' on the Sales team")
    if on and not can_switch(agent):
        raise Refused(f"{agent['name']} can't be switched on here: "
                      + "; ".join(agent["needs"]))
    old = _switch_rows(db, tenant_id).get(key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{SWITCH}{key}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps({"on": bool(on)}),
                        supersedes_id=old.id if old is not None else None))
    return bool(on)


def keys(agent: dict) -> list[dict]:
    """Which keys this agent would use: present or missing. Never the values."""
    return [{"name": k, "set": bool(os.environ.get(k, "").strip())} for k in agent["keys"]]


# --- reading the CRM ----------------------------------------------------------------------

def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def _contacts(db, tenant_id, bid, stages: tuple[str, ...] | None = None) -> list[Contact]:
    q = select(Contact).where(Contact.tenant_id == tenant_id, Contact.business_id == bid)
    if stages:
        q = q.where(Contact.stage.in_(stages))
    return list(db.scalars(q.order_by(Contact.created_at, Contact.id)).all())


def _opted_out(db, tenant_id) -> set[str]:
    return set(db.scalars(select(Suppression.value_hash).where(
        Suppression.tenant_id == tenant_id, Suppression.channel.in_(("email", "all")))).all())


def _email(c: Contact) -> str | None:
    from .crm import norm_email

    return norm_email(c.email)


def _is_out(c: Contact, out: set[str]) -> bool:
    from .crm import address_hash

    e = _email(c)
    return e is not None and address_hash(e) in out


def _first(c: Contact) -> str:
    return (c.name or "").strip().split(" ")[0] or "there"


def _who(c: Contact) -> str:
    return " ".join((c.company or c.name or _email(c) or "a lead").split())[:80]


REPLY_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}) cold email reply \((.+?)\) \[[0-9a-f]+\]"
                        r"(?::\s*(.*))?$")


def replies(c: Contact) -> list[tuple[date, str, str]]:
    """The cold-email replies make_it_sales filed in the contact's notes:
    (day, kind, their words)."""
    from .make_it_sales import LABEL

    kind_of = {v: k for k, v in LABEL.items()}
    out = []
    for line in (c.notes or "").splitlines():
        m = REPLY_LINE.match(line.strip())
        if m and m.group(2) in kind_of:
            try:
                day = date.fromisoformat(m.group(1))
            except ValueError:
                continue
            out.append((day, kind_of[m.group(2)], m.group(3) or ""))
    return out


def _fill(db, tenant_id, body: str) -> str:
    """Steady's saved booking link and mailing address, if he saved them. Otherwise the
    placeholders stay and booking.fill puts them in when he saves them (ADR-184/185)."""
    from . import booking

    url, addr = booking.link(db, tenant_id), booking.address(db, tenant_id)
    if url:
        body = body.replace("{booking_link}", url)
    if addr:
        body = body.replace("{postal_address}", addr)
    return body


def _titles(db, tenant_id) -> set[str]:
    return set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"{PREFIX} %"))).all())


def _draft(db, tenant_id, bid, have: set[str], title: str, body: str, kind: str,
           piece: str, note: str, to: str | None = None, extra: dict | None = None) -> bool:
    if title in have:
        return False
    review = {"passed": piece not in HELD, "template": True, "team": "sales",
              "agent": piece, "note": note, **(extra or {})}
    if to:
        review["to"] = to
    if piece in HELD:
        review["held"] = HELD[piece]
    db.add(ContentItem(tenant_id=tenant_id, business_id=bid, channel="email", kind=kind,
                       title=title[:300], body=body, hashtags=[], assets=[],
                       status="in_review", review=review))
    have.add(title)
    return True


# --- Lead Cleaner and Lead List Builder ---------------------------------------------------

def _company_key(c: Contact) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (c.company or "").lower()).strip()


def clean(db, tenant_id, bid=None) -> dict:
    """Lead Cleaner: new leads (CRM stage new) sorted into ready / opted out / bad email /
    repeat company. Reads only; never deletes or changes a contact."""
    b = None if bid is not None else _biz(db, tenant_id)
    bid = bid if bid is not None else (b.id if b else None)
    if bid is None:
        return {"checked": 0, "ready": [], "opted_out": 0, "bad_email": 0, "duplicates": 0}
    out = _opted_out(db, tenant_id)
    ready, seen = [], set()
    n_out = n_bad = n_dup = 0
    rows = _contacts(db, tenant_id, bid, ("new",))
    for c in rows:
        if _email(c) is None:
            n_bad += 1
        elif _is_out(c, out):
            n_out += 1
        elif _company_key(c) and _company_key(c) in seen:
            n_dup += 1
        else:
            if _company_key(c):
                seen.add(_company_key(c))
            ready.append(c)
    return {"checked": len(rows), "ready": ready, "opted_out": n_out, "bad_email": n_bad,
            "duplicates": n_dup}


def _listed(db, tenant_id) -> set[str]:
    ids: set[str] = set()
    for rv in db.scalars(select(ContentItem.review).where(
            ContentItem.tenant_id == tenant_id,
            ContentItem.title.like(f"{PREFIX} lead list %"))).all():
        ids.update(str(x) for x in (rv or {}).get("contact_ids", []))
    return ids


def build_list(db, tenant_id, industry: str | None = None, region: str | None = None,
               cap: int = DAILY_CAP, day: date | None = None) -> dict:
    """Lead List Builder: one held lead-list draft of clean new leads not on an earlier
    list. Returns {"listed": n, "title": ...}."""
    b = _biz(db, tenant_id)
    if b is None:
        return {"listed": 0, "title": None, "why": f"no business named {BUSINESS}"}
    day = day or datetime.now(UTC).date()
    cap = max(1, min(int(cap or DAILY_CAP), 500))
    ind = " ".join((industry or "").split())[:100]
    reg = " ".join((region or "").split())[:16]
    title = f"{PREFIX} lead list {day.isoformat()}"
    if ind or reg:
        title += " · " + " ".join(x for x in (ind, reg.upper()) if x)
    have = _titles(db, tenant_id)
    if title in have:
        return {"listed": 0, "title": None, "why": "today's list is already in Preview"}
    done = _listed(db, tenant_id)
    pick = [c for c in clean(db, tenant_id, b.id)["ready"] if str(c.id) not in done
            and (not ind or ind.lower() in (c.industry or "").lower())
            and (not reg or reg.upper() == (c.region or "").upper())][:cap]
    if not pick:
        return {"listed": 0, "title": None, "why": "no new clean leads to list"}
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["email", "first_name", "company", "industry", "region", "source"])
    for c in pick:
        w.writerow([_email(c), _first(c) if c.name else "", c.company, c.industry,
                    c.region, c.source_ref])
    body = (f"LEAD LIST for the Make It Command cold email: {len(pick)} businesses "
            f"({day.isoformat()})\n\n"
            "Upload this to Instantly yourself (Instantly isn't connected to Jackson). "
            "Jackson left out past opt-outs, bad emails and repeat companies. Each first "
            "email needs one real detail about the business: add it per lead in Instantly "
            f"before anything sends. Keep to about {DAILY_CAP} a day per warmed inbox.\n\n"
            + buf.getvalue())
    _draft(db, tenant_id, b.id, have, title, body, "lead_list", "lead_list",
           "Lead list: nothing is emailed from Jackson. Upload it to Instantly yourself.",
           extra={"contact_ids": [str(c.id) for c in pick]})
    db.flush()
    return {"listed": len(pick), "title": title}


# --- Call Booker, Call Prep, Checkout Sender ----------------------------------------------

SIGN = "Steady\nMake It Command (Steady Ventures LLC)\n{postal_address}"


def _opt_out_line() -> str:
    from .make_it_sales import OPT_OUT

    return OPT_OUT


def nudges(db, tenant_id, today: date | None = None) -> int:
    """Call Booker: one follow-up draft with the booking link for each lead who said
    interested or asked a question NUDGE_AFTER_DAYS+ days ago and is still at 'replied'."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    today = today or datetime.now(UTC).date()
    have, out, made = _titles(db, tenant_id), _opted_out(db, tenant_id), 0
    for c in _contacts(db, tenant_id, b.id, ("replied",)):
        rs = replies(c)
        if not rs or _email(c) is None or _is_out(c, out):
            continue
        day, kind, _ = rs[-1]
        if kind not in ("interested", "question") or today - day < timedelta(
                days=NUDGE_AFTER_DAYS):
            continue
        title = f"{PREFIX} · booking follow-up to {_who(c)} [{str(c.id)[:8]}]"
        body = _fill(db, tenant_id, (
            "Subject: Quick follow-up\n\n"
            f"Hi {_first(c)},\n\n"
            "Following up on your reply. If a free 15-minute call still works for you, "
            "here's my calendar: {booking_link}\n\n"
            "If none of those times work, send me two that do.\n\n"
            + SIGN + "\n" + _opt_out_line()))
        made += _draft(db, tenant_id, b.id, have, title, body, "email", "nudge",
                       "Booking follow-up: check Instantly first; if they already booked, "
                       "reject this draft. Jackson never sends it.", to=_email(c))
    if made:
        db.flush()
    return made


def _questions() -> list[str]:
    from .consult_kit import QUESTIONS

    return [qs[0] for _section, _maps, qs in QUESTIONS if qs]


def briefs(db, tenant_id) -> int:
    """Call Prep: a held one-page brief for each lead at the 'meeting' stage."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    have, made = _titles(db, tenant_id), 0
    for c in _contacts(db, tenant_id, b.id, ("meeting",)):
        title = f"{PREFIX} · call brief for {_who(c)} [{str(c.id)[:8]}]"
        said = [f"- {d.isoformat()} ({k.replace('_', ' ')}): {w[:300] or '(no words)'}"
                for d, k, w in replies(c)]
        facts = [f"Name: {c.name}", f"Company: {c.company or '(not in the CRM)'}",
                 f"Email: {_email(c) or '(none)'}", f"Phone: {c.phone or '(none)'}",
                 f"Business type: {c.industry or '(not in the CRM)'}",
                 f"Region: {c.region or '(not in the CRM)'}",
                 f"Where the lead came from: {c.source_ref}"]
        body = (f"CALL BRIEF: {_who(c)} (Make It Command, free 15-minute call)\n\n"
                "WHO\n" + "\n".join(facts) + "\n\n"
                "WHAT THEY SAID\n" + ("\n".join(said) if said else
                                     "- Nothing filed from email replies.") + "\n\n"
                "WHAT TO PITCH\n"
                "- Make It Command builds websites, apps and simple AI tools for local "
                "businesses.\n"
                "- Start with the one thing you'd change first on their site or booking.\n"
                "- They get a written scope and price before any work starts.\n\n"
                "ASK\n" + "\n".join(f"- {q}" for q in _questions()) + "\n\n"
                "BEFORE THE CALL\n"
                "- Open their website and booking yourself: Jackson didn't read it.\n"
                "- After the call: the proposal template and the consult follow-up emails "
                "are on the sales kit card.")
        made += _draft(db, tenant_id, b.id, have, title, body, "call_brief", "brief",
                       "Call brief: for your eyes only, never sent.")
    if made:
        db.flush()
    return made


def checkouts(db, tenant_id) -> dict:
    """Checkout Sender: a payment-link email draft for each lead at 'proposal', from the
    checkout link Jackson already has saved. No link = no drafts, and it says why."""
    from .payments import checkout_for

    b = _biz(db, tenant_id)
    if b is None:
        return {"drafted": 0, "problem": f"no business named {BUSINESS}"}
    due = [c for c in _contacts(db, tenant_id, b.id, ("proposal",)) if _email(c)]
    if not due:
        return {"drafted": 0, "problem": None}
    found = checkout_for(db, tenant_id, b)  # saved links only: never asks Whop here
    url = found.get("url")
    if not url:
        return {"drafted": 0, "problem": found.get("error") or "no checkout link"}
    have, out, made = _titles(db, tenant_id), _opted_out(db, tenant_id), 0
    for c in due:
        if _is_out(c, out):
            continue
        title = f"{PREFIX} · payment link to {_who(c)} [{str(c.id)[:8]}]"
        body = _fill(db, tenant_id, (
            "Subject: Your link to get started\n\n"
            f"Hi {_first(c)},\n\n"
            "Thanks again for the call. As we went over in the written scope, here's the "
            f"link to pay and get started: {url}\n\n"
            "Any questions before you pay, just reply.\n\n"
            + SIGN + "\n" + _opt_out_line()))
        made += _draft(db, tenant_id, b.id, have, title, body, "email", "checkout",
                       "Payment link email: check the scope and price match first. Jackson "
                       "never sends it or charges anyone; mark the deal won yourself when "
                       "the money shows up.", to=_email(c))
    if made:
        db.flush()
    return {"drafted": made, "problem": None}


# --- the Sales Manager --------------------------------------------------------------------

def report(db, tenant_id) -> dict:
    """The day's numbers from the CRM and Preview. Reads only."""
    from .make_it_sales import TAG as SEQ_TAG

    b = _biz(db, tenant_id)
    if b is None:
        return {"business": False, "stages": {}, "replies": {}, "say": [
            f"There's no business named {BUSINESS} in Jackson, so the Sales team has "
            "nothing to read."]}
    cs = _contacts(db, tenant_id, b.id)
    stages = Counter(c.stage for c in cs)
    kinds = Counter(k for c in cs for _d, k, _w in replies(c))
    total = sum(kinds.values())
    noes = kinds["stop"] + kinds["not_interested"]
    sequence = db.scalar(select(func.count(ContentItem.id)).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
        ContentItem.title.like(f"% email % ({SEQ_TAG})"))) or 0
    reply_drafts = db.scalar(select(func.count(ContentItem.id)).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"% reply to % ({SEQ_TAG})"),
        ContentItem.status.in_(("draft", "in_review")))) or 0
    c = clean(db, tenant_id, b.id)
    done = _listed(db, tenant_id)
    c["ready"] = [x for x in c["ready"] if str(x.id) not in done]  # not on a list yet
    say = []
    if sequence < 3:
        say.append("The 3 Make It Command emails aren't all in Preview yet: press Run once "
                   "now (or Make It emails on the sales kit card).")
    if total >= PAUSE_MIN_REPLIES and noes / total >= PAUSE_SHARE:
        say.append(f"{noes} of {total} replies are STOP or not interested. By Jackson's rule "
                   "that's a reason to pause the campaign in Instantly and look at the list "
                   "and the first email (your call).")
    if reply_drafts:
        say.append(f"{reply_drafts} reply draft(s) wait in Preview: answer them from "
                   "Instantly's inbox.")
    say.append("Spam complaints show only inside Instantly: Jackson can't see them yet.")
    return {"business": True,
            "stages": {s: stages.get(s, 0) for s in ("new", "contacted", "replied",
                                                      "meeting", "proposal", "won", "lost")},
            "replies": dict(kinds), "replies_total": total, "opted_out_replies":
                noes + kinds["bounced"],
            "sequence_drafts": sequence, "reply_drafts_waiting": reply_drafts,
            "clean": {k: v for k, v in c.items() if k != "ready"} | {"ready": len(c["ready"])},
            "call_consent": sum(1 for x in cs if x.call_consent_at is not None),
            "say": say}


# --- runs ---------------------------------------------------------------------------------

def run_once(db, tenant_id, pieces: set[str] | None = None, industry: str | None = None,
             region: str | None = None, cap: int = DAILY_CAP) -> dict:
    """Run the pieces once (None = all, plus the Cold Emailer's sequence drafts).
    Everything lands in Preview as a draft; nothing is sent."""
    from .make_it_sales import ensure_drafts

    want = set(PIECES.values()) if pieces is None else set(pieces)
    out: dict = {"business": _biz(db, tenant_id) is not None}
    if pieces is None:
        out["sequence"] = ensure_drafts(db, tenant_id)
    if "list" in want:
        out["list"] = build_list(db, tenant_id, industry, region, cap)
    if "nudge" in want:
        out["nudges"] = nudges(db, tenant_id)
    if "brief" in want:
        out["briefs"] = briefs(db, tenant_id)
    if "checkout" in want:
        out["checkout"] = checkouts(db, tenant_id)
    rep = report(db, tenant_id)
    if "clean" in want and rep["business"]:
        out["clean"] = rep["clean"]
    out["report"] = rep
    out["drafted"] = (out.get("sequence", 0) + (1 if (out.get("list") or {}).get("listed")
                                                else 0)
                      + out.get("nudges", 0) + out.get("briefs", 0)
                      + (out.get("checkout") or {}).get("drafted", 0))
    return out


def summary(out: dict) -> str:
    if not out["business"]:
        return f"no business named {BUSINESS}: nothing drafted"
    bits = []
    if "sequence" in out:
        bits.append(f"{out['sequence']} sequence email(s)")
    if "list" in out:
        lst = out["list"]
        bits.append(f"lead list of {lst['listed']}" if lst["listed"] else
                    f"no lead list ({lst.get('why')})")
    if "nudges" in out:
        bits.append(f"{out['nudges']} booking follow-up(s)")
    if "briefs" in out:
        bits.append(f"{out['briefs']} call brief(s)")
    if "checkout" in out:
        ch = out["checkout"]
        bits.append(f"{ch['drafted']} payment-link email(s)"
                    + (f" (no link: {ch['problem'][:80]})" if ch["problem"] else ""))
    if "clean" in out:
        cl = out["clean"]
        bits.append(f"{cl['ready']} lead(s) ready to list, {cl['opted_out']} opted out, "
                    f"{cl['bad_email']} bad email(s), {cl['duplicates']} repeat(s)")
    st = out["report"]["stages"]
    bits.append(f"pipeline: {st.get('replied', 0)} replied, {st.get('meeting', 0)} booked, "
                f"{st.get('proposal', 0)} proposals, {st.get('won', 0)} won")
    return ("; ".join(bits))[:480]


def daily(db, tenant_id) -> dict:
    """The automatic run (n8n event sales.run): nothing unless the Sales Manager is on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Sales Manager is switched off: nothing run"}
    pieces = {p for agent, p in PIECES.items() if on.get(agent)}
    if not pieces:
        rep = report(db, tenant_id)
        st = rep["stages"]
        return {"ok": True, "recorded": "Sales Manager is on but no worker is: nothing "
                f"drafted (pipeline: {st.get('replied', 0)} replied, "
                f"{st.get('meeting', 0)} booked, {st.get('proposal', 0)} proposals)"}
    out = run_once(db, tenant_id, pieces)
    return {"ok": True, "recorded": summary(out)}


# --- the dashboard ------------------------------------------------------------------------

def board(db, tenant_id) -> dict:
    from .make_it_sales import TAG as SEQ_TAG

    on = switches(db, tenant_id)
    items = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"{PREFIX} %"))).all()
    waiting: Counter = Counter()
    for c in items:
        if c.status in ("draft", "in_review"):
            waiting[AGENT_OF.get((c.review or {}).get("agent"), "")] += 1
    b = _biz(db, tenant_id)
    seq = rw = 0
    if b is not None:
        seq = db.scalar(select(func.count(ContentItem.id)).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
            ContentItem.title.like(f"% email % ({SEQ_TAG})"),
            ContentItem.status.in_(("draft", "in_review")))) or 0
        rw = db.scalar(select(func.count(ContentItem.id)).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
            ContentItem.title.like(f"% reply to % ({SEQ_TAG})"),
            ContentItem.status.in_(("draft", "in_review")))) or 0
    waiting["cold_emailer"] += seq
    waiting["reply_writer"] += rw
    rep = report(db, tenant_id)
    cl = rep.get("clean") or {}
    extra = {
        "lead_cleaner": (f"{cl.get('ready', 0)} ready to list, "
                         f"{cl.get('opted_out', 0)} opted out, "
                         f"{cl.get('bad_email', 0)} bad email(s), "
                         f"{cl.get('duplicates', 0)} repeat company(s)") if cl else "",
        "reply_sorter": (f"{rep.get('replies_total', 0)} replies filed, "
                         f"{rep.get('opted_out_replies', 0)} opted out")
        if rep["business"] else "",
        "callback_caller": f"{rep.get('call_consent', 0)} people have written call consent "
                           "on file" if rep["business"] else "",
    }
    agents = []
    for a in AGENTS:
        ks = keys(a)
        if can_switch(a):
            state = "on" if on[a["key"]] else "off"
        else:
            state = "n8n" if a.get("via") == "n8n" else (
                "manual" if a["key"] == "cold_emailer" else "blocked")
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]], "state": state,
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"],
            "waiting": waiting.get(a["key"], 0), "extra": extra.get(a["key"], ""),
        })
    return {"agents": agents, "stages": rep["stages"],
            "totals": {"on": sum(1 for v in on.values() if v),
                       "waiting": sum(x["waiting"] for x in agents),
                       "booked": rep["stages"].get("meeting", 0),
                       "won": rep["stages"].get("won", 0)},
            "say": rep["say"] if on["lead"] else [],
            "note": "Every switch starts off. A switch only decides what runs by itself each "
                    "weekday; nothing is emailed, called, texted or charged from Jackson.",
            "cap": DAILY_CAP}

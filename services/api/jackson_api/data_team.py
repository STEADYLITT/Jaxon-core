"""ADR-253: the Data team (the Data leg), every piece switched off.

Jackson's Data leg as six named agents over the rows Jackson already keeps. It tells
Jackson (and Steady) what is making money. Everything here READS real rows: sales and
refunds (RevenueEntry, filled by the Whop and Shopify syncs, paid invoices and Steady's own
entries), ad numbers as Meta or TikTok last reported them (AdCampaign), Jackson's own sent
emails (OutreachMessage), cold-email replies filed from Instantly through n8n (`sales.reply`
events), the CRM stages (Contact), spam complaints (Suppression) and angry support tickets
(Ticket). Nothing is estimated or invented: an empty table says "no data yet".

What it writes, and nothing else:
- the Alarm records an `alert.raised` event (where Jackson's alerts already live: the City
  inbox and the Home activity feed). It never texts, emails or calls anyone.
- the Daily Report Writer saves the morning numbers as a MemoryRecord
  (`data_team:report:<YYYY-MM-DD>`), so Jackson and Steady read one place. It is written by
  code from the numbers (no model call), so it can't make a number up.

Switches (MemoryRecord `data_team:switch:<agent>`) are OFF until Steady turns one on. The
morning n8n run (`data-run`, event `data.run`) does nothing unless the Data Analyst is on,
and then only the pieces whose agents are on. "Run the numbers now" runs every piece once,
on his press. Nothing posts, sends, charges or spends.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from .models import (
    AdCampaign,
    Business,
    Contact,
    Event,
    MemoryRecord,
    OutreachMessage,
    RevenueEntry,
    Suppression,
    Ticket,
)

TAG = "ADR-253"
SWITCH = "data_team:switch:"
REPORT = "data_team:report:"
ALARM_KIND = "data_alarm"
VERIFIED = ("whop", "shopify", "stripe")  # a payment provider reported it (ADR-159)
NO_DATA = "no data yet"

# The Alarm's rules (Jackson's rules, not a platform's): change them here.
DROP_MIN_AVG = 1.0  # only call a drop when the 7 days before averaged 1+ sale a day
DROP_SHARE = 0.5  # sales in the last 24 hours under half that average -> alarm
SPIKE_MIN_CENTS = 2000  # ad spend added since the last report of $20 or more, and
SPIKE_FACTOR = 2.0  # more than double what was added the report before -> alarm
COMPLAINT_FACTOR = 2.0  # complaints in 24 hours above twice the 7-day daily average

# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = it can't be switched on).

AGENTS = [
    {"key": "lead", "name": "Data Analyst", "brain": "AI",
     "job": "Checks the morning numbers add up (refunds against sales, sales with no "
            "business, estimates kept out, ad clicks against views) and says what changed "
            "since the last report. Rules over the real rows; no guesses.",
     "auto": "Every morning (n8n workflow data-run) runs the pieces whose agents are on.",
     "keys": [], "needs": ["the n8n workflow data-run installed and turned on"]},
    {"key": "revenue", "name": "Revenue Tracker", "brain": "Automation",
     "job": "Counts every sale and refund Jackson already has (Whop, Shopify, paid invoices, "
            "your own entries) for the last 24 hours and 7 days, per business. Estimates are "
            "never added in.",
     "auto": "Counts the money each morning.",
     "keys": ["WHOP_API_KEY", "SHOPIFY_ADMIN_API_TOKEN"], "needs": []},
    {"key": "ad_spend", "name": "Ad Spend Tracker", "brain": "Automation",
     "job": "Shows ad spend and results exactly as Meta or TikTok last reported them for "
            "Jackson's own ad drafts. It can't pull daily spend itself.",
     "auto": None,
     "keys": ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID", "TIKTOK_ACCESS_TOKEN",
              "TIKTOK_ADVERTISER_ID"],
     "needs": ["Meta Ads and TikTok Ads keys (missing) for daily spend per ad; until then "
               "it only shows numbers already reported"]},
    {"key": "funnel", "name": "Funnel Tracker", "brain": "Automation",
     "job": "Counts emails Jackson sent, cold-email replies filed through n8n, calls booked "
            "in those replies, and deals at Won in the CRM.",
     "auto": "Counts the funnel each morning.", "keys": [],
     "needs": ["Instantly (not connected): sends made in Instantly aren't seen",
               "GoHighLevel (not connected): calendar bookings aren't seen"]},
    {"key": "alarm", "name": "Alarm", "brain": "Automation",
     "job": "Raises an alert in Jackson when sales drop, ad spend spikes or complaints rise. "
            "It never texts, emails or calls anyone.",
     "auto": "Checks the three alarms each morning and records any that fire.", "keys": [],
     "needs": []},
    {"key": "report_writer", "name": "Daily Report Writer", "brain": "AI",
     "job": "Writes the morning numbers in plain words and saves them where Jackson reads "
            "them. Written from the numbers by code, so no number is made up.",
     "auto": "Saves the morning report each day.", "keys": [], "needs": []},
]
BY_KEY = {a["key"]: a for a in AGENTS}
WORKERS = ("revenue", "funnel", "alarm", "report_writer")


class Refused(ValueError):
    pass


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
        raise Refused(f"no agent '{key[:40]}' on the Data team")
    if on and not can_switch(agent):
        raise Refused(f"{agent['name']} has nothing to run by itself yet: "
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


# --- helpers ------------------------------------------------------------------------------

def usd(cents: int | None) -> str:
    return f"${(cents or 0) / 100:,.2f}"


def _aware(t: datetime | None) -> datetime | None:
    if t is None:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


# --- the Revenue Tracker ------------------------------------------------------------------

def revenue(db, tenant_id, now: datetime | None = None) -> dict:
    """Sales and refunds from the rows Jackson keeps: last 24 hours and last 7 days, plus the
    8-day history the Alarm needs. Estimates are counted only to say they were left out."""
    now = now or datetime.now(UTC)
    day0, week0, prior0 = now - timedelta(days=1), now - timedelta(days=7), now - timedelta(days=8)
    ever = int(db.scalar(select(func.count()).select_from(RevenueEntry).where(
        RevenueEntry.tenant_id == tenant_id,
        RevenueEntry.kind.in_(("actual", "refund")))) or 0)
    rows = db.execute(select(RevenueEntry.kind, RevenueEntry.source, RevenueEntry.currency,
                             RevenueEntry.amount_cents, RevenueEntry.created_at,
                             RevenueEntry.business_id).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.created_at >= prior0,
        RevenueEntry.created_at <= now)).all()
    names = dict(db.execute(select(Business.id, Business.name).where(
        Business.tenant_id == tenant_id)).all())

    def blank():
        return {"sales": 0, "sales_cents": 0, "refunds": 0, "refunds_cents": 0}

    day, week = blank(), blank()
    verified_cents = other_cents = no_business = other_currency = estimates = 0
    prior_sales = 0  # sales from 8 days ago up to 24 hours ago (the Alarm's baseline)
    per_biz: dict = {}
    for kind, source, cur, cents, at, bid in rows:
        at = _aware(at)
        if kind == "estimate":
            estimates += 1 if at >= week0 else 0
            continue
        if (cur or "USD").upper() != "USD":
            other_currency += 1 if at >= week0 else 0
            continue
        if kind == "actual" and at < day0:
            prior_sales += 1
        if at < week0:
            continue
        buckets = [week] + ([day] if at >= day0 else [])
        for b in buckets:
            if kind == "actual":
                b["sales"] += 1
                b["sales_cents"] += int(cents)
            else:
                b["refunds"] += 1
                b["refunds_cents"] += int(cents)
        if kind == "actual":
            if source in VERIFIED:
                verified_cents += int(cents)
            else:
                other_cents += int(cents)
            if bid is None:
                no_business += 1
            name = names.get(bid, "(no business)")
            p = per_biz.setdefault(name, {"business": name, "sales": 0, "sales_cents": 0})
            p["sales"] += 1
            p["sales_cents"] += int(cents)
    for b in (day, week):
        b["net_cents"] = b["sales_cents"] - b["refunds_cents"]
    return {"has_data": ever > 0, "day": day, "week": week,
            "verified_cents": verified_cents, "other_cents": other_cents,
            "by_business": sorted(per_biz.values(), key=lambda r: -r["sales_cents"]),
            "no_business": no_business, "other_currency": other_currency,
            "estimates_left_out": estimates, "prior_sales_7d": prior_sales}


# --- the Ad Spend Tracker (reads what was reported; pulls nothing) ------------------------

def ad_spend(db, tenant_id) -> dict:
    """Spend and results to date, as Meta or TikTok last reported them. Never estimated."""
    rows = db.scalars(select(AdCampaign).where(AdCampaign.tenant_id == tenant_id)).all()
    rep = [c for c in rows if c.spend_cents_reported is not None]
    plat: dict = {}
    for c in rep:
        p = plat.setdefault(c.platform, {"platform": c.platform, "ads": 0, "spend_cents": 0,
                                         "results": 0})
        p["ads"] += 1
        p["spend_cents"] += int(c.spend_cents_reported or 0)
        p["results"] += int(c.results or 0)
    last = max((_aware(c.insights_at) for c in rep if c.insights_at), default=None)
    return {"has_data": bool(rep), "ads": len(rep), "drafts_without_numbers": len(rows) - len(rep),
            "spend_cents": sum(int(c.spend_cents_reported or 0) for c in rep),
            "results": sum(int(c.results or 0) for c in rep),
            "clicks": sum(int(c.clicks or 0) for c in rep),
            "impressions": sum(int(c.impressions or 0) for c in rep),
            "by_platform": sorted(plat.values(), key=lambda p: p["platform"]),
            "last_reported_at": last.isoformat() if last else None,
            "pulls_itself": False}


# --- the Funnel Tracker -------------------------------------------------------------------

def funnel(db, tenant_id, now: datetime | None = None) -> dict:
    """Sends, replies, booked and won from rows Jackson has. Instantly's own sends and
    GoHighLevel's bookings never reach Jackson, so they are named as not seen."""
    now = now or datetime.now(UTC)
    week0 = now - timedelta(days=7)
    sent = int(db.scalar(select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == tenant_id, OutreachMessage.status == "sent",
        OutreachMessage.sent_at >= week0)) or 0)
    kinds: dict[str, int] = {}
    for p in db.scalars(select(Event.payload).where(
            Event.tenant_id == tenant_id, Event.type == "sales.reply", Event.ts >= week0)):
        k = str((p or {}).get("kind") or "other")
        kinds[k] = kinds.get(k, 0) + 1
    stages = dict(db.execute(select(Contact.stage, func.count()).where(
        Contact.tenant_id == tenant_id, Contact.stage.in_(("meeting", "won")))
        .group_by(Contact.stage)).all())
    replies = sum(kinds.values())
    return {"has_data": bool(sent or replies or stages), "sent_7d": sent,
            "replies_7d": replies, "reply_kinds_7d": dict(sorted(kinds.items())),
            "booked_7d": kinds.get("booked", 0),
            "at_meeting_now": int(stages.get("meeting", 0)),
            "won_now": int(stages.get("won", 0)),
            "not_seen": ["emails sent from Instantly (Instantly isn't connected)",
                         "calls booked on a GoHighLevel calendar (GoHighLevel isn't "
                         "connected)"]}


# --- complaints (for the Alarm) -----------------------------------------------------------

def complaints(db, tenant_id, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    day0, prior0 = now - timedelta(days=1), now - timedelta(days=8)

    def count(q, col):
        return (int(db.scalar(q.where(col >= day0)) or 0),
                int(db.scalar(q.where(col >= prior0, col < day0)) or 0))

    spam = count(select(func.count()).select_from(Suppression).where(
        Suppression.tenant_id == tenant_id, Suppression.reason == "complaint"),
        Suppression.created_at)
    angry = count(select(func.count()).select_from(Ticket).where(
        Ticket.tenant_id == tenant_id, Ticket.mood == "angry"), Ticket.created_at)
    return {"spam_24h": spam[0], "angry_24h": angry[0], "day": spam[0] + angry[0],
            "prior_7d": spam[1] + angry[1]}


# --- the Alarm ----------------------------------------------------------------------------

def alarms(rev: dict | None, ads: dict, comp: dict | None, prev: dict | None) -> list[dict]:
    """The alarms that fire on these numbers. Computes only; `record_alarms` saves them."""
    out = []
    if rev is not None:
        avg = rev["prior_sales_7d"] / 7
        n = rev["day"]["sales"]
        if avg >= DROP_MIN_AVG and n < avg * DROP_SHARE:
            out.append({"alarm": "sales_drop", "message": (
                f"Sales dropped: {n} in the last 24 hours against {avg:.1f} a day over the 7 "
                "days before.")})
    added = spend_added(ads, prev)
    before = (prev or {}).get("ad_spend_added_cents")
    if added is not None and before is not None and added >= SPIKE_MIN_CENTS \
            and added > before * SPIKE_FACTOR:
        out.append({"alarm": "spend_spike", "message": (
            f"Ad spend spiked: {usd(added)} since the last report, against {usd(before)} the "
            "report before (as Meta/TikTok reported).")})
    if comp is not None:
        avg = comp["prior_7d"] / 7
        if comp["day"] >= 1 and comp["day"] > avg * COMPLAINT_FACTOR:
            out.append({"alarm": "complaints", "message": (
                f"Complaints rose: {comp['spam_24h']} spam complaint(s) and "
                f"{comp['angry_24h']} angry ticket(s) in the last 24 hours, against "
                f"{avg:.1f} a day over the 7 days before.")})
    return out


def record_alarms(db, tenant_id, found: list[dict], now: datetime | None = None) -> int:
    """Each alarm once a day, as an alert in Jackson (City inbox, Home feed). Never sent."""
    from .city import emit

    day = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
    new = 0
    for a in found:
        seen = db.scalar(select(Event.id).where(
            Event.tenant_id == tenant_id, Event.type == "alert.raised",
            Event.payload["kind"].as_string() == ALARM_KIND,
            Event.payload["alarm"].as_string() == a["alarm"],
            Event.payload["day"].as_string() == day).limit(1))
        if seen is not None:
            continue
        emit(db, tenant_id, "alert.raised", to=("ceo", "steady"), payload={
            "kind": ALARM_KIND, "alarm": a["alarm"], "day": day, "agent": "Data team: Alarm",
            "message": a["message"]})
        new += 1
    return new


def recent_alarms(db, tenant_id, now: datetime | None = None) -> list[dict]:
    since = (now or datetime.now(UTC)) - timedelta(days=1)
    rows = db.scalars(select(Event).where(
        Event.tenant_id == tenant_id, Event.type == "alert.raised",
        Event.payload["kind"].as_string() == ALARM_KIND, Event.ts >= since)
        .order_by(Event.id.desc()).limit(10)).all()
    return [{"alarm": (e.payload or {}).get("alarm"), "message": (e.payload or {}).get(
        "message"), "at": e.ts.isoformat() if e.ts else None} for e in rows]


# --- the Data Analyst ---------------------------------------------------------------------

def spend_added(ads: dict, prev: dict | None) -> int | None:
    """Ad spend added since the last report, from two reported totals. None = can't tell."""
    if not ads["has_data"] or not prev or prev.get("ad_spend_cents") is None:
        return None
    added = ads["spend_cents"] - int(prev["ad_spend_cents"])
    return added if added >= 0 else None


def checks(rev: dict | None, ads: dict, fun: dict | None, prev: dict | None) -> list[str]:
    """Do the numbers add up, and what changed since the last report. Plain rules."""
    out = []
    if rev is not None:
        w = rev["week"]
        if w["refunds_cents"] > w["sales_cents"]:
            out.append(f"Refunds ({usd(w['refunds_cents'])}) are more than sales "
                       f"({usd(w['sales_cents'])}) in the last 7 days: check the refund rows.")
        if rev["no_business"]:
            out.append(f"{rev['no_business']} sale(s) in the last 7 days have no business on "
                       "them, so they don't show under any business.")
        if rev["estimates_left_out"]:
            out.append(f"{rev['estimates_left_out']} estimate(s) in the last 7 days are kept "
                       "apart and not counted as money in.")
        if rev["other_currency"]:
            out.append(f"{rev['other_currency']} row(s) in another currency than USD are not "
                       "added in.")
        if prev and prev.get("week_net_cents") is not None:
            d = w["net_cents"] - int(prev["week_net_cents"])
            if d:
                out.append(f"7-day money in is {usd(abs(d))} {'up' if d > 0 else 'down'} on the "
                           "last report.")
    if ads["has_data"] and ads["clicks"] > ads["impressions"] > 0:
        out.append("Ads report more clicks than views: check the ad numbers with Meta/TikTok.")
    if fun is not None and prev and prev.get("replies_7d") is not None:
        d = fun["replies_7d"] - int(prev["replies_7d"])
        if d:
            out.append(f"Cold-email replies (7 days) are {abs(d)} {'up' if d > 0 else 'down'} on "
                       "the last report.")
    if not out:
        out.append("The numbers add up. Nothing changed that needs a look.")
    return out


# --- the Daily Report Writer --------------------------------------------------------------

def _report_rows(db, tenant_id) -> list[MemoryRecord]:
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{REPORT}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())).all()


def previous(db, tenant_id, now: datetime | None = None) -> dict | None:
    """The numbers of the latest report from an earlier day (for what changed)."""
    today = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
    for r in _report_rows(db, tenant_id):
        if r.key.removeprefix(REPORT) < today:
            return (r.source_detail or {}).get("numbers") or {}
    return None


def latest_report(db, tenant_id) -> dict | None:
    rows = _report_rows(db, tenant_id)
    if not rows:
        return None
    r = rows[0]
    return {"day": r.key.removeprefix(REPORT), "text": r.content,
            "saved_at": r.created_at.isoformat() if r.created_at else None}


def report_text(day: str, s: dict) -> str:
    rev, ads, fun, comp = s["revenue"], s["ads"], s["funnel"], s["complaints"]
    lines = [f"Jackson morning numbers, {day} (UTC), from real rows only."]
    if rev is None:
        lines.append("Money: the Revenue Tracker is off, so money wasn't counted.")
    elif not rev["has_data"]:
        lines.append(f"Money: {NO_DATA} (no sale or refund recorded in Jackson).")
    else:
        for label, b in (("last 24 hours", rev["day"]), ("last 7 days", rev["week"])):
            lines.append(f"Money ({label}): {b['sales']} sale(s), {usd(b['sales_cents'])} in; "
                         f"{b['refunds']} refund(s), {usd(b['refunds_cents'])}; net "
                         f"{usd(b['net_cents'])}.")
        lines.append(f"Reported by Whop/Shopify/Stripe (7 days): {usd(rev['verified_cents'])}; "
                     f"typed in, invoices or imports: {usd(rev['other_cents'])}.")
        if rev["by_business"]:
            lines.append("By business (7 days): " + "; ".join(
                f"{b['business']} {usd(b['sales_cents'])} ({b['sales']})"
                for b in rev["by_business"][:6]) + ".")
    if not ads["has_data"]:
        lines.append(f"Ads: {NO_DATA} (no ad has reported numbers; Meta/TikTok keys are "
                     "needed for that).")
    else:
        line = (f"Ads, as Meta/TikTok last reported: {usd(ads['spend_cents'])} spent to date on "
                f"{ads['ads']} ad(s), {ads['results']} result(s).")
        if s.get("ad_spend_added_cents") is not None:
            line += f" Added since the last report: {usd(s['ad_spend_added_cents'])}."
        lines.append(line)
    if fun is None:
        lines.append("Funnel: the Funnel Tracker is off, so the funnel wasn't counted.")
    elif not fun["has_data"]:
        lines.append(f"Funnel: {NO_DATA}. Not seen: " + "; ".join(fun["not_seen"]) + ".")
    else:
        rk = ", ".join(f"{k} {n}" for k, n in fun["reply_kinds_7d"].items()) or "none"
        lines.append(f"Funnel (last 7 days): {fun['sent_7d']} email(s) sent by Jackson; "
                     f"{fun['replies_7d']} cold-email repl(ies) ({rk}); {fun['booked_7d']} "
                     f"booked a call in a reply. CRM now: {fun['at_meeting_now']} at meeting, "
                     f"{fun['won_now']} won.")
        lines.append("Not seen: " + "; ".join(fun["not_seen"]) + ".")
    if comp is not None:
        lines.append(f"Complaints (last 24 hours): {comp['spam_24h']} spam complaint(s), "
                     f"{comp['angry_24h']} angry ticket(s).")
    if s["alarms"] is None:
        lines.append("Alarms: the Alarm is off, so nothing was checked.")
    else:
        lines.append("Alarms: " + (" ".join(a["message"] for a in s["alarms"]) or "none."))
    if s["checks"] is not None:
        lines.append("Data Analyst: " + " ".join(s["checks"]))
    return "\n".join(lines)


def numbers(s: dict) -> dict:
    """The few numbers the next report compares against (saved with the report)."""
    rev, ads, fun = s["revenue"], s["ads"], s["funnel"]
    return {"week_net_cents": rev["week"]["net_cents"] if rev else None,
            "day_sales": rev["day"]["sales"] if rev else None,
            "ad_spend_cents": ads["spend_cents"] if ads["has_data"] else None,
            "ad_spend_added_cents": s.get("ad_spend_added_cents"),
            "replies_7d": fun["replies_7d"] if fun else None}


def save_report(db, tenant_id, text: str, nums: dict, s: dict,
                now: datetime | None = None) -> str:
    """One report a day; running it again the same day replaces it (the old one is kept
    as superseded)."""
    day = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
    key = f"{REPORT}{day}"
    old = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").limit(1))
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(
        tenant_id=tenant_id, kind="project_state", epistemic="fact", key=key, impact="low",
        source_type="run", created_by_agent="data_team:report_writer", content=text,
        source_detail={"tag": TAG, "numbers": nums,
                       "alarms": [a["alarm"] for a in (s["alarms"] or [])]},
        supersedes_id=old.id if old is not None else None))
    db.flush()
    return key


# --- one run --------------------------------------------------------------------------------

def run(db, tenant_id, agents: set[str] | None = None, now: datetime | None = None) -> dict:
    """Read the numbers and do the pieces asked for (None = every piece, Steady's press).
    Reads rows; writes only an alert (Alarm) and the report (Report Writer)."""
    now = now or datetime.now(UTC)
    want = set(BY_KEY) if agents is None else set(agents)
    prev = previous(db, tenant_id, now)
    s = {"revenue": revenue(db, tenant_id, now) if want & {"revenue", "alarm"} else None,
         "ads": ad_spend(db, tenant_id),
         "funnel": funnel(db, tenant_id, now) if "funnel" in want else None,
         "complaints": complaints(db, tenant_id, now) if "alarm" in want else None}
    s["ad_spend_added_cents"] = spend_added(s["ads"], prev)
    if "revenue" not in want:  # the Alarm read it for its rule; the report doesn't show it
        rev_for_alarm, s["revenue"] = s["revenue"], None
    else:
        rev_for_alarm = s["revenue"]
    s["alarms"] = alarms(rev_for_alarm, s["ads"], s["complaints"], prev) \
        if "alarm" in want else None
    s["checks"] = checks(s["revenue"], s["ads"], s["funnel"], prev) if "lead" in want else None
    recorded = record_alarms(db, tenant_id, s["alarms"], now) if s["alarms"] else 0
    day = now.strftime("%Y-%m-%d")
    text = report_text(day, s)
    key = save_report(db, tenant_id, text, numbers(s), s, now) \
        if "report_writer" in want else None
    return {"day": day, "ran": sorted(want), "text": text, "report_key": key,
            "alarms": s["alarms"] or [], "alarms_recorded": recorded,
            "checks": s["checks"] or []}


def morning(db, tenant_id) -> dict:
    """The automatic run (n8n event data.run): nothing unless the Data Analyst is on, then
    only the pieces whose agents are on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Data Analyst is switched off: nothing run"}
    pieces = {a for a in WORKERS if on.get(a)}
    if not pieces:
        return {"ok": True, "recorded": "Data Analyst is on but no agent is: nothing run"}
    out = run(db, tenant_id, pieces | {"lead"})
    said = [f"ran {', '.join(BY_KEY[p]['name'] for p in sorted(pieces))}"]
    if out["report_key"]:
        said.append("report saved")
    if out["alarms_recorded"]:
        said.append(f"{out['alarms_recorded']} alarm(s) raised")
    return {"ok": True, "recorded": f"{out['day']}: " + "; ".join(said)}


# --- the dashboard ------------------------------------------------------------------------

def money(db, tenant_id, now: datetime | None = None) -> dict:
    """The card's money bar: real rows only, read now."""
    rev, ads = revenue(db, tenant_id, now), ad_spend(db, tenant_id)
    added = spend_added(ads, previous(db, tenant_id, now))
    return {"has_data": rev["has_data"],
            "today_cents": rev["day"]["net_cents"], "today_sales": rev["day"]["sales"],
            "week_cents": rev["week"]["net_cents"], "week_sales": rev["week"]["sales"],
            "week_refunds_cents": rev["week"]["refunds_cents"],
            "by_business": rev["by_business"][:6],
            "ads_has_data": ads["has_data"],
            "ad_spend_to_date_cents": ads["spend_cents"] if ads["has_data"] else None,
            "ad_spend_since_report_cents": added,
            "ads_last_reported_at": ads["last_reported_at"]}


def board(db, tenant_id, now: datetime | None = None) -> dict:
    on = switches(db, tenant_id)
    agents = []
    for a in AGENTS:
        ks = keys(a)
        state = ("on" if on[a["key"]] else "off") if can_switch(a) else "manual"
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]], "state": state,
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"]})
    fun = funnel(db, tenant_id, now)
    return {"agents": agents, "money": money(db, tenant_id, now), "funnel": fun,
            "alarms": recent_alarms(db, tenant_id, now),
            "report": latest_report(db, tenant_id),
            "totals": {"on": sum(1 for v in on.values() if v)},
            "note": "Every switch starts off. Data only reads Jackson's own rows; the Alarm "
                    "raises an alert in Jackson and never texts or emails anyone."}

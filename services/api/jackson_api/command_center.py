"""The Command Center half of the Jarvis board (Steady, Dec 16): his "Steady OS — Command"
page, rebuilt on Jackson's real rows instead of numbers typed in by hand.

- score: today's scoreboard (sales, posts, emails sent, calls made, appointments, new
  leads, deals under contract), each with where the number comes from;
- mission: today's moves, split into "your moves" (what only Steady can do) and "Jackson's
  moves" (jobs running or queued right now);
- lanes: the money lanes Steady named on Dec 16, real-estate sellers first, then Steady
  University and his other offers, each a pipe of stages with real counts;
- keys: what each lane needs, by Railway variable NAME only (never a value), and the few
  that are missing;
- dispatch and log: the latest jobs and the latest things Jackson recorded.

Reading this changes nothing. Nothing here sends, posts, spends or starts anything.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from .models import (
    AuditEvent,
    Business,
    Contact,
    ContentItem,
    OutreachMessage,
    RevenueEntry,
    Task,
    WhopMember,
)

TZ = ZoneInfo(os.environ.get("AUTOPILOT_TZ", "America/New_York"))

# What each lane runs on. Names only; "how" says what the name does, in plain words.
LANE_KEYS = {
    "sellers": [("RENTCAST_API_KEY", "comps and values"),
                ("APIFY_TOKEN", "pulls seller lists"),
                ("BATCHDATA_API_TOKEN", "owner phone numbers and emails (skip trace)")],
    "email": [("RESEND_API_KEY", "sends email"), ("RESEND_FROM", "the from address"),
              ("UNSUBSCRIBE_SECRET", "a working opt-out link in every cold email")],
    "course": [("WHOP_API_KEY", "checkout and sales"),
               ("UPLOADPOST_API_KEY", "posts, after your Preview tap"),
               ("FAL_KEY", "video"), ("ELEVENLABS_API_KEY", "voice")],
}
ALSO_SET = ("ANTHROPIC_API_KEY", "SHOPIFY_CLIENT_ID", "YOUTUBE_API_KEY", "NETLIFY_AUTH_TOKEN",
            "JARVIS_VOICE_ID", "GITHUB_APP_TOKEN")
NAMES = {"ANTHROPIC_API_KEY": "Anthropic (brain)", "SHOPIFY_CLIENT_ID": "Shopify",
         "YOUTUBE_API_KEY": "YouTube", "NETLIFY_AUTH_TOKEN": "Netlify (sites)",
         "JARVIS_VOICE_ID": "Jarvis voice", "GITHUB_APP_TOKEN": "GitHub",
         "RENTCAST_API_KEY": "RentCast", "APIFY_TOKEN": "Apify",
         "BATCHDATA_API_TOKEN": "BatchData", "RESEND_API_KEY": "Resend",
         "RESEND_FROM": "Resend from address", "UNSUBSCRIBE_SECRET": "Unsubscribe secret",
         "WHOP_API_KEY": "Whop", "UPLOADPOST_API_KEY": "Upload-Post", "FAL_KEY": "fal",
         "ELEVENLABS_API_KEY": "ElevenLabs"}


def _set(name: str) -> bool:
    return bool((os.environ.get(name) or "").strip())


def day_bounds(now: datetime) -> tuple[datetime, str]:
    """Start of Steady's day (his time zone) as UTC, and the date as text."""
    local = now.astimezone(TZ)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), local.date().isoformat()


def keys(db, tenant_id) -> dict:
    from . import booking

    lanes = {k: [{"name": n, "label": NAMES.get(n, n), "does": how, "set": _set(n)}
                 for n, how in v] for k, v in LANE_KEYS.items()}
    addr = bool(_safe(db, lambda: booking.address(db, tenant_id), None))
    lanes["email"].append({"name": "postal_address", "label": "Your mailing address",
                           "does": "the law requires it in every cold email", "set": addr,
                           "typed": True})
    connected = sorted({r["label"] for v in lanes.values() for r in v if r["set"]}
                       | {NAMES[n] for n in ALSO_SET if _set(n)})
    missing = [r for v in lanes.values() for r in v if not r["set"]]
    return {"lanes": lanes, "connected": connected,
            "missing": [{"name": r["name"], "label": r["label"], "does": r["does"],
                         "typed": bool(r.get("typed"))} for r in missing],
            "note": "Checked by variable name only. Values are never read or shown."}


def _safe(db, fn, default):
    """One read inside a savepoint: a bad row reads as the default, never a broken board."""
    try:
        with db.begin_nested():
            return fn()
    except Exception:  # noqa: BLE001
        return default


def _re(db, tenant_id, today: str) -> dict:
    """The seller pipeline's own counts (ADR-197/211) plus today's calls and leads."""
    from . import re_calls, re_hub, re_pipeline

    c = _safe(db, lambda: re_pipeline.counts(db, tenant_id), {"n": {}, "extra": {}})
    n, extra = c["n"], c["extra"]
    calls = _safe(db, lambda: [x for x in re_calls.calls(db, tenant_id)
                               if str(x.get("at", ""))[:10] == today], [])
    to_call = _safe(db, lambda: re_calls.sheet(db, tenant_id), [])
    new = _safe(db, lambda: sum(1 for r in re_hub._rows(db, tenant_id)
                                if re_hub._lead(r).get("added") == today), 0)
    appts = _safe(db, lambda: sum(1 for e in re_pipeline.outcomes(db, tenant_id)
                                  if e.get("kind") == "appointment" and e.get("date") == today),
                  0)
    return {"n": n, "extra": extra, "calls_today": len(calls), "new_today": new,
            "appointments_today": appts,
            "to_call": [{"name": r["name"], "address": r["address"], "ok": r["gate"]["ok"],
                         "due": r["callback_due"]} for r in to_call[:5]],
            "to_call_ok": sum(1 for r in to_call if r["gate"]["ok"]),
            "callbacks_due": sum(1 for r in to_call if r["callback_due"])}


def score(db, tenant_id, now: datetime, re: dict) -> list[dict]:
    since, _ = day_bounds(now)
    t = tenant_id
    sales = db.execute(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0),
                              func.count()).where(
        RevenueEntry.tenant_id == t, RevenueEntry.kind == "actual",
        RevenueEntry.currency == "USD", RevenueEntry.created_at >= since)).one()
    month = db.scalar(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0)).where(
        RevenueEntry.tenant_id == t, RevenueEntry.kind == "actual",
        RevenueEntry.currency == "USD", RevenueEntry.created_at >= now - timedelta(days=30)))
    posts = db.scalar(select(func.count()).select_from(ContentItem).where(
        ContentItem.tenant_id == t, ContentItem.status == "published",
        ContentItem.updated_at >= since)) or 0
    emails = db.scalar(select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == t, OutreachMessage.status == "sent",
        OutreachMessage.sent_at >= since)) or 0
    contacts = db.scalar(select(func.count()).select_from(Contact).where(
        Contact.tenant_id == t, Contact.created_at >= since)) or 0
    n = re["n"]
    return [
        {"key": "sales", "label": "Sales today", "value": int(sales[0]) / 100, "money": True,
         "sub": f"${int(month) / 100:,.0f} in 30 days", "from": "Whop, Shopify and paid invoices"},
        {"key": "posts", "label": "Posts published", "value": int(posts),
         "from": "posts that went out after your Preview tap"},
        {"key": "emails", "label": "Emails sent", "value": int(emails),
         "from": "outreach emails that actually sent"},
        {"key": "calls", "label": "Calls made", "value": re["calls_today"],
         "sub": f"{re['to_call_ok']} ready to call", "from": "calls logged on the call sheet"},
        {"key": "booked", "label": "Appointments", "value": re["appointments_today"],
         "from": "appointments logged from calls and replies"},
        {"key": "leads", "label": "New leads", "value": re["new_today"] + int(contacts),
         "from": "seller leads and contacts added today"},
        {"key": "deals", "label": "Deals under contract", "value": int(n.get("contract", 0)),
         "sub": f"{int(re['extra'].get('assigned', 0))} assigned",
         "from": "seller leads marked contract (all time)"},
    ]


def lanes(db, tenant_id, now: datetime, re: dict) -> list[dict]:
    n = re["n"]
    seller = {
        "key": "sellers", "name": "Real estate sellers", "first": True,
        "stages": [{"label": lbl, "value": int(n.get(k, 0))} for k, lbl in (
            ("unique", "Leads"), ("analyzed", "Comps run"), ("traced", "Owner found"),
            ("sent", "Contacted"), ("replied", "Replied"), ("appointment", "Appointment"),
            ("offer", "Offer"), ("contract", "Contract"))],
        "next": (f"{re['callbacks_due']} callbacks due, {re['to_call_ok']} owners ready to "
                 "call. Each row has a script for that house." if re["to_call_ok"] else
                 "No owner phone numbers yet. Phones come from skip trace (BatchData)."),
        "link": "#re",
        "how": "Cold email with an opt-out, plus your calls from the call sheet. No mass "
               "texting. Nothing sends without your yes.",
    }
    since7 = now - timedelta(days=7)
    since30 = now - timedelta(days=30)
    out = [seller]
    biz = db.scalars(select(Business).where(Business.tenant_id == tenant_id,
                                            Business.status == "active")).all()
    rows = []
    for b in biz:
        rev = db.execute(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0),
                                func.count()).where(
            RevenueEntry.tenant_id == tenant_id, RevenueEntry.business_id == b.id,
            RevenueEntry.kind == "actual", RevenueEntry.created_at >= since30)).one()
        posts = db.scalar(select(func.count()).select_from(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
            ContentItem.status == "published", ContentItem.updated_at >= since7)) or 0
        leads = db.scalar(select(func.count()).select_from(Contact).where(
            Contact.tenant_id == tenant_id, Contact.business_id == b.id)) or 0
        members = db.scalar(select(func.count()).select_from(WhopMember).where(
            WhopMember.tenant_id == tenant_id, WhopMember.business_id == b.id,
            WhopMember.status.in_(("active", "trialing", "completed")))) or 0
        course = "universit" in b.name.lower() or (b.kind or "") in ("course", "education")
        rows.append({
            "key": str(b.id), "name": b.name, "course": course,
            "stages": [{"label": "Posts (7d)", "value": int(posts)},
                       {"label": "Leads", "value": int(leads)},
                       {"label": "Members", "value": int(members)},
                       {"label": "Sales (30d)", "value": int(rev[1])}],
            "revenue_30d": int(rev[0]) / 100,
            "next": None if rev[1] else "No sales recorded in 30 days.",
            "link": f"#company/{b.id}"})
    rows.sort(key=lambda r: (not r["course"], -r["revenue_30d"], r["name"]))
    return out + rows[:6]


def dispatch(db, tenant_id, now: datetime) -> list[dict]:
    from .company import agent_for_kind

    rows = db.scalars(select(Task).where(Task.tenant_id == tenant_id,
                                         Task.updated_at >= now - timedelta(hours=48))
                      .order_by(Task.updated_at.desc()).limit(12)).all()
    out = []
    for t in rows:
        a = agent_for_kind(t.kind)
        secs = None
        if t.started_at and t.finished_at:
            secs = int((t.finished_at - t.started_at).total_seconds())
        out.append({"id": str(t.id)[:8], "title": (t.title or t.kind)[:90], "kind": t.kind,
                    "agent": a.name if a else t.kind.replace("_", " "),
                    "status": t.status, "secs": secs,
                    "at": t.updated_at.isoformat() if t.updated_at else None})
    return out


def log(db, tenant_id, now: datetime) -> list[dict]:
    rows = db.scalars(select(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.created_at >= now - timedelta(days=3))
        .order_by(AuditEvent.created_at.desc()).limit(20)).all()
    return [{"at": r.created_at.isoformat() if r.created_at else None,
             "who": "Steady" if r.actor_user_id else "Jackson",
             "what": r.action.replace(".", " ").replace("_", " "),
             "on": r.entity_type} for r in rows]


def mission(board: dict, re: dict, k: dict) -> dict:
    """Today's moves from what is really open. Yours: only what Steady himself can do.
    Jackson's: jobs running or queued right now."""
    yours: list[dict] = []
    for c in board.get("launches") or []:
        if c.get("can_run"):
            yours.append({"title": f"Tap Run it on {c['title']}", "why": c["caps"]["words"],
                          "link": "#ceo"})
    if board.get("waiting_on_yes"):
        n = board["waiting_on_yes"]
        yours.append({"title": f"Approve or skip {n} thing{'s' if n != 1 else ''}",
                      "why": "they wait on your yes", "link": "#home"})
    if re["to_call_ok"]:
        yours.append({"title": f"Call {min(re['to_call_ok'], 20)} sellers from the call sheet",
                      "why": f"{re['callbacks_due']} callbacks due; a script for each house",
                      "link": "#re"})
    for m in k["missing"][:3]:
        yours.append({"title": ("Type your mailing address once" if m["typed"] else
                                f"Add {m['label']} in Railway"), "why": m["does"],
                      "link": "#more"})
    for nd in (board.get("needs") or [])[:2]:
        title = nd.get("title") if isinstance(nd, dict) else str(nd)
        if title:
            yours.append({"title": title, "why": "a setup step for a launch", "link": "#ceo"})
    jackson = [{"title": d["title"], "why": d["agent"]} for d in board.get("dispatch") or []
               if d["status"] in ("running", "queued")][:6]
    if board.get("sweep", {}).get("on"):
        jackson.append({"title": "Check connected keys for every launch",
                        "why": f"every {board['sweep']['every_min']} minutes"})
    if (board.get("daily_scan") or {}).get("on"):
        jackson.append({"title": "Scan for new opportunities", "why": "daily"})
    return {"yours": yours[:6], "jackson": jackson[:6]}


def build(db, tenant_id, now: datetime, board: dict) -> dict:
    _, today = day_bounds(now)
    re = _re(db, tenant_id, today)
    k = keys(db, tenant_id)
    board["dispatch"] = dispatch(db, tenant_id, now)
    return {"date": today, "score": score(db, tenant_id, now, re),
            "lanes": lanes(db, tenant_id, now, re), "keys": k,
            "dispatch": board["dispatch"], "log": log(db, tenant_id, now),
            "mission": mission(board, re, k), "calls": re["to_call"]}

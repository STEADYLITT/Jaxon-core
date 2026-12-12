"""ADR-223: the simple Home. One screen, three big buttons, plain words.

Steady asked for Jackson to be "stupid simple" on his phone while everything keeps running
behind it. This module is the one read that screen needs, and the autopilot that runs the
real-estate work on a schedule so nobody has to press anything for it.

The screen (GET /app/simple) shows only real rows:
- whether Jackson is running (Global Stop) and what ran in the background, when, and
  whether it worked;
- the five best leads by score, each with its plain reasons;
- the deals ready to send to the investor portal, and whether the portal is connected.

The autopilot (in the API process, because the daily run rewrites leads and only the API's
database role may do that; the worker may only add memory, ADR-019):
- wakes every AUTOPILOT_CHECK_SECONDS (15 minutes);
- for each tenant not on Global Stop, once a day after AUTOPILOT_HOUR (7 AM) in
  AUTOPILOT_TZ (America/New_York), runs the Real Estate daily pipeline (ADR-197). With
  "find automatically" on (now on unless Steady turned it off, ADR-223) that first reads
  the sheriff sale lists (ADR-221), then re-scores every lead;
- does only the pipeline's free steps: nothing is bought, sent, called, mailed or shared;
- keeps its last check in this process so /health can say it ran (no business data).
"""

from __future__ import annotations

import logging
import os
import re
import threading
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from . import portal, re_finder, re_hub, re_pipeline
from .models import Membership, Tenant

log = logging.getLogger("jackson.autopilot")

TZ = os.environ.get("AUTOPILOT_TZ", "America/New_York")
HOUR = int(os.environ.get("AUTOPILOT_HOUR", "7"))
CHECK_SECONDS = float(os.environ.get("AUTOPILOT_CHECK_SECONDS", "900"))
FIRST_DELAY = float(os.environ.get("AUTOPILOT_FIRST_DELAY", "60"))
BEST_N = 5

# The last thing the autopilot did, in this process only (lost on restart, said so).
STATE: dict = {"on": False, "started_at": None, "last_check": None, "last_run": None,
               "last_ok": None, "last_problems": []}


def _now() -> datetime:
    return datetime.now(UTC)


def enabled() -> bool:
    """On in the deployed image (the Dockerfile sets AUTOPILOT=1); off in tests and local."""
    return os.environ.get("AUTOPILOT", "0") == "1"


def _when(iso: str | None) -> str | None:
    """'today 7:02 AM' / 'Dec 10, 7:02 AM' in Steady's time zone."""
    if not iso:
        return None
    try:
        t = datetime.fromisoformat(iso).astimezone(ZoneInfo(TZ))
    except ValueError:
        return None
    clock = t.strftime("%I:%M %p").lstrip("0")
    today = _now().astimezone(ZoneInfo(TZ)).date()
    if t.date() == today:
        return f"today {clock}"
    if (today - t.date()).days == 1:
        return f"yesterday {clock}"
    return f"{t.strftime('%b')} {t.day}, {clock}"


def _next_run(runs: list[dict]) -> str:
    """When the autopilot runs next, in plain words."""
    hour = f"{HOUR % 12 or 12} {'AM' if HOUR < 12 else 'PM'}"
    if not STATE["on"]:
        return "when you press Find deals (the daily timer starts on the live app)"
    start = _morning(_now())
    if start is None:
        return f"today at {hour}"
    if _since(runs, start):
        return f"tomorrow at {hour}"
    return "within 15 minutes"


def _days_to(sale: str | None, today: date) -> int | None:
    try:
        return (date.fromisoformat(sale) - today).days if sale else None
    except ValueError:
        return None


def _card(ld: dict, today: date) -> dict:
    """One lead in plain words. Only what the lead row holds."""
    days = _days_to(ld.get("sale_date"), today)
    when = None
    if days is not None and days >= 0:
        when = ("sale today" if days == 0 else "sale tomorrow" if days == 1
                else f"sale in {days} days")
    a = ld.get("analysis") or {}
    return {
        "id": ld["id"], "address": ld["address"], "county": ld.get("county"),
        "score": ld["score"], "why": ld.get("why", [])[:3],
        "sale_date": ld.get("sale_date"), "sale_in": when,
        "judgment": ld.get("judgment"), "price": ld.get("price"),
        "profit": a.get("profit"), "verdict": a.get("verdict"),
        "sources": ld.get("sources", []), "status": ld.get("status"),
        "prop_id": ld.get("prop_id"), "handbill": _handbill(ld),
        "needs_numbers": not a,
    }


def _handbill(ld: dict) -> str | None:
    """The county's handbill page for a sheriff-sale lead (the finder keeps it in notes)."""
    m = re.search(r"https://[^\s]+/Poster/\d+", ld.get("notes") or "")
    return m[0] if m else None


def board(db, tenant_id, today: date | None = None) -> dict:
    today = today or _now().date()
    t = db.get(Tenant, tenant_id)
    stopped = bool(t and t.stopped_at)
    h = re_hub.hub(db, tenant_id, today)
    # Best first (the Lead Hub's own score order); a sale that already happened is not a deal
    live = [ld for ld in h["leads"]
            if not (ld.get("sale_date") and ld["sale_date"] < today.isoformat())]
    f = re_finder.board(db, tenant_id, today)
    p = re_pipeline.board(db, tenant_id, today)
    ps = portal.status(db, tenant_id)
    last_find = f["runs"][0] if f["runs"] else None
    last_pipe = p["runs"][0] if p["runs"] else None
    reads = [x["county"] for x in f["feeds"] if x["reads"]]
    paste = [x["county"] for x in f["feeds"] if not x["reads"]]
    find_bad = [f"{c['county']}: {c['error']}" for c in (last_find or {}).get("counties", [])
                if c.get("error")]
    jobs = [
        {"key": "find", "name": "Find deals",
         "what": (f"Reads the {', '.join(reads)} sheriff sale lists" if reads
                  else "No target county has a list Jackson can read"),
         "on": f["settings"]["auto"] and not stopped,
         "last": _when(last_find["at"]) if last_find else None,
         "result": last_find["line"] if last_find else "Hasn't run yet",
         "ok": None if not last_find else not find_bad,
         "next": (None if stopped or not f["settings"]["auto"]
                  else _next_run(p["runs"])),
         "paste_only": paste},
        {"key": "score", "name": "Score every lead",
         "what": "Re-scores every lead, puts the best owners on the trace list and drafts "
                 "letters for your yes. Never sends, calls, mails or buys.",
         "on": not stopped,
         "last": _when(last_pipe["at"]) if last_pipe else None,
         "result": (f"{len(live)} lead(s) scored" if last_pipe else "Hasn't run yet"),
         "ok": None if not last_pipe else True,
         "next": None if stopped else _next_run(p["runs"])},
        {"key": "portal", "name": "Investor portal link",
         "what": "Her portal reads only the deals you send it.",
         "on": ps["connected"], "last": None,
         "result": ("Connected" if ps["connected"]
                    else "Not linked to Jackson yet (needs its two Railway settings)"),
         "ok": ps["connected"], "next": None},
    ]
    return {
        "running": not stopped,
        "stopped_reason": t.stop_reason if stopped and t else None,
        "headline": _headline(stopped, live, h, today),
        "counts": {"leads": len(live), "new_today": h["new_today"],
                   "sales_this_week": len(h["sales_this_week"]),
                   "ready_to_send": len(ps["ready"]), "sent": len(ps["shared"])},
        "best": [_card(ld, today) for ld in live[:BEST_N]],
        "investor": {"connected": ps["connected"], "ready": ps["ready"],
                     "not_yet": ps["not_yet"][:5], "sent": ps["shared"],
                     "note": None if ps["connected"] else
                     "Her portal isn't linked to Jackson yet. A deal you send waits here "
                     "and shows in her portal once the link is set."},
        "jobs": jobs, "auto_find": f["settings"]["auto"],
        "autopilot": {"on": STATE["on"], "last_check": _when(STATE["last_check"])},
        "rule": "Every number here is a real row. Nothing is sent, called, mailed, bought "
                "or shared without your tap.",
    }


def _headline(stopped: bool, live: list, h: dict, today: date) -> str:
    if stopped:
        return "Jackson is stopped. Nothing runs until you press Resume."
    soon = [ld for ld in live if (_days_to(ld.get("sale_date"), today) or -1) in range(0, 8)]
    if not live:
        return "No deals yet. Press Find deals and Jackson reads the sheriff sale lists."
    bits = [f"{len(live)} deal(s) on the list"]
    if h["new_today"]:
        bits.append(f"{h['new_today']} new today")
    if soon:
        bits.append(f"{len(soon)} sale(s) this week")
    return ", ".join(bits) + "."


def find_now(db, tenant_id, user_id) -> dict:
    """The Find deals button: read the sale lists now, then score everything."""
    rec = re_finder.run(db, tenant_id, user_id)  # raises re_finder.Stopped on Global Stop
    try:
        re_pipeline.run(db, tenant_id, user_id, trigger="button")
    except re_pipeline.Stopped:
        pass
    return rec


# --- the autopilot ---

def _owner(db, tenant_id):
    return db.scalar(select(Membership.user_id).where(
        Membership.tenant_id == tenant_id, Membership.role == "owner",
        Membership.status == "active"))


def _since(runs: list[dict], start: datetime) -> bool:
    """Did any of these run records start at or after this moment?"""
    for r in runs:
        try:
            if datetime.fromisoformat(r["at"]) >= start:
                return True
        except (KeyError, ValueError):
            continue
    return False


def _morning(now: datetime) -> datetime | None:
    """Today's run time (7 AM in Steady's zone) as a moment, or None before it."""
    local = now.astimezone(ZoneInfo(TZ))
    if local.hour < HOUR:
        return None
    return local.replace(hour=HOUR, minute=0, second=0, microsecond=0)


def due(db, tenant_id, now: datetime | None = None) -> bool:
    """After 7 AM, and nothing has run the daily pipeline since 7 AM today."""
    start = _morning(now or _now())
    if start is None:
        return False
    return not _since(re_pipeline.board(db, tenant_id)["runs"], start)


def tick(maker, now: datetime | None = None, client=None, finder_client=None,
         only: list | None = None) -> dict:
    """One check over every tenant (or `only` these). Each tenant is its own transaction.
    Free steps only."""
    from .db import bind_tenant
    from .governance import audit

    now = now or _now()
    out = {"checked": 0, "ran": 0, "problems": []}
    with maker() as db:
        q = select(Tenant.id).where(Tenant.stopped_at.is_(None))
        if only is not None:
            q = q.where(Tenant.id.in_(only))
        tids = list(db.scalars(q))
    for tid in tids:
        out["checked"] += 1
        with maker() as db:
            try:
                bind_tenant(db, tid)
                if not due(db, tid, now):
                    continue
                uid = _owner(db, tid)
                if uid is None:
                    continue
                today = now.date()
                # A fresh read of the sale lists every morning, even if a button read them
                # late yesterday evening (that run is filed under today's UTC date).
                if re_finder.settings(db, tid)["auto"] and not _since(
                        re_finder.runs(db, tid), _morning(now)):
                    try:
                        re_finder.run(db, tid, uid, today, finder_client, trigger="daily")
                    except re_finder.Stopped:
                        raise re_pipeline.Stopped from None
                    except Exception as e:  # noqa: BLE001 - a county site being down
                        out["problems"].append(
                            f"the sheriff sale lists didn't answer ({type(e).__name__})")
                rec = re_pipeline.run(db, tid, uid, today, client, trigger="schedule",
                                      finder_client=finder_client)
                audit(db, tid, None, "re.pipeline_run", "Tenant", tid, counts=rec["counts"],
                      trigger="schedule")
                # Read today's county errors before commit: the tenant binding is
                # transaction-local, so after commit row-level security hides the runs.
                problems = _find_problems(db, tid, today)
                db.commit()
                out["ran"] += 1
                out["problems"] += problems
            except re_pipeline.Stopped:
                db.rollback()
            except Exception as e:  # noqa: BLE001 - one tenant failing never stops the rest
                db.rollback()
                log.exception("autopilot run failed")
                out["problems"].append(f"the daily run failed ({type(e).__name__})")
    STATE["last_check"] = now.isoformat(timespec="seconds")
    if out["ran"] or out["problems"]:
        STATE["last_run"] = now.isoformat(timespec="seconds")
        STATE["last_ok"] = not out["problems"]
        STATE["last_problems"] = out["problems"][:5]
    return out


def _find_problems(db, tenant_id, today: date) -> list[str]:
    """County names whose list wasn't read today. No lead data, no error text."""
    last = re_finder.runs(db, tenant_id, 1)
    if not last or last[0]["date"] != today.isoformat():
        return []
    return [f"{c['county']} list not read" for c in last[0]["counties"] if c.get("error")]


def health() -> dict:
    """For the public /health: on or off and when it last checked and ran. No data."""
    return {"on": STATE["on"], "started_at": STATE["started_at"],
            "last_check": STATE["last_check"], "last_run": STATE["last_run"],
            "last_ok": STATE["last_ok"], "problems": STATE["last_problems"]}


_thread: threading.Thread | None = None
_stop = threading.Event()


def start() -> bool:
    """Start the autopilot thread once per API process (FastAPI start-up)."""
    global _thread
    if not enabled() or (_thread and _thread.is_alive()):
        return False
    from .db import make_sessionmaker
    from .settings import load_settings

    url = load_settings().database_url
    if not url:
        log.warning("autopilot not started: DATABASE_URL is not set")
        return False
    maker = make_sessionmaker(url)

    def loop():
        if _stop.wait(FIRST_DELAY):
            return
        while not _stop.is_set():
            try:
                r = tick(maker)
                if r["ran"]:
                    log.info("autopilot: ran the daily real-estate run for %s tenant(s)",
                             r["ran"])
            except Exception:  # noqa: BLE001 - a failed check waits for the next one
                log.exception("autopilot check failed")
            _stop.wait(CHECK_SECONDS)

    STATE["on"] = True
    STATE["started_at"] = _now().isoformat(timespec="seconds")
    _thread = threading.Thread(target=loop, name="autopilot", daemon=True)
    _thread.start()
    log.info("autopilot started: daily real-estate run after %s:00 %s", HOUR, TZ)
    return True

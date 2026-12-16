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

from . import flip, portal, re_deal, re_finder, re_hub, re_intake, re_pipeline, re_verdict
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
    v = re_verdict.for_lead(ld, today)  # ADR-228: BUY / PASS / MAYBE in one line
    return {
        "call": v["call"], "line": v["line"], "max_offer": v["max_offer"],
        "est_profit": v["profit"], "confidence": v["confidence"], "risks": v["risks"],
        "deal_score": v.get("deal_score"), "grade": v.get("grade"),  # ADR-234
        "id": ld["id"], "address": ld["address"], "county": ld.get("county"),
        "score": ld["score"], "why": ld.get("why", [])[:3],
        "sale_date": ld.get("sale_date"), "sale_in": when,
        "judgment": ld.get("judgment"), "price": ld.get("price"),
        "profit": a.get("profit"), "verdict": a.get("verdict"),
        "sources": ld.get("sources", []), "status": ld.get("status"),
        "prop_id": ld.get("prop_id"), "handbill": _handbill(ld),
        "needs_numbers": not a,
        # what Work it up asks for, and what's already there to start from
        "missing": v["missing"], "arv": ld.get("arv"), "sqft": ld.get("sqft"),
        "rehab": ld.get("rehab"),
    }


def _handbill(ld: dict) -> str | None:
    """The county's handbill page for a sheriff-sale lead (the finder keeps it in notes)."""
    m = re.search(r"https://[^\s]+/Poster/\d+", ld.get("notes") or "")
    return m[0] if m else None


def _followups(db, tenant_id, today: date) -> dict | None:
    """ADR-235: how many seller follow-up touches are due and warm callbacks waiting."""
    from . import re_dispo

    try:
        f = re_dispo.followups(db, tenant_id, today)
    except Exception:  # noqa: BLE001 - Home must load even if this count fails
        return None
    return {"due": len(f["due"]), "warm": len(f["warm"]), "upcoming": f["upcoming"],
            "lines": [r["line"] for r in (f["warm"] + f["due"])[:5]], "rule": f["rule"]}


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
        **_deals(db, tenant_id, live, today),
        "new_deals": re_deal.latest(db, tenant_id),  # ADR-234: new BUYs from the daily run
        "followups": _followups(db, tenant_id, today),  # ADR-235
        "investor": {"connected": ps["connected"], "ready": ps["ready"],
                     "not_yet": ps["not_yet"][:5], "sent": ps["shared"],
                     "note": None if ps["connected"] else
                     "Her portal isn't linked to Jackson yet. A deal you send waits here "
                     "and shows in her portal once the link is set."},
        "blocker": _blocker(db, tenant_id),
        "jobs": jobs, "auto_find": f["settings"]["auto"],
        "autopilot": {"on": STATE["on"], "last_check": _when(STATE["last_check"])},
        "rule": "Every number here is a real row. Nothing is sent, called, mailed, bought "
                "or shared without your tap.",
    }


VARS_WHERE = "Railway: Jackson OS, Jaxon-core, Variables"


def _blocker(db, tenant_id) -> dict | None:
    """Why the leads can't turn into BUY or PASS on their own, said on the Home itself.
    Comps (the ARV) come from RentCast in Steady's counties; when RentCast is off or refuses
    the key, every lead stays MAYBE and the Home used to show only the MAYBEs. Names of the
    Railway variables only, never a value."""
    from . import rentcast_comps

    try:
        st = rentcast_comps.status(db, tenant_id)
    except Exception:  # noqa: BLE001 - Home must load even if this check fails
        return None
    err = st.get("last_error") or {}
    meanwhile = ("Until then, press Work it up on any lead below, type its ARV and size, and "
                 "Jackson calls it BUY or PASS on the spot.")
    if st["mode"] == "off":
        return {"key": "rentcast_off", "title": "Jackson can't get comps, so no lead can "
                "become a BUY", "line": st["line"],
                "fix": [f"Put the RentCast API key in RENTCAST_API_KEY ({VARS_WHERE}).",
                        "Set RENTCAST_MONTHLY_CALLS to the plan's included lookups.",
                        "Press Find deals."],
                "vars": ["RENTCAST_API_KEY", "RENTCAST_MONTHLY_CALLS"], "meanwhile": meanwhile,
                "test": False}
    if st["mode"] == "needs_limit":
        return {"key": "rentcast_limit", "title": "Jackson can't get comps, so no lead can "
                "become a BUY", "line": st["line"],
                "fix": [f"Set RENTCAST_MONTHLY_CALLS ({VARS_WHERE}) to the plan's included "
                        "lookups, so Jackson never runs into overage charges.",
                        "Press Find deals."],
                "vars": ["RENTCAST_MONTHLY_CALLS"], "meanwhile": meanwhile, "test": False}
    if err.get("kind") == "config":
        fix = (["Sign in at app.rentcast.io and open the API dashboard.",
                "Turn on an API plan for this key (RentCast says the key isn't on an active "
                "one), or make a new key under a plan that is active and put it in "
                f"RENTCAST_API_KEY ({VARS_WHERE}).",
                "Set RENTCAST_MONTHLY_CALLS to that plan's included lookups.",
                "Press Test RentCast below (one lookup), then Find deals."]
               if err.get("code") in (401, 402, 403) else
               ["Check the RentCast account and key, then press Test RentCast below."])
        return {"key": "rentcast_refused", "title": "RentCast is refusing Jackson's comps "
                "lookups, so no lead can become a BUY",
                "line": err.get("line") or "RentCast refused the lookup.",
                "since": _when(err.get("at")), "fix": fix,
                "vars": ["RENTCAST_API_KEY", "RENTCAST_MONTHLY_CALLS"],
                "meanwhile": meanwhile, "test": True}
    return None


def _verdicts(db, tenant_id, live: list, today: date) -> list[dict]:
    """ADR-228: a verdict for every live lead and every typed address not yet a deal."""
    out = []
    for ld in live:
        if ld.get("status") in ("dismissed",):
            continue
        v = re_verdict.for_lead(ld, today)
        out.append({**v, "key": f"lead:{ld['id']}", "kind": "lead", "id": ld["id"],
                    "county": ld.get("county"), "sale_date": ld.get("sale_date"),
                    "sale_in": _card(ld, today)["sale_in"], "handbill": _handbill(ld),
                    "prop_id": ld.get("prop_id")})
    leads_props = {ld.get("prop_id") for ld in live if ld.get("prop_id")}
    for p in re_intake.properties(db, tenant_id):
        if p.get("deal_id") or p["id"] in leads_props or p.get("stage") == "dead":
            continue
        v = re_verdict.for_property(p, re_intake.analysis(db, tenant_id, p, today))
        out.append({**v, "key": f"prop:{p['id']}", "kind": "property", "id": p["id"],
                    "county": p.get("county"), "sale_date": None, "sale_in": None,
                    "handbill": None, "prop_id": p["id"]})
    return out


def _deals(db, tenant_id, live: list, today: date) -> dict:
    vs = _verdicts(db, tenant_id, live, today)
    # ADR-232: a BUY the lender will likely outbid ranks below one Steady can win
    # ADR-234: then by the deal score (profit, return, cushion, comps, timing)
    buys = sorted((v for v in vs if v["call"] == "BUY"), key=re_deal.rank_key)
    maybe = [v for v in vs if v["call"] == "MAYBE"]
    missing: dict[str, int] = {}
    for v in maybe:
        for m in v["missing"]:
            k = m.split(":")[0] + ": " + m.split(":", 1)[1].strip().split(".")[0][:220]
            missing[k] = missing.get(k, 0) + 1
    return {"deals": buys[:BEST_N],
            "verdicts": {"buy": len(buys), "maybe": len(maybe),
                         "pass": sum(1 for v in vs if v["call"] == "PASS"),
                         "top_missing": sorted(missing.items(), key=lambda x: -x[1])[:3]},
            "verdict_rule": re_verdict.LABEL}


def find_deal(db, tenant_id, key: str, today: date | None = None) -> dict:
    today = today or _now().date()
    kind, _, ident = key.partition(":")
    if kind == "lead":
        ld = next((x for x in re_hub.hub(db, tenant_id, today)["leads"] if x["id"] == ident),
                  None)
        if ld is None:
            raise KeyError(key)
        return {**re_verdict.for_lead(ld, today), "kind": "lead", "id": ident, "lead": ld}
    if kind == "prop":
        p = next((x for x in re_intake.properties(db, tenant_id) if x["id"] == ident), None)
        if p is None:
            raise KeyError(key)
        return {**re_verdict.for_property(p, re_intake.analysis(db, tenant_id, p, today)),
                "kind": "property", "id": ident, "prop": p}
    raise KeyError(key)


def _gate(db, tenant_id, v: dict) -> dict | None:
    """The investor's protected return gate (ADR-213) on the numbers that would be sent:
    price (or the max bid), ARV, rehab, PA defaults, fixed-return terms."""
    from . import waterfall

    n = v["numbers"]
    if not (n.get("arv") and n.get("rehab") and v.get("max_offer")):
        return None
    price = n["price"]["value"] if n.get("price") else v["max_offer"]
    county = (v.get("lead") or v.get("prop") or {}).get("county")
    pa = re_intake.flip_research.pa_defaults(v["address"], county, price, None, None)
    try:
        a = flip.analyze(flip.clean({
            "address": v["address"], "asking_price": price, "arv": n["arv"]["value"],
            "rehab": n["rehab"]["value"], "months": re_intake.flip_research.SCOPES["mid"][
                "months"][1], "selling_pct": pa["selling_pct"],
            "holding_monthly": pa["holding_monthly"], "closing_buy": pa["closing_buy"],
            "investor_terms": "flat", "wf_settings": waterfall.settings(db, tenant_id),
            "wf": {"scope": "mid", "days": waterfall.DEFAULT_DAYS}}))
    except flip.Refused as e:
        return {"passed": False, "words": str(e)}
    w = a.get("waterfall")
    return {"passed": w["gate"]["passed"], "words": w["gate"]["words"]} if w else None


def preview(db, tenant_id, key: str) -> dict:
    """ADR-228: what the investor would see, before anything is sent. Saves nothing."""
    v = find_deal(db, tenant_id, key)
    ps = portal.status(db, tenant_id)
    n = v["numbers"]
    sees = [f"Address: {v['address']}"]
    if n.get("price"):
        sees.append(f"Price: ${n['price']['value']:,} ({n['price']['source']})")
    elif v["max_offer"]:
        sees.append(f"Most to pay: ${v['max_offer']:,} (70% of ARV minus rehab; sheriff "
                    "sale, no asking price)")
    if n.get("arv"):
        sees.append(f"ARV: ${n['arv']['value']:,} ({n['arv']['source']}"
                    + (f", {n['arv']['date']}" if n['arv'].get('date') else "") + ")")
    if n.get("rehab"):
        sees.append(f"Rehab: ${n['rehab']['value']:,} ({n['rehab']['source']})")
    if v["profit"] is not None:
        sees.append(f"Profit: about ${v['profit']:,} (Jackson's estimate)")
    gate = _gate(db, tenant_id, v) if v["call"] == "BUY" else None
    why_not = None
    if v["call"] != "BUY":
        why_not = f"Only BUY deals go to the investor; this one is {v['call']}."
    elif gate and not gate["passed"]:
        why_not = (f"Her protected return says no: {gate['words']} Work it on the Deal "
                   "Desk (lower the price or the rehab) before it can go.")
    can = why_not is None
    return {"key": key, "call": v["call"], "line": v["line"], "investor_sees": sees,
            "risks": v["risks"], "label": v["label"], "can_send": can, "gate": gate,
            "why_not": why_not,
            "connected": ps["connected"],
            "after": ("She sees it in her portal right away; you can take it back on the "
                      "Deal Desk." if ps["connected"] else
                      "Her portal isn't linked yet, so it waits and shows once the link is "
                      "set."),
            "rule": "Nothing is sent until you press Approve and send."}


def send(db, tenant_id, user_id, key: str) -> dict:
    """ADR-228: Steady pressed Approve and send on the preview. Opens the property record,
    puts the deal on the Deal Desk (price = the asking price, or for a sheriff sale the
    max bid, labelled) and shares it to the investor portal. The protected return gate
    still decides: a blocked deal stays on the Deal Desk, unsent, and says why."""
    v = find_deal(db, tenant_id, key)
    if v["call"] != "BUY":
        raise flip.Refused(f"only BUY deals go to the investor; this one is {v['call']}")
    gate = _gate(db, tenant_id, v)
    if gate and not gate["passed"]:  # nothing is created or sent
        raise flip.Refused(f"her protected return says no: {gate['words']}")
    if v["kind"] == "lead":
        ld = v["lead"]
        prop_id = ld.get("prop_id") or re_hub.to_record(db, tenant_id, user_id, ld["id"])["id"]
    else:
        prop_id = v["id"]
    p = re_intake.view(db, tenant_id, prop_id)
    facts = p.get("facts") or {}
    fix = {}
    if facts.get("asking_price") is None:
        fix["asking_price"] = v["max_offer"]
        fix["note"] = (f"Price = Jackson's max bid ${v['max_offer']:,} (70% of ARV minus "
                       "rehab) for the sheriff sale, not a seller's asking price.")
    for k in ("arv", "rehab"):
        if facts.get(k) is None and v["numbers"].get(k):
            fix[k] = v["numbers"][k]["value"]
    if fix:
        fix["facts_src"] = {
            "asking_price": "Jackson's max bid (70% rule) for the sheriff sale",
            **{k: v["numbers"][k]["source"] for k in ("arv", "rehab") if k in fix}}
        re_intake.update(db, tenant_id, user_id, prop_id, fix)
    deal = re_intake.to_deal(db, tenant_id, user_id, prop_id)
    portal.share(db, tenant_id, user_id, deal["id"], True)  # Refused if the gate blocks
    ps = portal.status(db, tenant_id)
    price = fix.get("asking_price") or facts.get("asking_price")
    done = [f"Opened the property record for {v['address']}.",
            "Put it on the Deal Desk" + (f" at ${round(price):,}" if price else "")
            + (" (Jackson's max bid for the sheriff sale)" if "asking_price" in fix else "")
            + ".",
            "Sent it to her investor portal: she sees it now." if ps["connected"] else
            "Marked it for her investor portal. It shows there once the portal is linked: "
            f"{' and '.join(ps['vars'])} in {VARS_WHERE}."]
    nxt = ["Draft buyer emails for it (drafts only, into Preview; nothing is sent)."]
    return {"sent": True, "deal_id": deal["id"], "prop_id": prop_id,
            "connected": ps["connected"], "address": v["address"], "done": done,
            "next": nxt, "lead_id": v["id"] if v["kind"] == "lead" else None}


def _headline(stopped: bool, live: list, h: dict, today: date) -> str:
    if stopped:
        return "Jackson is stopped. Nothing runs until you press Resume."
    soon = [ld for ld in live if (_days_to(ld.get("sale_date"), today) or -1) in range(0, 8)]
    if not live:
        return "No deals yet. Press Find deals and Jackson reads the sheriff sale lists."
    bits = [f"{len(live)} lead(s) on the list"]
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

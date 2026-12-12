"""ADR-198: paid property data and skip tracing (BatchData), with Steady's cap.

Two providers:
- Manual: the free public-record checklist (ADR-193). It stays the fallback and always works.
- BatchData: owner contact data (skip trace) and sold comps for any county.

BatchData is MOCK until all three of these are in place:
- BATCHDATA_API_TOKEN is set;
- BATCHDATA_CENTS_PER_RECORD is set (his plan's price, so every cost is shown first);
- Steady (the tenant owner) has saved a budget cap. The cap has a per-run limit and a hard
  daily limit.

Without the cap, nothing runs. With it, each batch is checked before anything starts:
- its estimate (records x price) must fit the per-run cap;
- today's spend plus that estimate must fit the daily cap;
- it still goes to Approvals and is shown in Preview with who and what it covers and the
  cost. Skip tracing is personal data, so it needs its own yes as well.

Spending is recorded in the tenant ledger (reserve, then settle at the real matched count)
and on the pipeline board (ADR-197), with the cost per record.

Rule Zero:
- every phone, email and comp is exactly what BatchData returned, labelled with the source
  and the date;
- Do-Not-Call and litigator flags are kept, and those numbers are marked "listed" so no call
  or text list ever includes them;
- a number the provider did not flag is still "unknown" until the compliance gate's own scrub
  (ADR-199).

Jackson never buys credits, never raises a cap, and never contacts anyone from here.
"""

import json
import os
import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from . import flip, re_hub, re_pipeline, re_skip
from .connectors import realestate as RE
from .models import MemoryRecord

CAP_KEY = "re:datacap"
INBOX_KEY = "re:inbox:"
MAX_BATCH = 50  # leads in one run
MAX_PER_RUN_CENTS = 50_000  # the most a single run's cap can be ($500)
MAX_DAILY_CENTS = 200_000  # the most a daily cap can be ($2,000)
KINDS = {"skip_trace": "Skip trace (owner phones and emails)",
         "comps": "Sold comps and ARV range"}
COMPS_TAKE = 10  # comps asked for per lead (each returned record is billed)


def _now() -> datetime:
    return datetime.now(UTC)


def _price() -> int | None:
    v = os.environ.get("BATCHDATA_CENTS_PER_RECORD") or ""
    return int(v) if v.isdigit() else None


def get_cap(db, tenant_id) -> dict | None:
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == CAP_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()))
    if r is None:
        return None
    c = json.loads(r.content)
    return c if c.get("per_run_cents") else None


def set_cap(db, tenant_id, user_id, raw: dict) -> dict | None:
    """Only the tenant owner calls this (the route checks). 0 or blank turns paid data off."""
    per = flip._num(raw.get("per_run"), "per_run", 0, MAX_PER_RUN_CENTS / 100)
    day = flip._num(raw.get("daily"), "daily", 0, MAX_DAILY_CENTS / 100)
    old = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == CAP_KEY,
        MemoryRecord.status == "active"))
    if not per:
        body = {"per_run_cents": 0, "daily_cents": 0, "off_at": _now().isoformat()}
    else:
        if not day:
            raise flip.Refused("set a daily cap too: no paid data runs without one")
        if day < per:
            raise flip.Refused("the daily cap can't be lower than the per-run cap")
        body = {"per_run_cents": round(per * 100), "daily_cents": round(day * 100),
                "set_by": str(user_id) if user_id else None,
                "set_at": _now().isoformat(timespec="seconds")}
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=CAP_KEY, impact="high", source_type="owner",
                        created_by_user=user_id, content=json.dumps(body),
                        supersedes_id=old.id if old is not None else None))
    db.flush()
    return get_cap(db, tenant_id)


def spent_today(db, tenant_id) -> int:
    today = _now().date().isoformat()
    return sum(c["cents"] for c in re_pipeline.costs(db, tenant_id)
               if c["date"] == today and c.get("provider") == "batchdata")


def status(db, tenant_id) -> dict:
    cap = get_cap(db, tenant_id)
    price = _price()
    spent = spent_today(db, tenant_id)
    if not RE.configured():
        mode, line = "MOCK", ("MOCK: no BATCHDATA_API_TOKEN. Nothing is looked up or paid "
                              "for. The free manual checklist works now.")
    elif price is None:
        mode, line = "needs_price", ("Token set, but BATCHDATA_CENTS_PER_RECORD isn't: "
                                     "Jackson can't show the cost first, so nothing runs.")
    elif cap is None:
        mode, line = "needs_cap", ("Connected. Nothing runs until you set a per-run and a "
                                   "daily cap below.")
    else:
        mode, line = "ready", (f"Ready within your caps: ${cap['per_run_cents'] / 100:,.2f} "
                               f"per run, ${cap['daily_cents'] / 100:,.2f} a day. Every run "
                               "still needs your yes in Approvals.")
    return {"mode": mode, "line": line, "cents_per_record": price, "cap": cap,
            "spent_today_cents": spent,
            "left_today_cents": max(0, cap["daily_cents"] - spent) if cap else 0,
            "kinds": [{"key": k, "label": v} for k, v in KINDS.items()],
            "max_batch": MAX_BATCH, "comps_per_lead": COMPS_TAKE,
            "fallback": "Manual public-record checklist (free): the trace queue below.",
            "never": "Jackson never buys credits, never raises your cap and never contacts "
                     "anyone from here."}


def records_for(kind: str, n: int) -> int:
    return n * (COMPS_TAKE if kind == "comps" else 1)


def check(db, tenant_id, kind: str, n: int) -> dict:
    """The cap check, before a run starts and again before it spends."""
    if kind not in KINDS:
        raise flip.Refused("kind: skip_trace or comps")
    st = status(db, tenant_id)
    if st["mode"] != "ready":
        raise flip.Refused(st["line"])
    if not 1 <= n <= MAX_BATCH:
        raise flip.Refused(f"pick 1 to {MAX_BATCH} leads")
    est = records_for(kind, n) * st["cents_per_record"]
    cap = st["cap"]
    if est > cap["per_run_cents"]:
        raise flip.Refused(f"est. ${est / 100:,.2f} is over your per-run cap of "
                           f"${cap['per_run_cents'] / 100:,.2f}: pick fewer leads")
    if st["spent_today_cents"] + est > cap["daily_cents"]:
        raise flip.Refused(f"est. ${est / 100:,.2f} would pass today's cap "
                           f"(${st['left_today_cents'] / 100:,.2f} left of "
                           f"${cap['daily_cents'] / 100:,.2f})")
    return {"estimate_cents": est, "records": records_for(kind, n), **st}


def _leads(db, tenant_id, ids: list[str]) -> list[dict]:
    have = {ld["id"]: ld for ld in (re_hub._lead(r) for r in re_hub._rows(db, tenant_id))}
    missing = [i for i in ids if i not in have]
    if missing:
        raise KeyError(missing[0])
    return [have[i] for i in ids]


def _addr(ld: dict) -> dict:
    """'45 Pine Rd, York, PA 17401' -> street / city / state / zip, as typed."""
    parts = [p.strip() for p in ld["address"].split(",")]
    out = {"street": parts[0]}
    rest = " ".join(parts[1:])
    z = re.search(r"\b(\d{5})\b", rest)
    if z:
        out["zip"] = z[1]
    if len(parts) > 1:
        out["city"] = parts[1]
    s = re.search(r"\b([A-Z]{2})\b", rest.upper())
    out["state"] = s[1] if s else "PA"
    return out


def start(db, tenant_id, writer, kind: str, lead_ids: list[str]) -> dict:
    from .runs import CommandError, create_run

    ids = list(dict.fromkeys(str(i) for i in lead_ids or []))
    c = check(db, tenant_id, kind, len(ids))
    leads = _leads(db, tenant_id, ids)
    for ld in leads:
        RE.address(_addr(ld))  # refuse an address BatchData can't take before asking
    title = (f"{KINDS[kind]} via BatchData: {len(ids)} lead(s), est. "
             f"${c['estimate_cents'] / 100:,.2f}")
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "BUILD", "objective": title[:300],
            "idempotency_key": f"re-data-{uuid.uuid4().hex}", "business_id": None},
            first_task={"kind": "re_data_batch", "title": title[:200], "tool_scope": [],
                        "input": {"kind": kind, "lead_ids": ids}})
    except CommandError as e:
        db.rollback()
        raise flip.Refused(e.message) from None
    return {"run_id": str(run.id), "estimate_cents": c["estimate_cents"],
            "records": c["records"], "leads": [ld["address"] for ld in leads],
            "how": "Nothing is looked up or paid for until you approve it in Approvals."}


def _trace_contacts(lead: dict, res: dict, day: str) -> list[dict]:
    src = f"BatchData skip trace {day}"
    out = []
    for p in res["people"]:
        blocked = p["dnc"] or p["litigator"]
        email = (p["emails"] or [""])[0]
        phones = p["phones"] or [{"number": "", "dnc": False}]
        for i, ph in enumerate(phones[:3]):
            listed = blocked or ph.get("dnc")
            flags = [w for w, on in (("person on a Do-Not-Call list", p["dnc"]),
                                     ("TCPA litigator", p["litigator"]),
                                     ("number on a Do-Not-Call list", ph.get("dnc"))) if on]
            out.append({"name": p["name"] or "(no name returned)", "role": "owner",
                        "phone": ph.get("number") or "", "email": email if i == 0 else "",
                        "mail": "", "source": src,
                        "notes": ("; ".join(flags) or "provider did not flag this number: "
                                  "scrub it before any call")[:300],
                        "dnc": "listed" if listed else "unknown", "consent": "none"})
    return out


def batch_handler(ctx):
    from .policy import Action, Category
    from .worker import TaskResult

    inp = ctx.input or {}
    kind, ids = inp.get("kind"), list(inp.get("lead_ids") or [])
    with ctx.db_session() as db:
        c = check(db, ctx.tenant_id, kind, len(ids))  # the caps again, at run time
        leads = _leads(db, ctx.tenant_id, ids)
    est, price = c["estimate_cents"], c["cents_per_record"]
    names = "; ".join(ld["address"] for ld in leads)
    desc = (f"{KINDS[kind]} via BatchData for {len(ids)} lead(s): {names[:400]}. Est. "
            f"${est / 100:,.2f} at {price}c per record, inside your caps "
            f"(${c['cap']['per_run_cents'] / 100:,.2f} per run, "
            f"${c['left_today_cents'] / 100:,.2f} left today).")
    if kind == "skip_trace":
        ctx.authorize(Action(Category.SENSITIVE_DATA, "Personal data: " + desc, est,
                             channel="property_data"))
    ctx.authorize(Action(Category.SPEND, desc, est, channel="property_data", always_ask=True))
    reservation = ctx.reserve_budget(est, desc)
    api = RE.client()
    day = _now().date().isoformat()
    billed = done = 0
    results = []
    for ld in leads:
        if (billed + records_for(kind, 1)) * price > est:
            break  # never past what was approved
        if kind == "skip_trace":
            res = api.skip_trace(_addr(ld))
            billed += res["matched"]
            results.append((ld, res))
        else:
            comps = api.comps(_addr(ld), 1.0, COMPS_TAKE)
            billed += max(len(comps), 0)
            results.append((ld, comps))
        done += 1
    paid = min(billed * price, est)
    ctx.settle_spend(reservation, paid, desc)
    found = 0
    with ctx.db_session() as db:  # the worker only adds rows; the API applies them
        for n, (ld, res) in enumerate(results):
            if kind == "skip_trace":
                payload = {"kind": kind, "lead_id": ld["id"],
                           "contacts": _trace_contacts(ld, res, day), "day": day}
                found += len(payload["contacts"])
            else:
                payload = {"kind": kind, "lead_id": ld["id"], "comps": res, "day": day}
                found += 1 if len([c for c in res if c.get("last_sale_price") and
                                   c.get("sqft")]) >= 3 else 0
            db.add(MemoryRecord(tenant_id=ctx.tenant_id, kind="project_state",
                                epistemic="fact", key=f"{INBOX_KEY}{ctx.run_id}:{n}",
                                impact="low", source_type="tool",
                                content=json.dumps(payload)))
        re_pipeline.add_cost(db, ctx.tenant_id, None,
                             "traced" if kind == "skip_trace" else "analyzed", paid,
                             f"BatchData {kind}: {done} lead(s), {billed} record(s)", billed,
                             provider="batchdata")
        db.commit()
    what = "contact(s)" if kind == "skip_trace" else "ARV range(s)"
    return TaskResult({"kind": kind, "leads": done, "records": billed, "cost_cents": paid,
                       "found": found, "summary": f"BatchData {kind}: {done} lead(s), "
                       f"{billed} billed record(s), ${paid / 100:,.2f}; {found} {what}"})


def apply_inbox(db, tenant_id) -> int:
    """Put finished BatchData results on the leads and the trace queue (API side)."""
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{INBOX_KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()
    for r in rows:
        p = json.loads(r.content)
        try:
            if p["kind"] == "skip_trace":
                re_skip.queue(db, tenant_id, None, p["lead_id"])
                for c in p["contacts"]:
                    try:
                        re_skip.update(db, tenant_id, None, p["lead_id"], {"contact": {
                            **c, "id": uuid.uuid4().hex[:10]}})
                    except flip.Refused:  # a malformed number or email is left out
                        continue
            else:
                _save_comps(db, tenant_id, p["lead_id"], p["comps"], p["day"])
        except KeyError:  # the lead was removed since
            pass
        r.status = "superseded"
    if rows:
        db.flush()
    return len(rows)


def _save_comps(db, tenant_id, lead_id: str, comps: list[dict], day: str) -> int:
    from . import flip_research as fr

    rows = [r for r in re_hub._rows(db, tenant_id) if r.key == f"{re_hub.LEAD_KEY}{lead_id}"]
    if not rows:
        return 0
    cur = re_hub._lead(rows[-1])
    usable = [{"address": c["address"], "sale_price": round(float(c["last_sale_price"])),
               "sqft": round(float(c["sqft"])),
               "per_sqft": round(float(c["last_sale_price"]) / float(c["sqft"])),
               "date": c.get("last_sale_date"), "source": f"BatchData property search {day}"}
              for c in comps if c.get("last_sale_price") and c.get("sqft")]
    cur["comps"] = usable[:8]
    cur["researched"] = day
    cur["research_note"] = f"{len(usable)} BatchData sold comp(s) with price and size"
    rng = fr.arv_range(usable, cur.get("sqft"))
    if rng and not cur.get("arv"):
        cur.update(arv=rng["base"], arv_range=[rng["low"], rng["high"]],
                   arv_is=f"ESTIMATE from {rng['from']} BatchData sold comps")
    cur["analysis"] = re_hub.analyze_lead(cur)
    cur["updated"] = day
    re_hub._save(db, tenant_id, None, cur, rows[-1])
    db.flush()
    return 1 if rng else 0

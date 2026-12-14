"""ADR-197: the Real Estate daily pipeline run and its stage board.

One pipeline, from a list to a contract:
- ingest (lists pasted or uploaded in the Lead Hub);
- dedupe by address;
- analyze (ARV from public sold comps with links, rehab, max offer);
- score;
- skip trace;
- compliance check;
- outreach queue;
- approvals;
- sent;
- reply;
- appointment;
- offer;
- contract.

Each stage is a column on the board, with a real count and the real money spent at that
stage. A stage with nothing in it shows 0 and $0.

The daily run happens the first time an owner or admin opens Home each day, or when someone
presses Run. It runs in the API, not the background worker: the worker may add memory but
never rewrite it, and the run updates leads. It does only the free steps:
- it proposes ARV from public sold comps (Philadelphia today);
- it re-scores every lead;
- it puts the best new leads on the manual skip-trace queue;
- it drafts letters (into Preview) for traced owners who have a mailing address of record.

It never buys data, never runs a paid provider, never sends, calls or mails. Paid skip
tracing waits for Steady's per-run cap (ADR-198). Every outbound waits for his yes in
Approvals.

Outcomes (sent, replied, appointment, offer, contract, dead) are logged by a person, with
the lead they belong to. Rule Zero: no count here is estimated, and nothing is invented.
"""

import json
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, select

from . import (
    flip,
    re_email,
    re_finder,
    re_gate,
    re_hub,
    re_market,
    re_outreach,
    re_skip,
    wholesaler,
)
from .models import ContentItem, MemoryRecord, Tenant

RUN_KEY = "re:run:"
EVENT_KEY = "re:event:"
COST_KEY = "re:cost:"
HOT = 50  # score at or above this is worth tracing (the hub's ranking rule, not a valuation)
TRACE_PER_DAY = 5  # new leads put on the manual trace queue per daily run
DRAFTS_PER_DAY = 10  # letters drafted into Preview per daily run
SELLER_KINDS = ("seller_letter", "seller_postcard", "seller_text", "seller_call",
                "seller_email")
OUTCOMES = {  # kind: label
    "sent": "Sent (letter mailed, email sent, call made or text sent)",
    "replied": "Seller replied",
    "appointment": "Appointment set",
    "offer": "Offer made",
    "contract": "Under contract (purchase agreement with the right to assign)",
    "assigned": "Assigned / closed to a buyer",  # ADR-211
    "dead": "Dead (not selling, wrong owner, opted out)",
}
CHANNELS = ("mail", "email", "text", "call", "in_person", "other")
STAGES = [  # key, label, where the count comes from
    ("ingested", "Leads in", "every lead imported in the Lead Hub, dismissed ones included"),
    ("unique", "Unique addresses", "after merging duplicates by address"),
    ("analyzed", "Analyzed", "leads with ARV, rehab and a max offer"),
    ("hot", f"Scored {HOT}+", f"leads scoring {HOT} or more"),
    ("traced", "Skip traced", "owners found, with where each contact came from"),
    ("cleared", "Passed compliance", "traced contacts that may be contacted on at least one "
     "channel"),
    ("queued", "Outreach queued", "seller drafts in Preview and prepared seller emails, "
     "waiting for your yes"),
    ("approved", "Approved", "seller drafts you approved and approved emails not yet sent"),
    ("sent", "Sent", "logged as sent"),
    ("replied", "Replied", "logged as replied"),
    ("appointment", "Appointments", "logged as an appointment"),
    ("offer", "Offers", "logged as an offer"),
    ("contract", "Contracts", "logged as under contract"),
]


def _now() -> datetime:
    return datetime.now(UTC)


def _records(db, tenant_id, prefix: str):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{prefix}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _put(db, tenant_id, user_id, key: str, body: dict, old: MemoryRecord | None = None):
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact", key=key,
                        impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body), supersedes_id=old.id if old else None))


# --- costs: written by paid steps (ADR-198 onward); none today ---

def add_cost(db, tenant_id, user_id, stage: str, cents: int, what: str,
             records: int = 0, provider: str | None = None) -> dict:
    """Record real money spent at a stage. Only a step that actually paid calls this."""
    if stage not in {s[0] for s in STAGES}:
        raise flip.Refused(f"no such stage: {stage}")
    if cents < 0:
        raise flip.Refused("a cost can't be negative")
    c = {"id": uuid.uuid4().hex[:12], "stage": stage, "cents": int(cents),
         "records": int(records), "what": what[:300], "date": _now().date().isoformat(),
         "provider": provider,
         "per_record_cents": round(cents / records, 2) if records else None}
    _put(db, tenant_id, user_id, f"{COST_KEY}{c['id']}", c)
    db.flush()
    return c


def costs(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in _records(db, tenant_id, COST_KEY)]


# --- outcomes: logged by Steady or Akeem ---

def log_outcome(db, tenant_id, user_id, raw: dict) -> dict:
    kind = str(raw.get("kind") or "")
    if kind not in OUTCOMES:
        raise flip.Refused("outcome: " + ", ".join(OUTCOMES))
    channel = str(raw.get("channel") or "other")
    if channel not in CHANNELS:
        raise flip.Refused("channel: " + ", ".join(CHANNELS))
    lead_id = str(raw.get("lead_id") or "")
    lead = next((re_hub._lead(r) for r in re_hub._rows(db, tenant_id)
                 if r.key == f"{re_hub.LEAD_KEY}{lead_id}"), None)
    if lead is None:
        raise KeyError(lead_id)
    when = raw.get("date")
    day = re_hub.parse_date(str(when)) if when else _now().date().isoformat()
    if not day:
        raise flip.Refused("date: like 2026-12-07")
    if day > _now().date().isoformat():
        raise flip.Refused("an outcome can't be in the future")
    e = {"id": uuid.uuid4().hex[:12], "lead_id": lead_id, "address": lead["address"],
         "kind": kind, "channel": channel, "date": day,
         "note": " ".join(str(raw.get("note") or "").split())[:300],
         "logged": _now().isoformat(timespec="seconds")}
    _put(db, tenant_id, user_id, f"{EVENT_KEY}{e['id']}", e)
    db.flush()
    return e


def outcomes(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in _records(db, tenant_id, EVENT_KEY)]


# --- the board ---

def _seller_drafts(db, tenant_id) -> dict:
    rows = db.execute(select(ContentItem.status, func.count()).where(
        ContentItem.tenant_id == tenant_id, ContentItem.kind.in_(SELLER_KINDS)).group_by(
        ContentItem.status)).all()
    return {s: n for s, n in rows}


def counts(db, tenant_id, today: date | None = None) -> dict:
    today = today or _now().date()
    leads = [re_hub._lead(r) for r in re_hub._rows(db, tenant_id)]
    live = [ld for ld in leads if ld["status"] != "dismissed"]
    traces = re_skip.board(db, tenant_id, today)["queue"]
    by_id = {ld["id"]: ld for ld in leads}
    contacts = [c for t in traces for c in t["contacts"]]
    drafts = _seller_drafts(db, tenant_id)
    mail = re_email.pipeline_counts(db, tenant_id)
    ev = outcomes(db, tenant_id)

    def leads_with(kind):  # each lead counts once per stage
        return len({e["lead_id"] for e in ev if e["kind"] == kind})
    n = {
        "ingested": len(leads),
        "unique": len(live),
        "analyzed": sum(1 for ld in live if ld.get("analysis")),
        "hot": sum(1 for ld in live if re_hub.score(ld, today)[0] >= HOT),
        "traced": sum(1 for t in traces if t["status"] == "found"),
        "cleared": sum(1 for t in traces for c in t["contacts"]
                       if re_gate.cleared(db, tenant_id, by_id.get(t["lead_id"], t), c)),
        "queued": drafts.get("in_review", 0) + drafts.get("draft", 0) + mail["queued"],
        "approved": drafts.get("approved", 0) + drafts.get("scheduled", 0)
        + drafts.get("published", 0) + mail["approved"],
    }
    for k in ("sent", "replied", "appointment", "offer", "contract"):
        n[k] = leads_with(k)
    extra = {"stacked": sum(1 for ld in live if len(set(ld.get("sources") or [])) > 1),
             "with_comps": sum(1 for ld in live if ld.get("comps")),
             "dismissed": len(leads) - len(live),
             "blocked_contacts": len(contacts) - n["cleared"],
             "dead": leads_with("dead"),
             # ADR-211: the wholesaler's stages
             "conversation": len({e["lead_id"] for e in ev
                                  if e["kind"] in ("replied", "appointment")}),
             "assigned": leads_with("assigned")}
    return {"n": n, "extra": extra}


def board(db, tenant_id, today: date | None = None) -> dict:
    today = today or _now().date()
    c = counts(db, tenant_id, today)
    spent = {}
    for x in costs(db, tenant_id):
        spent[x["stage"]] = spent.get(x["stage"], 0) + x["cents"]
    total = sum(spent.values())
    stages = [{"key": k, "label": label, "from": src, "n": c["n"][k],
               "cost_cents": spent.get(k, 0)} for k, label, src in STAGES]
    deals = flip.board(db, tenant_id)
    desk = {col["key"]: len(col["deals"]) for col in deals["columns"]}
    runs = [json.loads(r.content) for r in _records(db, tenant_id, RUN_KEY)]
    runs.sort(key=lambda r: r["date"], reverse=True)
    n = c["n"]
    return {
        "date": today.isoformat(), "stages": stages, "extra": c["extra"],
        "spent_cents": total,
        "cost_per_lead_cents": round(total / n["unique"]) if total and n["unique"] else None,
        "cost_per_contract_cents": (round(total / n["contract"])
                                    if total and n["contract"] else None),
        "deal_desk": {"offer": desk.get("offer", 0),
                      "under_contract": desk.get("under_contract", 0),
                      "sold": desk.get("sold", 0), "fund": deals["fund"]["line"]},
        "wholesale_stages": wholesaler.stages({**n, **c["extra"]}, desk),  # ADR-211
        "outcomes": sorted(outcomes(db, tenant_id), key=lambda e: e["logged"],
                           reverse=True)[:20],
        "outcome_kinds": [{"key": k, "label": v} for k, v in OUTCOMES.items()],
        "channels": list(CHANNELS),
        "leads": [{"id": ld["id"], "address": ld["address"]}
                  for ld in re_hub.hub(db, tenant_id, today)["leads"][:200]],
        "runs": runs[:7], "ran_today": any(r["date"] == today.isoformat() for r in runs),
        "rules": [
            "Every count is a real row: a lead, a traced contact, a draft or an outcome "
            "someone logged. Nothing is estimated. Empty stages stay at 0.",
            "Costs are only money actually spent at that stage. $0 until a paid step "
            "runs, and paid steps need your cap first (ADR-198).",
            "The daily run does the free steps only. Nothing is bought, sent, called or "
            "mailed by it; every outbound waits for your yes in Approvals.",
        ],
    }


# --- the daily run ---

class Stopped(Exception):
    pass


def run(db, tenant_id, user_id, today: date | None = None, client=None,
        trigger: str = "button", finder_client=None) -> dict:
    """One pass of the free steps, recorded with what each step did."""
    today = today or _now().date()
    t = db.get(Tenant, tenant_id)
    if t is not None and t.stopped_at:
        raise Stopped("Global Stop is on: the pipeline doesn't run until you turn it off")
    steps = []
    # ADR-221: with "find automatically" on, read the sheriff sale lists first, once a day
    if re_finder.settings(db, tenant_id)["auto"] and not re_finder.ran_today(db, tenant_id,
                                                                             today):
        try:
            did = re_finder.run(db, tenant_id, user_id, today, finder_client,
                                trigger="daily")["line"]
        except Exception as e:  # noqa: BLE001 - a county site being down mustn't stop the run
            did = f"the sheriff sale lists didn't answer ({type(e).__name__})"
        steps.append({"key": "found", "did": did, "note": re_finder.RULE})
    h = re_hub.hub(db, tenant_id, today)
    mk = h["market"]
    inside = sum(mk["by_county"].values())
    steps.append({"key": "ingested", "did": f"{h['new_today']} lead(s) added today; "
                  f"{inside} of {h['total']} in your target counties "
                  f"({', '.join(mk['counties'])})",
                  "note": "Lists come in by paste or CSV in the Lead Hub, and from the Deal "
                          "Finder, which reads the sheriff's public sale list for Dauphin, "
                          "Cumberland, Franklin, York, Lancaster and Perry (ADR-221, "
                          "ADR-234). Other counties stay paste-only."})
    stacked = sum(1 for ld in h["leads"] if len(set(ld.get("sources") or [])) > 1)
    steps.append({"key": "unique", "did": f"{h['total']} unique address(es), {stacked} "
                  "on more than one list", "note": "Duplicates merge by address on import."})
    try:
        r = re_hub.research(db, tenant_id, user_id, limit=60, client=client)
        did = (f"{r['looked_up']} lead(s) checked for comps, {r['arv_found']} got an ARV "
               "range" + (f". Stopped: {r['stopped']}" if r.get("stopped") else ""))
    except Exception as e:  # noqa: BLE001 - a public site being down mustn't stop the run
        did = f"comps lookup didn't answer ({type(e).__name__}); try again later"
    steps.append({"key": "analyzed", "did": did,
                  "note": "Free county sale records in Philadelphia, York and Adams; "
                          "RentCast everywhere else when connected, inside its monthly "
                          "limit (ADR-226/227)."})
    h = re_hub.hub(db, tenant_id, today)
    hot = sorted((ld for ld in h["leads"] if ld["score"] >= HOT),
                 key=re_market.sort_key("distance"))  # ADR-214: target counties, nearest first
    steps.append({"key": "hot", "did": f"{len(hot)} lead(s) scored {HOT} or more, "
                  f"{sum(1 for ld in hot if ld['market']['in_target'])} in your target "
                  "counties",
                  "note": re_hub.SCORE_RULE + " Trace order: target counties first, then "
                          "closest to Harrisburg."})
    queued = 0
    for ld in hot:
        if queued >= TRACE_PER_DAY:
            break
        if re_skip.queue(db, tenant_id, user_id, ld["id"])["queued"]:
            queued += 1
    steps.append({"key": "traced", "did": f"{queued} new owner(s) put on the manual trace "
                  "queue", "note": "Free public-record checklist. Paid skip trace never runs "
                  "from here (ADR-198 needs your cap)."})
    sk = re_skip.board(db, tenant_id, today)
    drafted = 0
    cleared = blocked = 0
    leads = {ld["id"]: ld for ld in h["leads"]}
    for tr in sk["queue"]:
        for c in tr["contacts"]:
            lead = leads.get(tr["lead_id"], tr)
            if re_gate.cleared(db, tenant_id, lead, c):
                cleared += 1
            else:
                blocked += 1
            mail_ok = re_gate.evaluate(db, tenant_id, lead, c, "mail")["ok"]
            if mail_ok and drafted < DRAFTS_PER_DAY:
                try:
                    if re_outreach.draft(db, tenant_id, tr["lead_id"], "letter",
                                         c["id"])["added"]:
                        drafted += 1
                except (KeyError, flip.Refused):
                    pass
    steps.append({"key": "cleared", "did": f"{cleared} contact(s) may be contacted on at "
                  f"least one channel, {blocked} blocked",
                  "note": "Checked by the compliance gate (ADR-199): opt-outs, Do-Not-Call "
                          "in 31 days, consent, A2P, CAN-SPAM. Blocked ones say why there."})
    steps.append({"key": "queued", "did": f"{drafted} letter draft(s) added to Preview",
                  "note": "Letters only: a cold channel that needs no consent. Texts and "
                          "call scripts are drafted by hand per contact."})
    c = counts(db, tenant_id, today)
    steps.append({"key": "approved", "did": f"{c['n']['queued']} draft(s) waiting for your "
                  "yes", "note": "Nothing goes out without it."})
    rec = {"date": today.isoformat(), "at": _now().isoformat(timespec="seconds"),
           "trigger": trigger, "steps": steps, "counts": c["n"], "cost_cents": 0}
    # ADR-234: the BUYs that are new since the last run, best first (shown, never sent)
    try:
        from . import re_deal

        rec["alerts"] = re_deal.alerts(db, tenant_id, user_id, today)
    except Exception as e:  # noqa: BLE001 - a ranking problem mustn't lose the run record
        rec["alerts"] = {"line": f"new-deal check didn't finish ({type(e).__name__})",
                         "new": []}
    # ADR-235: drafts only: follow-up touches that are due, and buyer emails for new BUYs
    try:
        from . import re_dispo

        rec["followups"] = re_dispo.draft_due(db, tenant_id, today)
        rec["blasts"] = re_dispo.blast_new(db, tenant_id, rec.get("alerts"), today)
    except Exception as e:  # noqa: BLE001 - a draft problem mustn't lose the run record
        rec["followups"] = {"drafted": [], "skipped": [], "due": 0, "warm": 0,
                            "error": type(e).__name__}
        rec["blasts"] = {"drafted": 0, "lines": []}
    old = next((r for r in _records(db, tenant_id, RUN_KEY)
                if r.key == f"{RUN_KEY}{today.isoformat()}"), None)
    _put(db, tenant_id, user_id, f"{RUN_KEY}{today.isoformat()}", rec, old)
    db.flush()
    return rec

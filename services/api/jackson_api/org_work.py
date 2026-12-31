"""ADR-259: an org-chart worker does its one job for one offer, as a draft.

`run_worker` makes the worker's piece (with Claude when the thinking model is connected and
under today's and this month's caps, otherwise from a template that says so). An approver
worker runs fixed checks (house rules, the risk line, a link) on what the workers before it
in its department made. `run_dept` runs a department in hand-off order.

Nothing here posts, sends, publishes, books, charges or spends. A worker whose job is a live
action (post, send, spend, publish) only gets it ready and marks it "waits for Steady's
first yes". Every piece is a memory row `org:work:<offer>:<worker>`, kept until replaced.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import UTC, datetime

from sqlalchemy import func, select

from . import org_chart as oc
from .house_rules import DISCLAIMER, hype
from .models import AuditEvent, MemoryRecord

log = logging.getLogger(__name__)

KEY = "org:work:"
TAG = "ADR-259"
# Marketing-only (ADR-258): the agency runs Offer, Research, Marketing and Budget. Sales,
# Delivery, Data and Retention are built and shown, but parked until JACKSON_MODE=full.
PARKED_IN_MARKETING_MODE = ("sales", "delivery", "data", "retention")

SYSTEM = """You are one worker on Jackson's marketing agency team for Steady (Steady \
Ventures). You have ONE job, given below. Do only that job, for the offer given, as a draft \
Steady will read. Plain words, short. Use only facts in the offer and the earlier work; \
never invent prices, results, income, numbers, testimonials or reviews. No hype words \
(guaranteed, get rich, passive income, risk-free). If the job is a live action (posting, \
sending, spending, publishing), write exactly what would go out and stop: you never do it."""


class Refused(ValueError):
    pass


def parked(leg_key: str) -> bool:
    from .mode import marketing_only

    return marketing_only() and leg_key in PARKED_IN_MARKETING_MODE


def _daily_cap() -> int:
    try:
        return max(0, int(os.environ.get("ORG_DAILY_RUNS", "300")))
    except ValueError:
        return 300


def _offer(db, tenant_id, offer_id: str) -> dict:
    from . import offer_pipeline as op

    try:
        return op.get(db, tenant_id, offer_id)
    except LookupError:
        raise Refused("no such offer: add it on the Marketing screen first") from None


def _row(db, tenant_id, offer_id: str, key: str) -> MemoryRecord | None:
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id,
        MemoryRecord.key == f"{KEY}{offer_id}:{key}", MemoryRecord.status == "active"))


def work(db, tenant_id, offer_id: str, key: str) -> dict | None:
    r = _row(db, tenant_id, offer_id, key)
    if r is None:
        return None
    try:
        return json.loads(r.content)
    except ValueError:
        return None


def _earlier(db, tenant_id, offer_id: str, d: dict, key: str) -> list[dict]:
    out = []
    for x in d["workers"]:
        if x["key"] == key:
            break
        got = work(db, tenant_id, offer_id, x["key"])
        if got:
            out.append(got)
    return out


def _offer_lines(o: dict) -> str:
    return "\n".join(f"{k}: {o.get(k) or '(not given)'}" for k in (
        "name", "price", "link", "audience", "what")) + (
        "\ntrading education: yes (the risk line is required)" if o.get("trading") else "")


# ADR-261: what every other department should know about the offer and its buyer (the
# "product marketing context" of Marketing Skills), once these workers have run.
CONTEXT = ("offer_writer", "buyer_profile_writer", "desire_miner", "objection_builder",
           "voice_collector")


def _context(db, tenant_id, offer_id: str, d: dict) -> str:
    mine = {x["key"] for x in d["workers"]}
    out = []
    for k in CONTEXT:
        got = None if k in mine else work(db, tenant_id, offer_id, k)
        if got and got.get("source") == "model":  # a template says nothing about the buyer
            out.append(f"[{got['agent_name']}]\n{got['text'][:900]}")
    return "\n\n".join(out)


def _template(o: dict, lg: dict, d: dict, x: dict, earlier: list[dict]) -> str:
    prev = earlier[-1]["text"][:600] if earlier else "(nothing yet)"
    lines = [f"{x['name'].upper()} for {o['name']}",
             f"Job: {x['job']}",
             f"Makes: {x['makes']}",
             f"Where: {', '.join(d['where'])}",
             f"How: {', '.join(d['how'])}",
             f"For: {o.get('audience') or 'the buyers of this offer'}",
             f"Offer link: {o.get('link') or '(none yet)'}",
             f"Starting from the step before: {prev}"]
    if x["live"]:
        lines.append(f"Ready to {x['live']}. It waits for Steady's first yes; nothing went "
                     "out.")
    lines.append("This is a template draft: the thinking model (ANTHROPIC_API_KEY) wasn't "
                 "used, so it lays out the job rather than doing it in full.")
    text = "\n".join(lines)
    return f"{text}\n\n{DISCLAIMER}" if o.get("trading") else text


def _model(db, tenant_id, user_id, o, lg, d, x, earlier) -> tuple[str | None, str]:
    """Claude does the job, or (None, why not)."""
    from .governance import audit
    from .models import ModelUsage
    from .models_ai.base import ModelRequest
    from .routes_jarvis import make_router
    from .safeguards import ai_cap_micros

    month = int(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
        ModelUsage.tenant_id == tenant_id,
        ModelUsage.created_at >= func.date_trunc("month", func.now()))) or 0)
    env_cap = int(float(os.environ.get("MODEL_MONTHLY_BUDGET_USD", "20")) * 1_000_000)
    if month >= ai_cap_micros(db, tenant_id, env_cap):
        return None, "this month's AI budget is used up"
    route = make_router().select("fast")
    if route.provider.name == "mock":
        return None, "the thinking model isn't connected (ANTHROPIC_API_KEY)"
    from .playbooks import for_worker

    context = _context(db, tenant_id, o["id"], d)
    playbook = for_worker(x["key"], f"{lg['key']}.{d['key']}")
    system = f"{SYSTEM}\n\n{playbook}" if playbook else SYSTEM
    before = "\n\n".join(f"[{e['agent_name']}]\n{e['text'][:1500]}" for e in earlier[-4:])
    user = (f"YOUR JOB: {x['name']} ({lg['name']} > {d['name']}). {x['job']}\n"
            f"YOU MAKE: {x['makes']}\n"
            f"WHERE: {', '.join(d['where'])}\nHOW: {', '.join(d['how'])}\n"
            f"WHAT: {', '.join(d['what'])}\n\nTHE OFFER:\n{_offer_lines(o)}\n\n"
            + (f"WHAT WE KNOW ABOUT THE OFFER AND ITS BUYER (drafts, not proof):\n{context}"
               "\n\n" if context else "")
            + (f"EARLIER WORK IN THIS DEPARTMENT:\n{before}\n\n" if before else "")
            + ("THIS IS A LIVE ACTION (" + x["live"] + "): write exactly what would go out, "
               "ready for Steady's yes. Do not claim it went out.\n" if x["live"] else "")
            + "Write your piece now.")
    try:
        resp = route.provider.complete(ModelRequest(system=system, user=user,
                                                    max_tokens=3000, effort=route.effort),
                                       route.model)
    except Exception as e:  # noqa: BLE001 - fall back to the template, say why
        log.warning("org_work: model call failed: %s", type(e).__name__)
        return None, f"the model didn't answer ({type(e).__name__})"
    audit(db, tenant_id, user_id, "org.model", "org", None, agent=x["key"],
          model=resp.model, input_tokens=resp.input_tokens,
          output_tokens=resp.output_tokens, usd=round(resp.cost_usd_micros / 1e6, 6))
    text = (resp.text or "").strip()
    if not text:
        return None, "the model came back empty"
    if o.get("trading") and DISCLAIMER.lower() not in text.lower():
        text = f"{text}\n\n{DISCLAIMER}"
    return text[:6000], resp.model


def _check(o: dict, earlier: list[dict]) -> tuple[bool, list[str]]:
    """An approver's fixed checks on the work before it (it can't be talked round)."""
    fixes = []
    if not earlier:
        return False, ["nothing to check yet: run the workers before this one"]
    for e in earlier:
        if e.get("approver"):
            continue
        for h in hype(e["text"]):
            fixes.append(f"{e['agent_name']}: {h}")
        if o.get("trading") and DISCLAIMER.lower() not in e["text"].lower():
            fixes.append(f"{e['agent_name']}: the risk line is missing")
    if o.get("link") and not any(o["link"] in e["text"] for e in earlier) and any(
            e.get("live") for e in earlier):
        fixes.append("the offer's link isn't in anything that would go out")
    return not fixes, fixes


def gate(o: dict, live: str, text: str) -> list[str]:
    """The Compliance gate (the last check before anything goes out): fixes, or [] to
    pass. Fixed rules, so nothing in the text can talk its way past them."""
    fixes = [f"claims: {h}" for h in hype(text)]
    low = (text or "").lower()
    if o.get("trading") and DISCLAIMER.lower() not in low:
        fixes.append("claims: the risk line is missing")
    if "base44" in low:
        fixes.append("brand: no Base44 branding")
    if "email" in live and "unsubscribe" not in low:
        fixes.append("email law: no unsubscribe line")
    if re.search(r"\b(ai|virtual|generated)\b.{0,20}\b(customer|student|member|client)s?\b"
                 r".{0,40}\b(said|says|review|testimonial)", low):
        fixes.append("FTC: an AI person shown as a real customer")
    return fixes


def _save(db, tenant_id, user_id, offer_id, key, data: dict) -> None:
    old = _row(db, tenant_id, offer_id, key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="tool_result", epistemic="inference",
                        key=f"{KEY}{offer_id}:{key}", impact="low", source_type="run",
                        created_by_user=user_id, content=json.dumps(data),
                        supersedes_id=old.id if old is not None else None))
    db.flush()


def runs_today(db, tenant_id) -> int:
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.action == "org.worker_ran",
        AuditEvent.created_at >= today)) or 0)


def run_worker(db, tenant_id, user_id, key: str, offer_id: str,
               use_model: bool = True) -> dict:
    from .governance import audit

    found = oc.find(key)
    if found is None:
        raise LookupError(key)
    lg, d, _x = found
    if parked(lg["key"]):
        raise Refused(f"the {lg['name']} leg is parked (Jackson is marketing-only); "
                      "it's built and shows here, and JACKSON_MODE=full switches it on")
    if runs_today(db, tenant_id) >= _daily_cap():
        raise Refused("today's org runs are used up (ORG_DAILY_RUNS)")
    x = next(c for c in oc.chain(d) if c["key"] == key)
    o = _offer(db, tenant_id, offer_id)
    earlier = _earlier(db, tenant_id, offer_id, d, key)
    if x["approver"]:
        ok, fixes = _check(o, earlier)
        text = ("Passed: " + ", ".join(e["agent_name"] for e in earlier
                                         if not e.get("approver")) if ok
                else "Needs fixes:\n- " + "\n- ".join(fixes))
        source, model = "checks", None
    else:
        text, why = (None, "skipped")
        if use_model:
            text, why = _model(db, tenant_id, user_id, o, lg, d, x, earlier)
        if text:
            source, model = "model", why
        else:
            text, source, model = _template(o, lg, d, x, earlier), "template", None
        ok, fixes = None, []
    gate_fixes = gate(o, x["live"], text) if x["live"] else []
    data = {"agent": key, "agent_name": x["name"], "leg": lg["key"], "dept": d["key"],
            "offer": offer_id, "stage": x["stage"], "text": text, "source": source,
            "model": model, "approver": x["approver"], "passed": ok, "fixes": fixes,
            "approved_by": x["approved_by"], "hands_to": x["hands_to"],
            "live": x["live"], "waits_for_yes": bool(x["live"]),
            "gate": ({"passed": not gate_fixes, "fixes": gate_fixes} if x["live"] else None),
            "at": datetime.now(UTC).isoformat(), "tag": TAG}
    _save(db, tenant_id, user_id, offer_id, key, data)
    audit(db, tenant_id, user_id, "org.worker_ran", "org", None, agent=key,
          offer=offer_id, source=source)
    return data


def run_dept(db, tenant_id, user_id, dept_key: str, offer_id: str,
             use_model: bool = True) -> dict:
    """Every worker of the department, in hand-off order. Stops at the first refusal."""
    found = oc.find_dept(dept_key)
    if found is None:
        raise LookupError(dept_key)
    lg, d = found
    done, stopped = [], None
    for x in d["workers"]:
        try:
            done.append(run_worker(db, tenant_id, user_id, x["key"], offer_id, use_model))
        except Refused as e:
            stopped = str(e)
            break
    return {"leg": lg["key"], "dept": d["key"], "ran": [r["agent"] for r in done],
            "stopped": stopped, "work": done,
            "needs_fixes": [r["agent"] for r in done if r["passed"] is False],
            "waits_for_yes": [r["agent"] for r in done if r["waits_for_yes"]]}


def view(db, tenant_id, offer_id: str | None = None) -> dict:
    """The whole chart for the screen, with each worker's keys and (for an offer) its
    latest piece."""
    from .playbooks import name_for

    legs = []
    for lg in oc.LEGS:
        depts = []
        for d in lg["depts"]:
            rows = []
            for x in oc.chain(d):
                miss = [k for k in x["keys"] if not os.environ.get(k, "").strip()]
                r = {k: x[k] for k in ("key", "name", "stage", "job", "makes", "live",
                                       "uses", "approved_by", "approved_by_name",
                                       "hands_to", "approver", "gate")}
                r.update(keys=x["keys"], keys_missing=miss,
                         built="existing agent" if x["uses"] else "drafts agent",
                         playbook=None if x["approver"] else name_for(
                             x["key"], f"{lg['key']}.{d['key']}"))
                if offer_id:
                    got = work(db, tenant_id, offer_id, x["key"])
                    r["work"] = ({k: got.get(k) for k in (
                        "text", "source", "passed", "fixes", "at", "waits_for_yes",
                        "gate")}
                        if got else None)
                rows.append(r)
            depts.append({k: d[k] for k in ("key", "name", "manager", "where", "how",
                                            "what", "flow", "then", "mission", "teams")}
                         | {"workers": rows})
        legs.append({"key": lg["key"], "name": lg["name"], "manager": lg["manager"],
                     "color": lg["color"], "mission": lg["mission"],
                     "parked": parked(lg["key"]), "depts": depts})
    return {"tag": TAG, "ceo": {"name": "Jackson", "role": "CEO"}, "loop": oc.LOOP,
            "counts": oc.counts(), "legs": legs, "offer": offer_id,
            "note": "Every worker makes drafts. Approvers are AI checks. Nothing posts, "
                    "sends, spends or publishes until Steady says yes to the first of "
                    "each kind."}


_SAFE = re.compile(r"^[a-z0-9_.]{1,60}$")


def safe_key(k: str) -> str:
    if not _SAFE.match(k or ""):
        raise LookupError(k)
    return k

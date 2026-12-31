"""Jarvis in the City (ADR-073, ADR-256): Steady types or speaks to Jackson from the City.

Jarvis only READS and PROPOSES. It answers from real rows (Rule Zero), tells the City where
to fly the camera, and offers next steps. It never spends, sends, publishes or launches:
- "run an opportunity scan" starts the same scan as the console button; any paid search in
  it waits in Approvals as always;
- anything it can't answer is offered as a normal command, which Steady sends himself and
  which goes through planning, policy and approvals like every command.
Spoken replies use ElevenLabs only when Steady switches voice on (JARVIS_VOICE_ID); each one
is short and audited with its character count and estimated cost.
"""

import logging
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .deps import DB, TenantMember

router = APIRouter(tags=["jarvis"])
log = logging.getLogger(__name__)
MAX_SPOKEN = 320


class Turn(BaseModel):
    who: Literal["me", "jackson"]
    text: str = Field(min_length=1, max_length=1000)


class AskIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    # ADR-256: the last few turns of this conversation, so Jackson can follow along.
    history: list[Turn] = Field(default_factory=list, max_length=12)


def _money(c) -> str:
    return f"${c / 100:,.2f}"


def _waiting(db, tenant_id) -> dict:
    from .company import waiting_on_yes
    from .governance import headline
    from .models import Approval, Launch, LaunchStep

    items = []
    for a in db.scalars(select(Approval).where(Approval.tenant_id == tenant_id,
                                               Approval.status == "pending")
                        .order_by(Approval.created_at).limit(5)):
        items.append(f"approve: {headline(a.description, 90)}")  # ADR-174
    for s in db.scalars(select(LaunchStep).join(Launch, Launch.id == LaunchStep.launch_id)
                        .where(LaunchStep.tenant_id == tenant_id,
                               LaunchStep.status == "waiting_human", Launch.status == "active")
                        .limit(5)):
        items.append(f"do: {(s.ask or s.title)[:90]}")
    for la in db.scalars(select(Launch).where(Launch.tenant_id == tenant_id,
                                              Launch.status == "proposed").limit(5)):
        items.append(f"decide: {la.title[:90]}")
    try:
        from .models import Interrupt

        for i in db.scalars(select(Interrupt).where(Interrupt.tenant_id == tenant_id,
                                                    Interrupt.status == "open").limit(5)):
            items.append(f"interrupt: {i.summary[:90]}")
    except ImportError:  # pragma: no cover - before the Signal server
        pass
    n = waiting_on_yes(db, tenant_id)
    if not n:
        return {"answer": "Nothing is waiting on you. Everything else is running.",
                "focus": {"kind": "ceo"}, "items": []}
    return {"answer": f"{n} thing{'s' if n != 1 else ''} waiting on your yes.",
            "focus": {"kind": "ceo"}, "items": items}


def _revenue(db, tenant_id) -> dict:
    from .models import Business, RevenueEntry

    since = datetime.now(UTC) - timedelta(days=30)
    rows = db.execute(select(Business.name, func.sum(RevenueEntry.amount_cents)).join(
        Business, Business.id == RevenueEntry.business_id).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.kind == "actual",
        RevenueEntry.currency == "USD", RevenueEntry.created_at >= since)
        .group_by(Business.name).order_by(func.sum(RevenueEntry.amount_cents).desc())).all()
    if not rows:
        return {"answer": "No sales recorded in the last 30 days. Revenue shows here once "
                          "Whop or Shopify report sales (or you mark an invoice paid).",
                "focus": {"kind": "department", "key": "finance"}, "items": [],
                "mock": False}
    total = sum(int(v) for _, v in rows)
    return {"answer": f"Revenue, last 30 days: {_money(total)} (real sales only).",
            "focus": {"kind": "department", "key": "finance"},
            "items": [f"{n}: {_money(int(v))}" for n, v in rows[:6]]}


def _company(db, tenant_id, text: str) -> dict | None:
    from .company import kpis, waiting_on_yes
    from .lines import LINES
    from .models import Business

    low = text.lower()
    for b in db.scalars(select(Business).where(Business.tenant_id == tenant_id,
                                               Business.status == "active")):
        if b.name.lower() in low:
            k = kpis(db, tenant_id, b.id, ("revenue_30d",))["revenue_30d"]
            rev = _money(int(k["value"] * 100)) if k["value"] is not None else \
                f"no sales yet ({k['note']})"
            return {"answer": f"{b.name}: revenue 30d {rev}; "
                              f"{waiting_on_yes(db, tenant_id, b.id)} waiting on your yes.",
                    "focus": {"kind": "company", "id": str(b.id),
                              "line": b.line}, "items": []}
    for ln in LINES:
        if ln.name.lower().split(" (")[0] in low or f" {ln.key}" in f" {low}":
            first = ln.summary.split(". ")[0][:140]
            return {"answer": f"{ln.name}: {first}.", "items": [],
                    "focus": {"kind": "department", "key": ln.key}}
    return None


_AGENTISH = re.compile(r"\b(legs?|sub-?legs?|agents?|team|keys?|missing|switched|"
                       r"who'?s on|running|doing|working)\b")


def _legs(db, tenant_id, text: str, owner: bool) -> dict | None:
    """ADR-254: answers about Jackson's legs and agents, from the same rows the Command
    board draws (galaxy.py). Names of Railway keys only, never their values."""
    low = text.lower()
    if not _AGENTISH.search(low):
        return None
    from .galaxy import galaxy

    g = galaxy(db, tenant_id, owner=owner)
    names = {leg["key"]: leg for leg in g["legs"]}
    leg = None
    for lg in g["legs"]:
        words = {lg["key"], lg["name"].lower(), lg["key"].rstrip("s")}
        if any(re.search(rf"\b{re.escape(w)}\b", low) for w in words):
            leg = lg
            break

    def agents_of(lg):
        return ([lg["lead"]] if lg.get("lead") else []) + [
            a for s in lg["subs"] for a in s["agents"]]

    if re.search(r"\b(keys?|missing)\b", low):
        pool = agents_of(leg) if leg else [a for lg in g["legs"] for a in agents_of(lg)]
        miss = sorted({k for a in pool for k in a["keys_missing"]})
        where = f"{leg['name']} is" if leg else "Your agents are"
        if not miss:
            return {"answer": f"{where} not missing any keys in Railway.",
                    "focus": {"kind": "leg", "key": leg["key"]} if leg else {"kind": "web"},
                    "items": []}
        return {"answer": f"{where} missing {len(miss)} key{'s' if len(miss) != 1 else ''} "
                          "in Railway.",
                "focus": {"kind": "leg", "key": leg["key"]} if leg else {"kind": "web"},
                "items": miss[:12]}
    if leg:
        t = leg["totals"]
        subs = ", ".join(f"{s['name']} ({len(s['agents'])})" for s in leg["subs"])
        items = [f"{a['name']}: {a['state'].upper()}"
                 + (f", {a['waiting']} waiting" if a["waiting"] else "")
                 for a in agents_of(leg)]
        return {"answer": f"{leg['name']}: {t['on']} of {t['agents']} agents on, "
                          f"{t['waiting']} draft{'s' if t['waiting'] != 1 else ''} waiting. "
                          f"Sub-legs: {subs}.",
                "focus": {"kind": "leg", "key": leg["key"]}, "items": items[:12]}
    t = g["totals"]
    return {"answer": f"{t['legs']} legs, {t['agents']} agents, {t['on']} switched on, "
                      f"{t['waiting']} draft{'s' if t['waiting'] != 1 else ''} waiting on you.",
            "focus": {"kind": "web"},
            "items": [f"{lg['name']}: {lg['totals']['on']}/{lg['totals']['agents']} on"
                      for lg in names.values()]}


def _lookup(db, tenant_id, text: str, owner: bool) -> dict | None:
    """The fixed answers (ADR-073/254): one real-data lookup picked by keywords, or None."""
    low = text.lower()
    out: dict | None = _legs(db, tenant_id, text, owner)  # ADR-254
    if out is not None:
        return out
    if re.search(r"\b(waiting|need(s)? me|my (yes|approval)|inbox|approve)\b", low):
        return _waiting(db, tenant_id)
    if re.search(r"\b(revenue|sales|money|earn|income|profit)\b", low):
        return _revenue(db, tenant_id)
    if re.search(r"\b(scan|opportunit|ideas?)\b", low):
        return {"answer": "I can run an opportunity scan now. Paid searches inside it still "
                          "wait for your approval.",
                "focus": {"kind": "board"}, "items": [],
                "propose": {"action": "scan", "label": "Run the scan"}}
    return _company(db, tenant_id, text)


# ---- ADR-256: Jackson thinks ---------------------------------------------------------------
# Before this, /jarvis/ask was keyword matching only. Anything that didn't hit a keyword got
# the same fixed sentence, and anything with "doing", "working", "team" or "running" in it got
# the same agent count, so talking to him returned the same line again and again. Now every
# question goes to Claude with the real numbers below and the last few turns, and Jackson
# answers that question. He still only reads and suggests: no tools, nothing sent or started.

def make_router():
    from .models_ai.router import ModelRouter

    return ModelRouter()


THINK_SYSTEM = """You are Jackson, Steady's AI CEO. Steady runs Steady Ventures (Make It \
Command websites and apps, Steady University trading courses, and more). You run his business \
system: seven legs (Research, Offers, Marketing, Sales, Delivery, Retention, Data), each a \
lead agent with three sub-legs of agents.

You are talking out loud with Steady. Answer the exact thing he just said, like a sharp \
chief of staff: 1 to 3 short spoken sentences, plain words, no lists, no markdown, no emoji. \
Use only the numbers and names in FACTS; if FACTS doesn't have it, say you don't know yet \
rather than guess. Never invent revenue, leads, prices or dates.

You can only read and suggest here. You cannot send, post, spend, switch agents on or start \
anything from this chat. If he asks you to do something, say what you'd do and that he can \
tap GO on its card or send it as a command, which goes through his approvals."""


def _facts(db, tenant_id, owner: bool, direct: dict | None) -> str:
    """The real numbers Jackson may use, as short lines. Each part fails on its own."""
    lines: list[str] = []
    try:
        from .galaxy import galaxy

        g = galaxy(db, tenant_id, owner=owner)
        t = g["totals"]
        lines.append(f"Agents: {t['agents']} across {t['legs']} legs, {t['on']} switched on, "
                     f"{t['waiting']} drafts waiting for Steady.")
        for lg in g["legs"]:
            every = ([lg["lead"]] if lg.get("lead") else []) + [
                a for s in lg["subs"] for a in s["agents"]]
            miss = sorted({k for a in every for k in a["keys_missing"]})
            subs = ", ".join(s["name"] for s in lg["subs"])
            lines.append(f"- {lg['name']} leg ({subs}): {lg['totals']['on']} of "
                         f"{lg['totals']['agents']} agents on, {lg['totals']['waiting']} drafts "
                         f"waiting" + (f"; missing Railway keys: {', '.join(miss[:6])}"
                                       if miss else ""))
    except Exception:  # noqa: BLE001 - a broken board never stops him talking
        log.exception("jarvis: couldn't read the legs")
        db.rollback()
    try:  # ADR-259: the org chart, so Jackson can say who does what
        from .org_chart import LEGS, counts

        c = counts()
        lines.append(f"Org chart: Jackson (CEO), {c['leg_managers']} leg heads, "
                     f"{c['dept_managers']} department managers, {c['team_leads']} team leads, "
                     f"{c['workers']} one-job workers ({c['total']} agents). Drafts only; live "
                     "actions pass the Compliance gate and wait for Steady's first yes.")
        for lg in LEGS:
            lines.append(f"- {lg['manager']}: " + ", ".join(
                f"{d['manager']} ({len(d['workers'])})" for d in lg["depts"]))
    except Exception:  # noqa: BLE001
        log.exception("jarvis: couldn't read the org chart")
    for name, fn in (("Waiting on Steady", _waiting), ("Revenue", _revenue)):
        try:
            r = fn(db, tenant_id)
            lines.append(f"{name}: {r['answer']}"
                         + (" " + "; ".join(r["items"][:6]) if r.get("items") else ""))
        except Exception:  # noqa: BLE001
            log.exception("jarvis: couldn't read %s", name)
            db.rollback()
    try:
        from .models import Business

        names = [b.name for b in db.scalars(select(Business).where(
            Business.tenant_id == tenant_id, Business.status == "active").limit(12))]
        if names:
            lines.append("Companies: " + ", ".join(names))
    except Exception:  # noqa: BLE001
        db.rollback()
    if direct:
        lines.append("Looked up for this question: " + direct["answer"]
                     + (" " + "; ".join(str(x) for x in direct.get("items") or [])[:600]
                        if direct.get("items") else ""))
    return "\n".join(lines)


def _daily_limit() -> int:
    try:
        return max(0, int(os.environ.get("JARVIS_DAILY_ASKS", "200")))
    except ValueError:
        return 200


def budget_used(db, tenant_id) -> bool:
    """Has this month's AI budget gone? Jarvis's own answers and browser steps have no run, so
    they're in the audit log, not model_usage; ADR-265 counts both against the one limit."""
    from .models import AuditEvent, ModelUsage
    from .safeguards import ai_cap_micros

    month = func.date_trunc("month", func.now())
    runs = int(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
        ModelUsage.tenant_id == tenant_id, ModelUsage.created_at >= month)) or 0)
    mine = float(db.scalar(select(func.sum(AuditEvent.data["usd"].as_float())).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.created_at >= month,
        AuditEvent.action.in_(("jarvis.thought", "jarvis.browsed")))) or 0)
    env_cap = int(float(os.environ.get("MODEL_MONTHLY_BUDGET_USD", "20")) * 1_000_000)
    return runs + int(mine * 1_000_000) >= ai_cap_micros(db, tenant_id, env_cap)


def _think(db, tenant_id, user_id, text: str, history: list[Turn], facts: str,
           system: str = THINK_SYSTEM) -> dict:
    """One short spoken answer from Claude. Returns {"answer"} or {"why_not"}."""
    from .governance import audit
    from .models import AuditEvent
    from .models_ai.base import ModelRequest

    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    asked = int(db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.tenant_id == tenant_id, AuditEvent.action == "jarvis.thought",
        AuditEvent.created_at >= today)) or 0)
    if asked >= _daily_limit():
        return {"why_not": "I've hit today's limit for thinking answers (JARVIS_DAILY_ASKS)."}
    if budget_used(db, tenant_id):
        return {"why_not": "This month's AI budget is used up, so I can only give set answers."}
    route = make_router().select("fast")
    if route.provider.name == "mock":
        return {"why_not": "My thinking model isn't connected (ANTHROPIC_API_KEY in Railway), "
                           "so I can only give set answers."}
    convo = "\n".join(f"{'Steady' if t.who == 'me' else 'Jackson'}: {t.text[:400]}"
                      for t in history[-6:])
    user = (f"FACTS (real, read just now):\n{facts}\n\n"
            + (f"CONVERSATION SO FAR:\n{convo}\n\n" if convo else "")
            + f"Steady just said: {text}")
    try:
        resp = route.provider.complete(
            ModelRequest(system=system, user=user, max_tokens=4000, effort=route.effort),
            route.model)
    except Exception as e:  # noqa: BLE001 - say it plainly, keep the set answer
        log.warning("jarvis: model call failed: %s", type(e).__name__)
        return {"why_not": f"My thinking model didn't answer just now ({type(e).__name__})."}
    answer = re.sub(r"\s+", " ", (resp.text or "")).strip()
    audit(db, tenant_id, user_id, "jarvis.thought", "jarvis", None, provider=resp.provider,
          model=resp.model, mode=resp.mode, input_tokens=resp.input_tokens,
          output_tokens=resp.output_tokens, usd=round(resp.cost_usd_micros / 1e6, 6))
    db.commit()
    if not answer:
        return {"why_not": "My thinking model came back empty."}
    return {"answer": answer[:900], "model": resp.model}


@router.post("/tenants/{tenant_id}/jarvis/ask")
def ask(tenant_id: uuid.UUID, body: AskIn, m: TenantMember, db: DB) -> dict:
    text = body.text.strip()
    owner = m.role == "owner"
    direct = _lookup(db, tenant_id, text, owner)
    thought = _think(db, tenant_id, m.user_id, text, body.history,
                     _facts(db, tenant_id, owner, direct))
    if "answer" in thought:
        out = dict(direct or {"focus": None, "items": []})
        out["answer"] = thought["answer"]
        out["thinking"] = {"live": True, "model": thought["model"]}
        if direct is None:
            out["propose"] = {"action": "command", "label": "Send as a command", "text": text}
    elif direct is not None:
        out = dict(direct)
        out["thinking"] = {"live": False, "why": thought["why_not"]}
    else:
        out = {"answer": f"{thought['why_not']} Ask me what's waiting on you, revenue, a leg "
                         "or company, or an opportunity scan. I can also send this to my "
                         "planners as a command; it goes through approvals.",
               "focus": None, "items": [],
               "thinking": {"live": False, "why": thought["why_not"]},
               "propose": {"action": "command", "label": "Send as a command",
                           "text": text}}
    out["read_only"] = True
    db.rollback()
    return out


@router.get("/tenants/{tenant_id}/jarvis/voice")
def voice_status(tenant_id: uuid.UUID, m: TenantMember) -> dict:
    """ADR-135: is Jarvis's voice LIVE, and if not, exactly which Railway variable is
    missing. Names only, never a value."""
    import os

    miss = [v for v in ("ELEVENLABS_API_KEY", "JARVIS_VOICE_ID") if not os.environ.get(v)]
    return {"mode": "MOCK" if miss else "LIVE", "missing": miss,
            "line": (f"Voice: MOCK (set {' + '.join(miss)} in Railway)" if miss else
                     "Voice: LIVE (ElevenLabs); each spoken reply costs a few characters")}


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/tenants/{tenant_id}/jarvis/speak")
def speak(tenant_id: uuid.UUID, body: SpeakIn, m: TenantMember, db: DB):
    """Jarvis's spoken reply (ElevenLabs), only when Steady switched voice on."""
    import os

    from .connectors import voice as V
    from .governance import audit

    if m.role != "owner":
        raise HTTPException(403, "only the owner turns Jarvis's voice on")
    vid = os.environ.get("JARVIS_VOICE_ID", "").strip()
    if not V.configured() or not vid:
        raise HTTPException(409, "voice is MOCK: set ELEVENLABS_API_KEY and JARVIS_VOICE_ID")
    text = body.text.strip()[:MAX_SPOKEN]
    audio = V.voice_backend().speak(vid, text)
    audit(db, tenant_id, m.user_id, "jarvis.spoke", "jarvis", None, chars=len(text),
          est_cents=V.estimate_cents(len(text)))
    db.commit()
    return Response(content=audio, media_type="audio/mpeg")

"""Jarvis in the City (ADR-073): Steady types or speaks to Jackson from inside the City.

Jarvis only READS and PROPOSES. It answers from real rows (Rule Zero), tells the City where
to fly the camera, and offers next steps. It never spends, sends, publishes or launches:
- "run an opportunity scan" starts the same scan as the console button; any paid search in
  it waits in Approvals as always;
- anything it can't answer is offered as a normal command, which Steady sends himself and
  which goes through planning, policy and approvals like every command.
Spoken replies use ElevenLabs only when Steady switches voice on (JARVIS_VOICE_ID); each one
is short and audited with its character count and estimated cost.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .deps import DB, TenantMember

router = APIRouter(tags=["jarvis"])
MAX_SPOKEN = 320


class AskIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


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


@router.post("/tenants/{tenant_id}/jarvis/ask")
def ask(tenant_id: uuid.UUID, body: AskIn, m: TenantMember, db: DB) -> dict:
    text = body.text.strip()
    low = text.lower()
    out: dict | None = _legs(db, tenant_id, text, m.role == "owner")  # ADR-254
    if out is not None:
        pass
    elif re.search(r"\b(waiting|need(s)? me|my (yes|approval)|inbox|approve)\b", low):
        out = _waiting(db, tenant_id)
    elif re.search(r"\b(revenue|sales|money|earn|income|profit)\b", low):
        out = _revenue(db, tenant_id)
    elif re.search(r"\b(scan|opportunit|ideas?)\b", low):
        out = {"answer": "I can run an opportunity scan now. Paid searches inside it still "
                         "wait for your approval.",
               "focus": {"kind": "board"}, "items": [],
               "propose": {"action": "scan", "label": "Run the scan"}}
    elif re.search(r"\b(show|go to|open|fly|take me)\b", low):
        out = _company(db, tenant_id, text)
    if out is None:
        out = _company(db, tenant_id, text)
    if out is None:
        out = {"answer": "I answer from real data: what's waiting on you, revenue, any "
                         "company or department, or an opportunity scan. I can send this "
                         "to my planners as a command instead; it goes through approvals.",
               "focus": None, "items": [],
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

"""ADR-251: the Delivery team (the Delivery leg), every piece switched off.

Jackson's Delivery leg as six named agents over the delivery machinery that already exists:
Whop payments and memberships as Whop reported them (ADR-041, ADR-098), the Whop sales loop
that drafts a welcome email for a fresh sale and asks Steady before it goes (ADR-079), the
Discord/Telegram access sync (ADR-044), support tickets (ADR-068), the CRM, the website
factory (sites, Netlify) and Preview (ADR-161).

What it does:
- `orders()` is the Delivery Lead: every paid Whop order of the last 30 days, whether its
  welcome went out (the sales loop's Approval or a Delivery draft) and whether Whop gives
  the buyer access, and a flag on any that has stalled for an hour. Read-only.
- Welcome Sender: a welcome email draft in Preview for a paid order that has no welcome
  at all (the sales loop starts one only for a sale Jackson heard about within 48 hours).
- Access Granter: an access plan for an order whose access Jackson can't confirm. Held:
  granting access in Whop changes Steady's account, so only he does it.
- Project Intake: a build brief for each Make It Command client marked Won in the CRM, from
  what the client told us (the contact's notes). Held; it opens no GitHub issue.
- Support Agent: an answer draft for an open ticket the course and FAQ facts in this file
  (or the business's offer notes) cover. Refunds, cancels, angry customers and trading
  questions are listed for Steady instead.
- Status Updater: an update email draft when a Make It client's site is built or goes live
  (the real live link only, never a MOCK one).

Every output is a draft or a read-only report. Emails are email ContentItems, which Jackson
never sends or posts (the content route refuses email); held drafts can't be approved as
posts. Switches (MemoryRecord `delivery_team:switch:<agent>`) are OFF until Steady turns one
on. A switch only decides what runs by itself: the n8n run (`delivery-run`, every 30
minutes, event `delivery.run`) does nothing unless the Delivery Lead is on, and then only
the agents that are on. "Run once now" runs every agent once, on his press.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB

from .house_rules import DISCLAIMER, is_trading
from .models import (
    Business,
    Contact,
    ContentItem,
    KnowledgeDoc,
    MemoryRecord,
    RevenueEntry,
    SiteProject,
    Ticket,
    WhopMember,
    WorkflowRun,
)

TAG = "ADR-251"
PREFIX = "Delivery team"
SWITCH = "delivery_team:switch:"
OPT_OUT = "Reply STOP and I won't email you again."
SIGN = "Steady\n{brand}\n{postal_address}"
MAKE_IT = "Steady Ventures"  # the LLC; Make It Command is its brand for client builds
MAKE_IT_BRAND = "Make It Command"
SU = "Steady Trades University"
WHOP_HUB = ("You can open everything from your Whop dashboard (whop.com/hub). If a community "
            "is included, your access is given once your Discord or Telegram is linked in "
            "Whop.")  # the sales loop's own welcome words (ADR-079)

DAYS = 30  # the Lead looks at paid orders Jackson learned of in the last 30 days
STALL_MINUTES = 60  # an order not onboarded an hour after it was paid is flagged
LIST_CAP = 200

# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = nothing it can run by itself).

AGENTS = [
    {"key": "lead", "name": "Delivery Lead", "brain": "AI",
     "job": "Lists every paid Whop order of the last 30 days and flags any that isn't "
            "onboarded (no welcome, or access not confirmed) an hour after it was paid. "
            "Read-only.",
     "auto": "Every 30 minutes (n8n workflow delivery-run) checks the orders and runs the "
             "agents that are on.",
     "keys": ["WHOP_API_KEY", "WHOP_WEBHOOK_SECRET"],
     "needs": ["the n8n workflow delivery-run installed and turned on"]},
    {"key": "welcome", "name": "Welcome Sender", "brain": "Automation",
     "job": "Drafts a welcome email in Preview for a paid order that has no welcome yet. "
            "Jackson never sends it.",
     "auto": "Drafts the missing welcome emails.",
     "keys": ["WHOP_WEBHOOK_SECRET", "RESEND_API_KEY", "RESEND_FROM"],
     "needs": ["you send it yourself, with your mailing address filled in"]},
    {"key": "access", "name": "Access Granter", "brain": "Automation",
     "job": "Writes an access plan (held) for a paid order whose course, replay or Discord "
            "access Jackson can't confirm. Granting access in Whop changes your account, so "
            "only you do it.",
     "auto": "Writes the access plans (nothing is granted).",
     "keys": ["WHOP_API_KEY", "DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID",
              "DISCORD_MEMBER_ROLE_ID"],
     "needs": ["your own press in Whop (or Community sync) for every access change"]},
    {"key": "intake", "name": "Project Intake", "brain": "AI",
     "job": "Turns a Make It Command client's intake (their notes in the CRM, marked Won) "
            "into a build brief (held) for you, Q or Claude Code. Opens no GitHub issue.",
     "auto": "Writes a build brief for each new Won Make It client.",
     "keys": ["ANTHROPIC_API_KEY"], "needs": []},
    {"key": "support", "name": "Support Agent", "brain": "AI",
     "job": "Drafts an answer in Preview to an open ticket when the course and FAQ facts "
            "cover it; refunds, cancels, angry customers and trading questions go to you.",
     "auto": "Drafts answers to the open tickets it can answer.",
     "keys": ["ANTHROPIC_API_KEY"], "needs": ["you send each answer yourself"]},
    {"key": "status", "name": "Status Updater", "brain": "Automation",
     "job": "Drafts an update email when a Make It client's site is built or goes live, with "
            "the real live link.",
     "auto": "Drafts the update emails.",
     "keys": ["NETLIFY_AUTH_TOKEN", "RESEND_API_KEY", "RESEND_FROM"],
     "needs": ["you send it yourself"]},
]
BY_KEY = {a["key"]: a for a in AGENTS}
WORKERS = ("welcome", "access", "intake", "support", "status")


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
        raise Refused(f"no agent '{key[:40]}' on the Delivery team")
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

def _when(s) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(s or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _money(c: int, cur: str = "usd") -> str:
    return f"${c / 100:,.2f}" if cur.lower() == "usd" else f"{c / 100:,.2f} {cur.upper()}"


def _norm(s: str | None) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(s or "").lower()))


def _have(db, tenant_id) -> dict[str, ContentItem]:
    return {c.title: c for c in db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title.like(f"{PREFIX} · %"))).all()}


def title(piece: str, ref: str) -> str:
    return f"{PREFIX} · {piece} · {ref}"[:300]


def _add(db, tenant_id, have: dict, made: list, *, agent: str, piece: str, ref: str,
         body: str, business_id=None, held: str | None = None, to: str | None = None,
         note: str = "") -> None:
    t = title(piece, ref)
    if t in have:
        return
    review = {"passed": held is None, "template": True, "team": "delivery", "agent": agent,
              "ref": ref, "to": to,
              "note": note or "Delivery team draft: Jackson never sends email. Fill in the "
                              "placeholders and send it yourself."}
    if held:
        review["held"] = held
    c = ContentItem(tenant_id=tenant_id, business_id=business_id, channel="email",
                    kind="email" if held is None else f"delivery_{agent}", title=t, body=body,
                    hashtags=[], assets=[], status="in_review", review=review)
    db.add(c)
    have[t] = c
    made.append(t)


def _make_it(db, tenant_id) -> Business | None:
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == MAKE_IT.lower()))


# --- the Delivery Lead: paid orders --------------------------------------------------------

def _loop_runs(db, tenant_id, refs: list[str]) -> dict[str, str]:
    """The Whop sales loop's welcome runs (ADR-079), by Whop id: run status."""
    want = {f"whop-loop-{r[:80]}-sale_onboard": r for r in refs if r}
    if not want:
        return {}
    rows = db.execute(select(WorkflowRun.idempotency_key, WorkflowRun.status).where(
        WorkflowRun.tenant_id == tenant_id,
        WorkflowRun.idempotency_key.in_(list(want)))).all()
    return {want[k]: s for k, s in rows}


LOOP = {"queued": ("drafting", "the welcome is being drafted"),
        "running": ("drafting", "the welcome is being drafted"),
        "waiting_approval": ("waiting", "the welcome email waits for your yes in Approvals"),
        "succeeded": ("done", "you approved the welcome email (sent if email is live)"),
        "failed": ("skipped", "the welcome email was stopped (rejected or failed)"),
        "canceled": ("skipped", "the welcome email was canceled")}


def _welcome(loop: str | None, draft: ContentItem | None) -> tuple[str, str]:
    if loop:
        return LOOP.get(loop, ("drafting", f"welcome run {loop}"))
    if draft is not None:
        if draft.status == "rejected":
            return "skipped", "you rejected the welcome draft"
        from .preview import approved

        if approved(draft) or draft.status == "approved":
            return "done", "you approved the welcome draft in Preview (yours to send)"
        return "waiting", "the welcome draft waits in Preview"
    return "none", "no welcome yet"


def _access(m: WhopMember | None) -> tuple[str, str]:
    from .connectors.community import discord_configured
    from .connectors.whop import ACCESS

    if m is None:
        return "check", ("Jackson can't match this payment to a Whop membership: check the "
                         "buyer's access in Whop")
    if m.status not in ACCESS:
        return "check", f"the membership is '{m.status}' in Whop, so Whop isn't giving access"
    if m.discord_id and m.discord_synced != "granted" and discord_configured():
        return "discord", ("Discord is linked but the member role isn't given yet "
                           "(Community sync gives it)")
    return "ok", "Whop gives access (membership active)"


def orders(db, tenant_id, now: datetime | None = None, owner: bool = True) -> list[dict]:
    """The Delivery Lead: paid Whop orders of the last 30 days, each with its welcome and
    access state, newest first. Read-only. Buyer names only for the owner (ADR-098)."""
    now = now or datetime.now(UTC)
    rows = db.scalars(select(RevenueEntry).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop",
        RevenueEntry.kind == "actual", RevenueEntry.created_at >= now - timedelta(days=DAYS))
        .order_by(RevenueEntry.created_at.desc()).limit(LIST_CAP)).all()
    refs = [r.reference.removeprefix("whop:") for r in rows]
    members: dict[str, tuple[WhopMember, dict]] = {}
    if refs:
        ms = db.scalars(select(WhopMember).where(
            WhopMember.tenant_id == tenant_id,
            or_(*[cast(WhopMember.purchases, JSONB).contains([{"payment_id": p}])
                  for p in refs]))).all()
        for m in ms:
            for p in m.purchases or []:
                if p.get("payment_id") in refs:
                    members[p["payment_id"]] = (m, p)
    names = {b.id: b for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id)).all()}
    loops = _loop_runs(db, tenant_id, refs + [m.membership_id for m, _ in members.values()])
    have = _have(db, tenant_id)
    out = []
    for r, ref in zip(rows, refs, strict=True):
        m, p = members.get(ref, (None, {}))
        paid = _when(p.get("at")) or r.created_at
        if paid is not None and paid.tzinfo is None:
            paid = paid.replace(tzinfo=UTC)
        if paid is not None and now - paid > timedelta(days=DAYS):
            continue  # an old sale a sync backfilled: not a new order to onboard
        if not p.get("at") and r.period < (now - timedelta(days=DAYS)).strftime("%Y-%m"):
            continue  # no member to date it, but Whop's paid month is older than the window
        b = names.get(r.business_id)
        loop = loops.get(ref) or (loops.get(m.membership_id) if m is not None else None)
        w, w_why = _welcome(loop, have.get(title("Welcome", ref)))
        a, a_why = _access(m)
        onboarded = w == "done" and a == "ok"
        late = paid is not None and now - paid >= timedelta(minutes=STALL_MINUTES)
        missing = ([] if w in ("done", "skipped") else [w_why]) + ([] if a == "ok" else [a_why])
        buyer = ((m.name or m.username) if m is not None else None) if owner else None
        out.append({
            "ref": ref, "amount_cents": r.amount_cents, "currency": r.currency,
            "money": _money(r.amount_cents, r.currency),
            "business": b.name if b else None, "business_id": str(b.id) if b else None,
            "product": p.get("product") or (b.name if b else None),
            "buyer": buyer or ("a buyer" if not owner else None),
            "membership": m.membership_id if m is not None else None,
            "paid_at": paid.isoformat() if paid else None,
            "welcome": w, "welcome_why": w_why, "access": a, "access_why": a_why,
            "onboarded": onboarded,
            "stalled": bool(not onboarded and late and missing),
            "flag": (f"{_money(r.amount_cents, r.currency)} for "
                     f"{p.get('product') or (b.name if b else 'a Whop product')}: "
                     + "; ".join(missing)) if (not onboarded and late and missing) else None,
        })
    return out


# --- Welcome Sender -----------------------------------------------------------------------

SU_PITCH = ("Steady Trades University is a university built for traders: from nothing to "
            "something. Not just some Zoom one-on-one session: you learn, get graded as if "
            "you were a real student, and earn certificates. You'll read charts, entries and "
            "exits the Steady way.")


def welcome_email(order: dict, buyer: str | None) -> tuple[str, bool]:
    """(body, trading) for one paid order. Only facts Jackson has; placeholders are marked."""
    biz = order.get("business") or ""
    product = order.get("product") or biz or "your purchase"
    first = (buyer or "").split(" ")[0] or "{first_name}"
    trading = is_trading(biz)
    if biz.lower() == MAKE_IT.lower():
        brand = MAKE_IT_BRAND
        middle = ("Next step: reply with a few lines about your business (what you do, who "
                  "your customers are, the pages you want and any website you like). I'll "
                  "turn it into the build plan and show it to you before work starts.")
    elif trading:
        brand = SU
        middle = f"{SU_PITCH}\n\n{WHOP_HUB}"
    else:
        brand = biz or "Steady"
        middle = WHOP_HUB
    body = (f"Subject: Welcome to {product}\n\n"
            f"Hi {first},\n\n"
            f"Thank you for joining {product}.\n\n"
            f"{middle}\n\n"
            "Reply to this email with any question and a person will help.\n\n"
            + SIGN.replace("{brand}", brand) + f"\n\n{OPT_OUT}"
            + (f"\n\n{DISCLAIMER}" if trading else ""))
    return body, trading


def _welcomes(db, tenant_id, os_: list[dict], have: dict, made: list) -> None:
    for o in os_:
        if o["welcome"] != "none":
            continue
        body, _ = welcome_email(o, o["buyer"])
        _add(db, tenant_id, have, made, agent="welcome", piece="Welcome", ref=o["ref"],
             body=body, business_id=_uuid(o["business_id"]), to=None,
             note="Welcome draft: Whop doesn't give Jackson this buyer's email here, so copy "
                  "it from Whop. Fill in your mailing address, then send it yourself. "
                  "Jackson never sends email.")


def _uuid(s):
    import uuid

    try:
        return uuid.UUID(str(s)) if s else None
    except ValueError:
        return None


# --- Access Granter -----------------------------------------------------------------------

ACCESS_HELD = ("an access plan, not an email: granting access in Whop changes your account, "
               "so only you do it (Jackson never grants or removes access)")


def access_plan(o: dict) -> str:
    what = o.get("product") or o.get("business") or "this product"
    steps = ["Open Whop > Members and find the buyer of payment " + o["ref"] + "."]
    if o["access"] == "discord":
        steps.append("Their Discord is linked in Whop but the member role isn't given yet. "
                     "Press Community sync in Jackson (Community page) and it gives the role "
                     "to every member whose Whop membership is active.")
    elif o.get("membership"):
        steps.append(f"Membership {o['membership']}: {o['access_why']}. If they paid and "
                     "should be in, fix the membership in Whop yourself.")
    else:
        steps.append("Jackson has no Whop membership for this payment. Check in Whop that "
                     f"the buyer can open {what} (course, replay or Discord).")
    steps.append("When it's done, reject this plan in Preview to clear it.")
    return (f"ACCESS PLAN ({what}, {o['money']}): nothing has been granted\n\n"
            + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)))


def _access_plans(db, tenant_id, os_: list[dict], have: dict, made: list) -> None:
    for o in os_:
        if o["access"] == "ok":
            continue
        _add(db, tenant_id, have, made, agent="access", piece="Access plan", ref=o["ref"],
             body=access_plan(o), business_id=_uuid(o["business_id"]), held=ACCESS_HELD,
             note="Access plan: you make every access change in Whop yourself.")


# --- Project Intake -----------------------------------------------------------------------

INTAKE_HELD = ("a build brief for you, Q or Claude Code, not an email: Jackson opens no "
               "GitHub issue and builds nothing by itself")


def clients(db, tenant_id) -> list[Contact]:
    """Make It Command clients: contacts of Steady Ventures marked Won in the CRM."""
    b = _make_it(db, tenant_id)
    if b is None:
        return []
    return list(db.scalars(select(Contact).where(
        Contact.tenant_id == tenant_id, Contact.business_id == b.id, Contact.stage == "won")
        .order_by(Contact.updated_at.desc()).limit(LIST_CAP)).all())


def build_brief(c: Contact) -> str:
    name = c.company or c.name
    said = (c.notes or "").strip()
    req = {"business_name": name, "tagline": "TO ASK the client",
           "contact_email": c.email or None, "pages": ["about", "services", "contact"],
           "services": []}
    open_q = ["their one-line tagline", "the services to list, in their words",
              "brand colours and a logo file", "the domain they own (or want)",
              "photos they have the rights to use", "how customers book or contact them"]
    return (f"BUILD BRIEF ({MAKE_IT_BRAND} client: {name})\n\n"
            f"Client: {c.name}" + (f" ({c.company})" if c.company else "") + "\n"
            f"Email: {c.email or 'not in the CRM'}\n"
            f"Industry: {c.industry or 'not in the CRM'}\n\n"
            "What they told us (their words, from the CRM notes):\n"
            + (said[:3000] if said else "(nothing yet: ask them the questions below)")
            + "\n\nStill to ask them:\n" + "\n".join(f"- {q}" for q in open_q)
            + "\n\nSite requirements to start from (website factory, fill the TO ASK "
              "parts):\n" + json.dumps(req, indent=2)
            + "\n\nBuild: you, Q or Claude Code. Show the client the first version before it "
              "goes live; going live always needs your yes. Use only their words and "
              "photos; no reviews, results or prices they didn't give.")


def _briefs(db, tenant_id, have: dict, made: list) -> None:
    for c in clients(db, tenant_id):
        _add(db, tenant_id, have, made, agent="intake", piece="Build brief", ref=str(c.id),
             body=build_brief(c), business_id=c.business_id, held=INTAKE_HELD,
             note="Build brief: hand it to whoever builds the site; Jackson opens no "
                  "GitHub issue.")


# --- Support Agent ------------------------------------------------------------------------

# Words that always go to Steady, never to a draft.
HAND = re.compile(r"\b(refund|chargeback|charge ?back|dispute|cancel\w*|money back|lawyer|"
                  r"scam|fraud|sue)\b", re.I)
ADVICE = re.compile(r"\b(should i (buy|sell)|which stock|what (stock|ticker)|signal|"
                    r"tip|calls? or puts?|guarantee\w*)\b", re.I)

# Facts that exist today (the Whop welcome words of ADR-079; Steady's own SU pitch and the
# app's features; Make It Command's written-scope promise). Keywords pick an entry.
FAQ = [
    {"key": "access", "trading": None,
     "words": ("access", "log in", "login", "sign in", "can't get in", "cant get in",
               "where do i", "how do i get", "link"),
     "answer": WHOP_HUB},
    {"key": "community", "trading": None,
     "words": ("discord", "telegram", "community", "role", "server"),
     "answer": "Discord or Telegram access comes from your Whop membership: link your "
               "Discord or Telegram in your Whop account settings and the access is given "
               "once it's linked."},
    {"key": "su", "trading": True,
     "words": ("what's included", "whats included", "what do i get", "quiz", "certificate",
               "class", "classes", "lesson", "graded"),
     "answer": SU_PITCH + " It has graded quizzes, practice cards, the Replay Trainer and "
               "certificates."},
    {"key": "replay", "trading": True, "words": ("replay", "practice", "practise"),
     "answer": "The Replay Trainer lets you practise entries and exits on market replay, "
               "scored on execution, not profit."},
    {"key": "scope", "trading": False,
     "words": ("price", "cost", "quote", "how much", "scope"),
     "answer": "You get a written scope and price before any work starts."},
]


def _match(text: str, trading: bool, docs: list[KnowledgeDoc]) -> tuple[str, str] | None:
    low = f" {text.lower()} "
    for f in FAQ:
        if f["trading"] is not None and f["trading"] != trading:
            continue
        if any(w in low for w in f["words"]):
            return f["answer"], f"the {f['key']} FAQ"
    words = set(re.findall(r"[a-z]{4,}", low))
    for d in docs:
        t = set(re.findall(r"[a-z]{4,}", d.title.lower()))
        if len(t & words) >= 2 and d.body.strip():
            return d.body.strip()[:800], f"your offer notes '{d.title[:80]}'"
    return None


def triage(db, tenant_id) -> tuple[list[dict], list[dict]]:
    """Open tickets split into (answerable from the facts, left for Steady). Read-only."""
    tickets = db.scalars(select(Ticket).where(
        Ticket.tenant_id == tenant_id, Ticket.status == "open")
        .order_by(Ticket.created_at.desc()).limit(LIST_CAP)).all()
    biz = {b.id: b for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id)).all()}
    docs: dict = {}
    can, yours = [], []
    for t in tickets:
        text = f"{t.subject}\n{t.body}"
        b = biz.get(t.business_id)
        trading = is_trading(b.name if b else None, b.kind if b else None)
        short = (t.subject or t.body)[:120]
        why = ("angry or upset" if t.mood != "calm" else
               "a refund, cancel or dispute" if HAND.search(text) else
               "a trading question (no advice from Jackson)"
               if trading and ADVICE.search(text) else None)
        if why is None:
            if t.business_id not in docs:
                docs[t.business_id] = list(db.scalars(select(KnowledgeDoc).where(
                    KnowledgeDoc.tenant_id == tenant_id,
                    KnowledgeDoc.business_id == t.business_id,
                    KnowledgeDoc.folder == "offer")).all()) if t.business_id else []
            hit = _match(text, trading, docs[t.business_id])
            if hit is not None:
                can.append({"ticket": t, "business": b, "trading": trading,
                            "answer": hit[0], "source": hit[1]})
                continue
            why = "nothing in the course or FAQ facts answers it"
        yours.append({"ticket": str(t.id), "subject": short, "why": why})
    return can, yours


def support_drafts(db, tenant_id, have: dict, made: list) -> list[dict]:
    """Answer drafts for open tickets the facts cover. Returns the tickets left for Steady."""
    can, yours = triage(db, tenant_id)
    for x in can:
        t, b, trading = x["ticket"], x["business"], x["trading"]
        subj = (t.subject or "your question").strip()
        subj = subj if subj.lower().startswith("re:") else f"Re: {subj}"
        brand = (MAKE_IT_BRAND if b is not None and b.name.lower() == MAKE_IT.lower()
                 else b.name if b is not None else "Steady")
        body = (f"Subject: {subj[:200]}\n\nHi {{first_name}},\n\nThanks for reaching out. "
                f"{x['answer']}\n\nIf that doesn't fix it, reply here and I'll look at it "
                "myself.\n\n" + SIGN.replace("{brand}", brand) + f"\n\n{OPT_OUT}"
                + (f"\n\n{DISCLAIMER}" if trading else ""))
        _add(db, tenant_id, have, made, agent="support", piece="Support answer", ref=str(t.id),
             body=body, business_id=t.business_id, to=t.from_address or None,
             note=f"Support answer drafted from {x['source']}. Check it, then send it yourself "
                  "and mark the ticket answered. Jackson never sends email.")
    return yours


# --- Status Updater -----------------------------------------------------------------------

def _client_sites(db, tenant_id) -> list[tuple[SiteProject, Contact]]:
    cs = clients(db, tenant_id)
    if not cs:
        return []
    out = []
    for s in db.scalars(select(SiteProject).where(SiteProject.tenant_id == tenant_id)).all():
        req = s.requirements or {}
        mail = str(req.get("contact_email") or "").strip().lower()
        name = _norm(req.get("business_name"))
        for c in cs:
            if (mail and c.email and c.email.lower() == mail) or (
                    name and c.company and _norm(c.company) == name):
                out.append((s, c))
                break
    return out


def status_email(s: SiteProject, c: Contact) -> tuple[str, str] | None:
    """(stage, body) for the step the site is at now, or None (nothing to tell yet)."""
    first = (c.name or "").split(" ")[0] or "{first_name}"
    name = (s.requirements or {}).get("business_name") or s.name
    if s.status == "live" and (s.live_url or "").startswith("https://"):
        stage, news = "live", f"Your new site for {name} is live: {s.live_url}"
    elif s.status == "ready":
        stage, news = "built", (f"The first version of your site for {name} is built and "
                                "passed our checks. I'll walk you through it before it goes "
                                "live.")
    else:
        return None  # a draft site, or a MOCK "live" address: nothing real to report
    return stage, (f"Subject: {name}: your website update\n\nHi {first},\n\n{news}\n\n"
                   "Reply with any change you want.\n\n"
                   + SIGN.replace("{brand}", MAKE_IT_BRAND) + f"\n\n{OPT_OUT}")


def _status(db, tenant_id, have: dict, made: list) -> None:
    for s, c in _client_sites(db, tenant_id):
        got = status_email(s, c)
        if got is None:
            continue
        stage, body = got
        _add(db, tenant_id, have, made, agent="status", piece=f"Site update {stage}",
             ref=str(s.id), body=body, business_id=c.business_id, to=c.email or None,
             note="Site update draft: send it yourself. Jackson never sends email.")


# --- runs ---------------------------------------------------------------------------------

def run_once(db, tenant_id, agents: set[str] | None = None) -> dict:
    """The agents, once. `agents` limits it to some of them; None = every agent."""
    want = set(WORKERS) if agents is None else set(agents)
    have = _have(db, tenant_id)
    made: list[str] = []
    os_ = orders(db, tenant_id)
    if "welcome" in want:
        _welcomes(db, tenant_id, os_, have, made)
    if "access" in want:
        _access_plans(db, tenant_id, os_, have, made)
    if "intake" in want:
        _briefs(db, tenant_id, have, made)
    yours = support_drafts(db, tenant_id, have, made) if "support" in want else []
    if "status" in want:
        _status(db, tenant_id, have, made)
    if made:
        db.flush()
    return {"drafted": len(made), "titles": made, "orders": len(os_),
            "flagged": sum(1 for o in os_ if o["stalled"]), "for_you": yours}


def run(db, tenant_id) -> dict:
    """The automatic run (n8n event delivery.run): nothing unless the Lead is on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Delivery Lead is switched off: nothing done"}
    agents = {a for a in WORKERS if on.get(a)}
    out = run_once(db, tenant_id, agents)
    return {"ok": True, "recorded": (f"{out['orders']} paid orders, {out['flagged']} "
                                     f"flagged; {out['drafted']} drafts in Preview")}


# --- the dashboard ------------------------------------------------------------------------

def board(db, tenant_id, owner: bool = True) -> dict:
    on = switches(db, tenant_id)
    items = _have(db, tenant_id).values()
    waiting: dict[str, int] = {}
    held = 0
    for c in items:
        if c.status in ("draft", "in_review"):
            a = (c.review or {}).get("agent")
            waiting[a] = waiting.get(a, 0) + 1
            held += bool((c.review or {}).get("held"))
    os_ = orders(db, tenant_id, owner=owner)
    _, yours = triage(db, tenant_id)
    agents = []
    for a in AGENTS:
        ks = keys(a)
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]],
            "state": ("on" if on[a["key"]] else "off") if can_switch(a) else "manual",
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"],
            "waiting": waiting.get(a["key"], 0),
        })
    return {"agents": agents,
            "orders": os_[:20],
            "flags": [o["flag"] for o in os_ if o["flag"]][:20],
            "for_you": yours[:20],
            "totals": {"on": sum(1 for v in on.values() if v), "orders": len(os_),
                       "onboarded": sum(1 for o in os_ if o["onboarded"]),
                       "flagged": sum(1 for o in os_ if o["stalled"]),
                       "waiting": sum(waiting.values()), "held": held,
                       "for_you": len(yours)},
            "note": "Every switch starts off. A switch only decides what runs by itself; "
                    "nothing is sent, granted or charged without you.",
            "days": DAYS, "stall_minutes": STALL_MINUTES}

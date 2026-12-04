"""What to say this week for Steady Trades University (ADR-157).

Once a week Jackson writes ONE set of drafts that turn STU's real Whop and lead data into
words Steady can use today:
  3 posts   (today, in 2 days, in 4 days), on the Post button like every STU post
  2 DMs     to real groups picked by rules: newest leads, lapsed members, members renewing
            soon, new members. The names (as Whop or the lead form gave them) are on the
            approval card. With no real person to write to, the DM is for anyone who
            replies to a post, and it says so.
  1 email   to leads with an email address, or (Whop gives no emails) for Steady to send
            from Whop to past buyers.
Every draft has version A and version B (different angles), the REAL checkout link added
by code (or the marked PLACEHOLDER, which blocks Post), and the rule-only quality list
from ADR-147. The DMs and the email wait on Home's "What to say today" card: Approve A,
Approve B or Reject. That approves the words only (saved with who and when); Steady sends
the one he picked. They are not approval steps of the weekly job on purpose: a run waits
as a whole for a yes, so one unanswered DM would hold next week's set.
Nothing is posted, sent or charged from here.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from . import house_rules as H
from .worker_errors import NonRetryableError

KIND = "stu_say_week"
EVERY = timedelta(days=7)
POST_DAYS = (0, 2, 4)  # today, in 2 days, in 4 days
SEND_HOUR_UTC = 13  # about 8 AM US Eastern
LEAD_DAYS = 14

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["posts", "dms", "email"],
    "properties": {
        "posts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["cta", "a", "b"],
            "properties": {
                "cta": {"type": "string"},
                "a": {"type": "object", "additionalProperties": False,
                      "required": ["angle", "hook", "body"],
                      "properties": {"angle": {"type": "string"}, "hook": {"type": "string"},
                                     "body": {"type": "string"}}},
                "b": {"type": "object", "additionalProperties": False,
                      "required": ["angle", "hook", "body"],
                      "properties": {"angle": {"type": "string"}, "hook": {"type": "string"},
                                     "body": {"type": "string"}}}}}},
        "dms": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["cta", "a", "b"],
            "properties": {
                "cta": {"type": "string"},
                "a": {"type": "object", "additionalProperties": False,
                      "required": ["angle", "text"],
                      "properties": {"angle": {"type": "string"}, "text": {"type": "string"}}},
                "b": {"type": "object", "additionalProperties": False,
                      "required": ["angle", "text"],
                      "properties": {"angle": {"type": "string"},
                                     "text": {"type": "string"}}}}}},
        "email": {"type": "object", "additionalProperties": False,
                  "required": ["cta", "a", "b"],
                  "properties": {
                      "cta": {"type": "string"},
                      "a": {"type": "object", "additionalProperties": False,
                            "required": ["angle", "subject", "text"],
                            "properties": {"angle": {"type": "string"},
                                           "subject": {"type": "string"},
                                           "text": {"type": "string"}}},
                      "b": {"type": "object", "additionalProperties": False,
                            "required": ["angle", "subject", "text"],
                            "properties": {"angle": {"type": "string"},
                                           "subject": {"type": "string"},
                                           "text": {"type": "string"}}}}}},
}

MSG_RULES = """
Also write 2 DMs and 1 email, each in two versions (A and B) with different angles.
- dms: one per audience given, in the same order. Each is 2 to 4 short sentences, written
  to ONE person in that audience (start "Hi," with no name; the name is added by hand),
  about what they did (their real situation from the audience line), one useful thing, and
  the offer. No link: it is added after cta.
- email: to the email audience given. subject under 60 characters. text 3 to 6 short
  sentences, no greeting name, no sign-off, no link: the link goes after cta, then the
  opt-out line is added by code.
Never pretend you know the person. Never mention numbers that aren't in the facts."""

OPT_OUT = "Reply STOP and we won't email you again."


def _clip(s, n: int) -> str:
    import re

    return re.sub(r"[ \t]+", " ", str(s or "")).strip()[:n]


def audiences(db, tenant_id, business_id) -> list[dict]:
    """Who the two DMs are for, from real rows only, best first."""
    from .models import Contact, WhopMember
    from .offer_push import ACTIVE

    now = datetime.now(UTC)
    out = []
    leads = db.execute(select(Contact.id, Contact.name).where(
        Contact.tenant_id == tenant_id, Contact.business_id == business_id,
        Contact.source_type == "inbound", Contact.source_ref != "",
        Contact.created_at >= now - timedelta(days=LEAD_DAYS))
        .order_by(Contact.created_at.desc()).limit(20)).all()
    if leads:
        out.append({"key": "leads", "who": "newest leads", "count": len(leads),
                    "why": f"{len(leads)} lead(s) asked about STU in the last {LEAD_DAYS} "
                           "days and haven't bought",
                    "situation": "asked about the course recently and hasn't joined yet",
                    "names": [r.name for r in leads[:10] if r.name], "ids": []})
    rows = db.execute(select(WhopMember.membership_id, WhopMember.status,
                             WhopMember.period_end, WhopMember.created_at).where(
        WhopMember.tenant_id == tenant_id, WhopMember.business_id == business_id)).all()
    lapsed = [r.membership_id for r in rows if r.status not in ACTIVE]
    if lapsed:
        out.append({"key": "lapsed", "who": "lapsed members", "count": len(lapsed),
                    "why": f"{len(lapsed)} member(s) whose Whop access ended",
                    "situation": "was a member before; their access has ended",
                    "ids": lapsed[:20]})
    soon = []
    for r in rows:
        try:
            end = datetime.fromisoformat(str(r.period_end).replace("Z", "+00:00"))
        except ValueError:
            continue
        if r.status in ACTIVE and now <= end <= now + EVERY:
            soon.append(r.membership_id)
    if soon:
        out.append({"key": "renewing", "who": "members renewing this week",
                    "count": len(soon), "why": f"{len(soon)} member(s) renew or end in the "
                                               "next 7 days",
                    "situation": "a current member whose access renews or ends this week",
                    "ids": soon[:20]})
    new = [r.membership_id for r in rows if r.status in ACTIVE and r.created_at
           and r.created_at >= now - EVERY]
    if new:
        out.append({"key": "new", "who": "new members", "count": len(new),
                    "why": f"{len(new)} member(s) joined in the last 7 days",
                    "situation": "joined in the last week; a check-in so they get value fast",
                    "ids": new[:20]})
    while len(out) < 2:
        out.append({"key": "replies", "who": "anyone who replies to a post", "count": 0,
                    "why": "no real person matched yet: use it for the first reply or comment "
                           "on this week's posts",
                    "situation": "replied to or commented on one of STU's posts", "ids": []})
    return out[:2]


def email_audience(db, tenant_id, business_id) -> dict:
    from .models import Contact
    from .offer_push import facts

    n = int(db.scalar(select(func.count()).select_from(Contact).where(
        Contact.tenant_id == tenant_id, Contact.business_id == business_id,
        Contact.source_type == "inbound", Contact.email.is_not(None)))) or 0
    if n:
        return {"key": "leads_email", "who": "leads with an email address", "count": n,
                "why": f"{n} lead(s) left an email address",
                "send_from": "you: copy the version you approve into your email (Jackson "
                             "doesn't send it from here)"}
    f = facts(db, tenant_id, business_id)
    return {"key": "past_buyers", "who": "past Whop buyers", "count": f["past_buyers"],
            "why": (f"{f['past_buyers']} past Whop buyer(s); Whop doesn't give Jackson their "
                    "emails, so you send it from Whop") if f["past_buyers"]
            else "no email address on file yet: keep it for the first lead who leaves one",
            "send_from": "Whop (Whop doesn't give Jackson emails)"}


def _facts(db, tenant_id, b, link: str, price) -> dict:
    from .offer_push import facts

    f = facts(db, tenant_id, b.id)
    return {"business": b.name, "about": (b.description or "")[:600],
            "price_usd": price, "members_active": f["members_active"],
            "members_lapsed": f["members_lapsed"], "sales_30d": f["sales_30d"],
            "real_checkout_link": link != _placeholder()}


def _placeholder() -> str:
    from .reality import PLACEHOLDER

    return PLACEHOLDER


def _msg(raw, link: str, cta_default: str, email: bool = False) -> dict | None:
    """One DM or the email: {cta, a: {angle, text[, subject]}, b: ... | None}."""
    if not isinstance(raw, dict):
        return None
    cta = _clip(raw.get("cta"), 80) or cta_default
    out = {"cta": cta}
    for side in ("a", "b"):
        v = raw.get(side) if isinstance(raw.get(side), dict) else None
        body = _clip((v or {}).get("text"), 900)
        if not body:
            out[side] = None
            continue
        text = f"{body}\n\n{cta} {link}"
        if email:
            text += f"\n\n{H.DISCLAIMER}\n\n{OPT_OUT}"
        out[side] = {"angle": _clip(v.get("angle"), 60) or "another angle", "text": text,
                     **({"subject": _clip(v.get("subject"), 80) or "Steady Trades University"}
                        if email else {})}
    if out["a"] is None:
        out["a"], out["b"] = out.get("b"), None
    return out if out["a"] else None


def _mock(link: str, aud: list[dict], em: dict) -> tuple[list, list, dict]:
    posts = [{"a": {"angle": "MOCK", "hook": "[MOCK]", "body": "",
                    "text": f"[MOCK] STU post {i + 1} of 3: connect ANTHROPIC_API_KEY so "
                            f"Jackson writes it\n\n{link}"}, "b": None, "cta": ""}
             for i in range(3)]
    dms = [{"cta": "", "a": {"angle": "MOCK", "text": f"[MOCK] DM to {a['who']}: connect "
                                                      f"ANTHROPIC_API_KEY\n\n{link}"},
            "b": None} for a in aud]
    email = {"cta": "", "a": {"angle": "MOCK", "subject": "[MOCK]", "text":
                              f"[MOCK] email to {em['who']}: connect ANTHROPIC_API_KEY\n\n"
                              f"{link}\n\n{OPT_OUT}"}, "b": None}
    return posts, dms, email


def _checked(m: dict, link: str, price) -> dict:
    from . import copywriting as W

    for side in ("a", "b"):
        if m.get(side):
            m[side]["checks"] = W.checks(m[side]["text"], link, _placeholder(),
                                         ["trade", "steady trades"], price)
    return m


def week_handler(ctx):
    """Track A, weekly: 3 posts, 2 DMs, 1 email for STU, A and B each, real link. The posts
    wait for Post; the DMs and email become approval steps. Then the next week is queued."""
    from . import copywriting as W
    from .connectors.claims import check_claims
    from .content import review
    from .models import Business, ContentItem, RunEvent
    from .models_ai import ModelRequest
    from .payments import checkout_for
    from .reality import TEXT_CHANNEL
    from .worker import TaskResult

    now = datetime.now(UTC)
    with ctx.db_session() as db:
        b = db.get(Business, ctx.business_id) if ctx.business_id else None
        if b is None:
            raise NonRetryableError("Steady Trades University isn't set up as a company")
        c = checkout_for(db, ctx.tenant_id, b, live=True)
        link = c.get("url") or _placeholder()
        price = c.get("price")
        aud = audiences(db, ctx.tenant_id, b.id)
        em = email_audience(db, ctx.tenant_id, b.id)
        facts = _facts(db, ctx.tenant_id, b, link, price)
        name = b.name
        db.rollback()
    resp = ctx.call_model("standard", ModelRequest(
        system=W.RULES + "\n" + MSG_RULES + "\n" + H.VOICE, effort="low", max_tokens=6000,
        json_schema=SCHEMA,
        user=json.dumps({
            "facts": facts, "offer": f"{name} (stock trading education: price action, "
                                     "entries and exits, execution practice on replay)",
            "posts_wanted": 3,
            "posts_are": "three different useful stock-trading lessons (price action, "
                         "planning an entry or exit, sticking to a plan), for people learning "
                         "to trade, each ending with the invitation to join. Education only: "
                         "no income, profit or win-rate claims, no hype, no fake urgency",
            "dm_audiences": [{"who": a["who"], "their_situation": a["situation"]}
                             for a in aud],
            "email_audience": {"who": em["who"]}}, default=str)))
    if resp.mode == "mock":
        posts, dms, email = _mock(link, aud, em)
    else:
        got = json.loads(resp.text or "{}")
        posts = W.posts(got.get("posts") or [], link, H.DISCLAIMER)[:3]
        dms = [m for m in (_msg(x, link, "Here's the link:")
                           for x in (got.get("dms") or [])[:2]) if m]
        email = _msg(got.get("email"), link, "Join here:", email=True)
        if len(posts) < 3 or len(dms) < 2 or email is None:
            raise NonRetryableError("Claude's drafts were incomplete (need 3 posts, 2 DMs and "
                                    "1 email); nothing saved")
    every = [v["text"] for p in posts for v in (p["a"], p.get("b")) if v]
    every += [v["text"] for m in dms + [email] for v in (m["a"], m.get("b")) if v]
    bad = check_claims(" ".join(every))
    if bad:
        raise NonRetryableError("QA rejected the drafts: " + "; ".join(bad))
    week = f"{now:%G-W%V}"
    today = now.date()
    saved = []
    with ctx.db_session() as db:
        for i, post in enumerate(posts):
            day = today + timedelta(days=POST_DAYS[i])
            item = {"channel": TEXT_CHANNEL,
                    "title": f"{name}: say today {day:%a %b %d} (post {i + 1} of 3)"[:300],
                    "body": post["a"]["text"], "hashtags": [], "sponsored": False,
                    "assets": []}
            rv = review(item, None)
            ci = ContentItem(tenant_id=ctx.tenant_id, business_id=ctx.business_id,
                             run_id=ctx.run_id, kind="post",
                             ab=None if resp.mode == "mock" else W.ab_record(
                                 post, link, _placeholder(), ["trade", name.lower()], price),
                             status="in_review" if rv["passed"] else "draft", review=rv,
                             **item)
            db.add(ci)
            db.flush()
            saved.append({"id": str(ci.id), "day": day.isoformat(),
                          "hook": post["a"].get("hook"), "angle": post["a"].get("angle"),
                          "angle_b": (post.get("b") or {}).get("angle")})
        msgs = [{"kind": "dm", "n": i + 1, "to": a, **_checked(m, link, price)}
                for i, (a, m) in enumerate(zip(aud, dms, strict=False))]
        msgs.append({"kind": "email", "n": 1, "to": em, **_checked(email, link, price)})
        db.add(RunEvent(tenant_id=ctx.tenant_id, run_id=ctx.run_id, type="say.week", data={
            "week": week, "made_at": now.isoformat(), "mode": resp.mode,
            "business": name, "link_real": link != _placeholder(), "posts": saved,
            "messages": msgs}))
        db.commit()
    nxt = datetime.combine(today + EVERY, datetime.min.time(), UTC).replace(
        hour=SEND_HOUR_UTC)
    follow = [(KIND, "Next week's STU drafts (3 posts, 2 DMs, 1 email)", {},
               {"next_attempt_at": nxt})]
    return TaskResult({"week": week, "posts": [p["id"] for p in saved], "dms": len(dms),
                       "emails": 1, "mock": resp.mode == "mock", "link_real":
                       link != _placeholder(),
                       "summary": "STU this week: 3 posts, 2 DMs, 1 email drafted with A/B "
                                  "(nothing posted or sent)"}, follow_ups=follow)


KEYS = ("dm1", "dm2", "email1")


def decide(db, tenant_id, user_id, run_id, key: str, choice: str) -> dict:
    """Steady's yes (version A or B) or no on one DM / the email. Words only: nothing is
    sent. Saved with who and when; the newest decision counts."""
    from .governance import audit
    from .models import RunEvent

    if key not in KEYS or choice not in ("A", "B", "reject"):
        raise ValueError("unknown draft or choice")
    ev = db.scalars(select(RunEvent).where(RunEvent.tenant_id == tenant_id,
                                           RunEvent.run_id == run_id,
                                           RunEvent.type == "say.week")
                    .order_by(RunEvent.id.desc()).limit(1)).first()
    if ev is None:
        raise LookupError("no weekly set with that id")
    m = next((x for x in ev.data["messages"] if f"{x['kind']}{x['n']}" == key), None)
    if m is None:
        raise LookupError("no such draft in this set")
    if choice == "B" and not m.get("b"):
        raise ValueError("this draft has no version B")
    db.add(RunEvent(tenant_id=tenant_id, run_id=run_id, type="say.decided",
                    data={"key": key, "choice": choice, "by": str(user_id),
                          "at": datetime.now(UTC).isoformat()}))
    audit(db, tenant_id, user_id, "say.decided", "WorkflowRun", run_id, key=key,
          choice=choice, sent=False)
    side = m["b"] if choice == "B" else m["a"]
    return {"key": key, "choice": choice, "sent": False,
            "text": None if choice == "reject" else side["text"],
            "subject": None if choice == "reject" else side.get("subject")}


def start(db, tenant_id, user_id, force: bool = False) -> str | None:
    """Queue this week's set for STU unless one is queued, running or made in the last 6
    days (force=True: write a fresh set now)."""
    from .models import RunEvent, Task
    from .reality import stu
    from .runs import create_run

    b = stu(db, tenant_id)
    if b is None:
        return None
    if db.scalar(select(Task.id).where(Task.tenant_id == tenant_id, Task.kind == KIND,
                                       Task.status.in_(("queued", "running"))).limit(1)):
        if not force:
            return None
        from sqlalchemy import update

        db.execute(update(Task).where(Task.tenant_id == tenant_id, Task.kind == KIND,
                                      Task.status == "queued")
                   .values(next_attempt_at=datetime.now(UTC)))
        return "STU: this week's drafts moved up to now"
    recent = db.scalar(select(RunEvent.id).where(
        RunEvent.tenant_id == tenant_id, RunEvent.type == "say.week",
        RunEvent.created_at >= datetime.now(UTC) - timedelta(days=6)).limit(1))
    if recent and not force:
        return None
    create_run(db, tenant_id, user_id, {
        "type": "EXECUTE", "objective": "STU: what to say this week (3 posts, 2 DMs, 1 email)",
        "idempotency_key": f"say-week-{b.id}-{uuid.uuid4().hex[:12]}", "business_id": b.id},
        first_task={"kind": KIND, "title": "STU: write this week's posts, DMs and email",
                    "tool_scope": [], "input": {}})
    return "STU: this week's posts, DMs and email queued (drafts only)"


def ensure(session, tenant_id, user_id) -> list[str]:
    from .db import bind_tenant

    bind_tenant(session, tenant_id)
    out = start(session, tenant_id, user_id)
    session.commit()
    return [out] if out else []


def latest(db, tenant_id, show_names: bool = False) -> dict | None:
    """Home's 'What to say today': the newest set, with where each draft stands now. Names
    (as Whop or the lead form gave them) only for the owner (ADR-098)."""
    from .models import ContentItem, RunEvent, Task

    ev = db.scalars(select(RunEvent).where(RunEvent.tenant_id == tenant_id,
                                           RunEvent.type == "say.week")
                    .order_by(RunEvent.id.desc()).limit(1)).first()
    queued = db.scalar(select(Task.next_attempt_at).where(
        Task.tenant_id == tenant_id, Task.kind == KIND,
        Task.status.in_(("queued", "running"))).order_by(Task.next_attempt_at).limit(1))
    if ev is None:
        return {"set": None, "next_at": queued.isoformat() if queued else None}
    d = ev.data
    today = datetime.now(UTC).date().isoformat()
    ids = [uuid.UUID(p["id"]) for p in d["posts"]]
    state = dict(db.execute(select(ContentItem.id, ContentItem.status)
                            .where(ContentItem.id.in_(ids))).all()) if ids else {}
    posts = [{**p, "status": state.get(uuid.UUID(p["id"]), "gone"),
              "today": p["day"] == today} for p in d["posts"]]
    todays = next((p for p in posts if p["day"] == today), None) or next(
        (p for p in posts if p["day"] > today), None)
    chose = {}
    for x in db.scalars(select(RunEvent.data).where(RunEvent.run_id == ev.run_id,
                                                    RunEvent.type == "say.decided")
                        .order_by(RunEvent.id)):
        chose[x["key"]] = x
    msgs = []
    for m in d["messages"]:
        key = f"{m['kind']}{m['n']}"
        to = dict(m["to"])
        if not show_names:
            to.pop("names", None)
        c = chose.get(key)
        msgs.append({"key": key, "kind": m["kind"], "n": m["n"], "to": to,
                     "a": m["a"], "b": m.get("b"),
                     "status": "waiting" if c is None else
                     "rejected" if c["choice"] == "reject" else f"approved_{c['choice']}",
                     "decided_at": c["at"] if c else None})
    return {"set": {"run_id": str(ev.run_id), "week": d["week"], "made_at": d["made_at"],
                    "mock": d["mode"] == "mock", "link_real": d["link_real"],
                    "posts": posts, "today_post": todays, "messages": msgs,
                    "waiting": sum(1 for m in msgs if m["status"] == "waiting")},
            "next_at": queued.isoformat() if queued else None}

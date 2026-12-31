"""Jarvis's board (ADR-262): groups, the work inside them, asks and the saved conversation.

Steady talks to Jarvis about everything and Jarvis files each thing where it belongs:
- an ask is saved in its group first. "Saved" never means started;
- only work Jackson already does by itself, as drafts, starts from the sentence (a written
  post, a report). Everything else waits for "start it", which makes a plan and goes through
  policy and Approvals like every command;
- nothing here sends, posts, spends or switches anything on.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .jarvis_words import WORK_PLACES, Place, clean, scrub
from .models import (
    Business,
    ContentItem,
    JarvisAsk,
    JarvisGroup,
    JarvisMessage,
    JarvisSettings,
    JarvisWork,
    WorkflowRun,
)

COLUMNS = (("finished", "Finished"), ("building", "Being built"), ("not_started", "Not started"))
FILE_WINDOW = timedelta(minutes=5)  # how long "which group?" stays an open question
GENERIC = {"builds": "Client build", "apps": "Client app", "conversations":
           "Client conversation", "marketing": "Client campaign"}


def slug(name: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", name.lower())).strip("-")[:40] or "group"


def ensure_groups(db: Session, tenant_id: uuid.UUID) -> list[JarvisGroup]:
    """The live groups. The four kinds of work, and one per active business, appear the
    first time; a group Steady put away stays away."""
    from sqlalchemy.dialects.postgresql import insert

    have = {g.key: g for g in db.scalars(select(JarvisGroup).where(
        JarvisGroup.tenant_id == tenant_id))}
    rows = [{"key": p.key, "name": p.name, "kind": "work", "words": list(p.words),
             "sort": i, "business_id": None}
            for i, p in enumerate(WORK_PLACES) if p.key not in have]
    linked = {g.business_id for g in have.values() if g.business_id}
    used = set(have) | {r["key"] for r in rows}
    for i, b in enumerate(db.scalars(select(Business).where(
            Business.tenant_id == tenant_id, Business.status == "active")
            .order_by(Business.created_at, Business.name).limit(60))):
        if b.id in linked:
            continue
        key = slug(b.name)
        while key in used:
            key = f"{key[:33]}-{str(b.id)[:6]}" if not key.endswith(str(b.id)[:6]) else \
                str(b.id)[:40]
        used.add(key)
        rows.append({"key": key, "name": b.name[:80], "kind": "company", "words": [],
                     "sort": 20 + i, "business_id": b.id})
    for r in rows:  # two screens opening at once must not collide
        db.execute(insert(JarvisGroup).values(id=uuid.uuid4(), tenant_id=tenant_id, **r)
                   .on_conflict_do_nothing(index_elements=["tenant_id", "key"]))
    if rows:
        db.flush()
    return list(db.scalars(select(JarvisGroup).where(
        JarvisGroup.tenant_id == tenant_id, JarvisGroup.archived_at.is_(None))
        .order_by(JarvisGroup.kind.desc(), JarvisGroup.sort, JarvisGroup.name)))


def places(groups) -> list[Place]:
    return [Place(g.key, g.name, g.kind, tuple(g.words or ())) for g in groups]


def names(db: Session, tenant_id) -> list[dict]:
    s = db.get(JarvisSettings, tenant_id)
    return list(s.names or []) if s else []


# --- asks ----------------------------------------------------------------------------------

def ask_state(ask: JarvisAsk, run: WorkflowRun | None) -> tuple[str, str]:
    """(state, words) from the real run, so the board can't say "done" before it is."""
    if ask.status != "started" or run is None:
        return ask.status, {"saved": "Saved, not started", "done": "Done",
                            "dropped": "Dropped", "started": "Started"}[ask.status]
    return {"queued": ("started", "Started, waiting its turn"),
            "running": ("started", "Working on it"),
            "waiting_approval": ("waiting", "Waiting on your yes"),
            "succeeded": ("done", "Finished: the result is waiting for you to look at"),
            "failed": ("stopped", "Stopped: it didn't work"),
            "canceled": ("stopped", "Stopped by you")}.get(run.status, ("started", "Started"))


def asks(db: Session, tenant_id, group: JarvisGroup | None = None, limit: int = 40,
         film: bool = False, hide=()) -> list[dict]:
    q = select(JarvisAsk, WorkflowRun).join(
        WorkflowRun, WorkflowRun.id == JarvisAsk.run_id, isouter=True).where(
        JarvisAsk.tenant_id == tenant_id, JarvisAsk.status != "dropped")
    if group is not None:
        q = q.where((JarvisAsk.work_group_id == group.id)
                    | (JarvisAsk.company_group_id == group.id))
    out = []
    for a, run in db.execute(q.order_by(JarvisAsk.created_at.desc()).limit(limit)):
        state, words = ask_state(a, run)
        out.append({"id": str(a.id), "text": scrub(a.text, hide) if film else a.text,
                    "state": state, "words": words,
                    "run_id": str(a.run_id) if a.run_id else None,
                    "work_group_id": str(a.work_group_id) if a.work_group_id else None,
                    "company_group_id": str(a.company_group_id) if a.company_group_id else None,
                    "at": a.created_at.isoformat()})
    return out


_AUTO_POST = re.compile(
    r"^(?:write|draft|make|create|give me|get me)\b.{0,60}?"
    r"\b(?:posts?|captions?|tweets?|reel scripts?|video scripts?|content ideas?)\b")
_AUTO_REPORT = re.compile(r"^(?:run|make|write|give me|get me|do)\b.{0,30}?"
                          r"\b(?:daily report|briefing|ceo report|recap)\b")


_NUMBERS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def auto_task(text: str) -> dict | None:
    """The few asks Jackson starts from the sentence: drafts and reports only. A mention of
    a post isn't enough ("fix the post button" is a build)."""
    from .router import _channel, _count, refused

    s = clean(text)
    s = re.sub(r"^(?:(?:hey|ok|okay|jarvis|jackson|please|can you|could you|i want you to|"
               r"i need you to|let's|now|go) )+", "", s)
    if refused(text):
        return None
    if _AUTO_POST.match(s):
        n = next((i for i, w in enumerate(_NUMBERS, 2) if f" {w} " in f" {s} "), _count(text))
        return {"kind": "content_generate", "title": f"Draft content: {text[:200]}",
                "tool_scope": [], "input": {"brief": text[:2000], "channel": _channel(text),
                                            "count": n}}
    if _AUTO_REPORT.match(s):
        return {"kind": "daily_report", "title": f"CEO briefing: {text[:200]}",
                "tool_scope": [], "input": {}}
    return None


def business_of(db: Session, ask: JarvisAsk) -> uuid.UUID | None:
    if ask.company_group_id is None:
        return None
    return db.scalar(select(JarvisGroup.business_id).where(JarvisGroup.id ==
                                                           ask.company_group_id))


def start_ask(db: Session, ask: JarvisAsk, user_id, first_task: dict | None = None) -> str:
    """Hand an ask to Jackson's workers. Without `first_task` it becomes a plan that Jaxon
    routes, exactly like a command Steady typed. Raises CommandError (Global Stop...)."""
    from .runs import CommandError, create_run

    if ask.status != "saved":
        raise CommandError(409, "already_started", f"that ask is already {ask.status}")
    payload = {"type": "BUILD" if first_task else "PLAN", "objective": ask.text[:5000],
               "idempotency_key": f"jarvis-ask-{ask.id}", "business_id": business_of(db, ask)}
    if not first_task:
        payload["route"] = True
    run, _ = create_run(db, ask.tenant_id, user_id, payload, first_task=first_task,
                        announce=True)
    ask.run_id, ask.status = run.id, "started"
    db.flush()
    return str(run.id)


def last_open_ask(db: Session, tenant_id, user_id, unfiled: bool = False) -> JarvisAsk | None:
    q = select(JarvisAsk).where(JarvisAsk.tenant_id == tenant_id, JarvisAsk.user_id == user_id,
                                JarvisAsk.status == "saved",
                                JarvisAsk.created_at >= datetime.now(UTC) - FILE_WINDOW)
    if unfiled:
        q = q.where(JarvisAsk.work_group_id.is_(None), JarvisAsk.company_group_id.is_(None))
    return db.scalar(q.order_by(JarvisAsk.created_at.desc()).limit(1))


# --- work ----------------------------------------------------------------------------------

def work_out(w: JarvisWork, keys: dict, film: bool, hide) -> dict:
    """One piece of work. In filming view a piece without a camera-safe title shows only
    what kind of thing it is."""
    d = {"id": str(w.id), "state": w.state, "title": w.title, "about": w.about,
         "needs": w.needs, "link": w.link, "source": w.source,
         "steps": [w.steps_done, w.steps_total] if w.steps_total else None,
         "work_group": keys.get(w.work_group_id), "company_group": keys.get(w.company_group_id),
         "last_at": w.last_at.isoformat() if w.last_at else None,
         "checked_at": w.checked_at.isoformat() if w.checked_at else None, "hidden": False}
    if film:
        if w.film_title:
            d.update(title=w.film_title, about=scrub(w.about, hide), needs=scrub(w.needs, hide))
        else:
            d.update(title=GENERIC.get(keys.get(w.work_group_id), "Client work"), about=None,
                     needs=None, link=None, hidden=True)
    return d


def work(db: Session, tenant_id, group: JarvisGroup | None = None) -> list[JarvisWork]:
    q = select(JarvisWork).where(JarvisWork.tenant_id == tenant_id)
    if group is not None:
        q = q.where((JarvisWork.work_group_id == group.id)
                    | (JarvisWork.company_group_id == group.id))
    return list(db.scalars(q.order_by(JarvisWork.last_at.desc().nulls_last(),
                                      JarvisWork.title).limit(400)))


def columns(rows: list[dict]) -> list[dict]:
    col = {"waiting": "building"}  # waiting on Steady is still being built, and says so
    return [{"key": k, "name": n, "items": [r for r in rows if col.get(r["state"], r["state"])
                                            == k]} for k, n in COLUMNS]


def group_out(g: JarvisGroup, film: bool, hide) -> dict:
    return {"id": str(g.id), "key": g.key, "kind": g.kind,
            "name": scrub(g.name, hide) if film else g.name}


def board(db: Session, tenant_id, film: bool) -> dict:
    groups = ensure_groups(db, tenant_id)
    hide = names(db, tenant_id)
    keys = {g.id: g.key for g in groups}
    items = [work_out(w, keys, film, hide) for w in work(db, tenant_id)]
    todo = asks(db, tenant_id, film=film, hide=hide, limit=200)
    out = []
    for g in groups:
        side = "work_group" if g.kind == "work" else "company_group"
        mine = [i for i in items if i[side] == g.key]
        gid = str(g.id)
        out.append({**group_out(g, film, hide),
                    "finished": sum(i["state"] == "finished" for i in mine),
                    "building": sum(i["state"] in ("building", "waiting") for i in mine),
                    "not_started": sum(i["state"] == "not_started" for i in mine),
                    "waiting": sum(i["state"] == "waiting" for i in mine),
                    "asks": sum(a["state"] == "saved" and gid in (
                        a["work_group_id"], a["company_group_id"]) for a in todo)})
    stamps = [i["checked_at"] for i in items if i["checked_at"]]
    return {"groups": out, "work": items, "asks": todo[:40],
            "work_checked_at": min(stamps) if stamps else None, "film": film}


# --- the saved conversation ----------------------------------------------------------------

def add_message(db: Session, tenant_id, user_id, who: str, text: str, group_id=None,
                client_id: str | None = None, **meta) -> JarvisMessage:
    m = JarvisMessage(tenant_id=tenant_id, user_id=user_id, group_id=group_id, who=who,
                      text=text[:4000], meta=meta, client_id=client_id)
    db.add(m)
    db.flush()
    return m


def messages(db: Session, tenant_id, user_id, group_id=None, limit: int = 40,
             before: int | None = None) -> list[JarvisMessage]:
    """This person's own conversation in one place (NULL: the main one), oldest first."""
    q = select(JarvisMessage).where(
        JarvisMessage.tenant_id == tenant_id, JarvisMessage.user_id == user_id,
        JarvisMessage.group_id.is_(None) if group_id is None
        else JarvisMessage.group_id == group_id)
    if before:
        q = q.where(JarvisMessage.id < before)
    return list(db.scalars(q.order_by(JarvisMessage.id.desc()).limit(limit)))[::-1]


def message_out(m: JarvisMessage, film: bool, hide) -> dict:
    return {"id": m.id, "who": m.who, "text": scrub(m.text, hide) if film else m.text,
            "at": m.created_at.isoformat(), "ask_id": (m.meta or {}).get("ask_id")}


# --- the spoken rundown --------------------------------------------------------------------

def _count(n: int, one: str, many: str | None = None) -> str:
    small = ("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine")
    return f"{small[n] if n < 10 else n} {one if n == 1 else many or one + 's'}"


def _stale(checked_at: str | None) -> str:
    """The work list is a copy: once it's over an hour old, say how old, out loud."""
    if not checked_at:
        return ""
    h = int((datetime.now(UTC) - datetime.fromisoformat(checked_at)).total_seconds() // 3600)
    if h < 1:
        return ""
    if h < 48:
        return f", as of {h} hour{'s' if h > 1 else ''} ago"
    return f", as of {h // 24} days ago"


def going_out_today(db: Session, tenant_id) -> int:
    from .safeguards import tz

    start = datetime.now(tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(db.scalar(select(func.count()).select_from(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status == "scheduled",
        ContentItem.scheduled_for >= start,
        ContentItem.scheduled_for < start + timedelta(days=1))) or 0)


def rundown(db: Session, tenant_id, film: bool) -> dict:
    """What's waiting, what's moving, what goes out today, what was saved and never started.
    From rows only: no model, no guesses."""
    from .company import waiting_on_yes

    b = board(db, tenant_id, film)
    yes = waiting_on_yes(db, tenant_id)
    need = [w for w in b["work"] if w["state"] == "waiting"]
    moving = [w for w in b["work"] if w["state"] == "building"]
    saved = [a for a in b["asks"] if a["state"] == "saved"]
    out = going_out_today(db, tenant_id)
    parts = []
    if yes:
        parts.append(f"{_count(yes, 'thing needs', 'things need')} your yes in Approvals.")
    old = _stale(b["work_checked_at"])
    if need:
        first = [w for w in need if not w["hidden"]][:2]
        parts.append(f"{_count(len(need), 'piece of work is', 'pieces of work are')} waiting on "
                     f"you{old}." + "".join(
                         f" {w['title']}: {w['needs'].rstrip('.')}." if w["needs"] else
                         f" {w['title']}." for w in first))
    if moving:
        one, many = ("more is", "more are") if need else ("piece of work is",
                                                          "pieces of work are")
        parts.append(f"{_count(len(moving), one, many)} being built{'' if need else old}.")
    parts.append(f"{_count(out, 'post goes', 'posts go')} out today." if out else
                 "Nothing is scheduled to go out today.")
    if saved:
        parts.append(f"{_count(len(saved), 'ask is', 'asks are')} saved and not started.")
    if not yes and not need:
        parts.insert(0, "Nothing is waiting on you.")
    return {"answer": " ".join(parts),
            "items": [w["title"] + (f": {w['needs']}" if w["needs"] else "") for w in need[:6]]
            + [f"Saved: {a['text'][:120]}" for a in saved[:4]]}

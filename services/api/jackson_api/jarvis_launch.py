"""ADR-263: the launch line. One company, one box for each thing going out today, joined by a
line. Jarvis reads the counts and the money out loud, and only an okay said right after that,
on the same signed-in screen, sets it off.

- A box holds only things Steady already approved word for word: posts approved in Preview,
  an Instantly campaign he lined up, ads drafted inside an active Launch.
- One post per channel per okay, oldest approved first. The rest stay for the next one.
- The okay is good for exactly what was read (a fingerprint of every item), once, until it
  runs out. If anything changed since, nothing goes and Jarvis reads it again.
- Spending needs the private phrase too, and has to fit his daily and total limits.
- "Hold the ads" keeps those boxes back until he lets them go, and pauses what's running.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import jarvis_spend as S
from .jarvis_words import clean
from .models import (
    AdCampaign,
    ContentItem,
    JarvisEmail,
    JarvisHold,
    JarvisReadback,
    Launch,
    Task,
    Tenant,
    WorkflowRun,
)

OKAY_S = 40          # how long after the reading ends an okay still counts
LETTERS_PER_S = 11   # how fast Jarvis reads, on the slow side
CHANNELS = {"instagram": "Instagram", "tiktok": "TikTok", "youtube_shorts": "YouTube", "x": "X",
            "facebook": "Facebook", "linkedin": "LinkedIn", "reddit": "Reddit",
            "discord": "Discord", "telegram": "Telegram", "blog": "Blog"}
PLATFORMS = {"tiktok": "TikTok ads", "google": "Google ads", "meta": "Facebook and Instagram ads"}


def _n(n: int, one: str, many: str | None = None) -> str:
    small = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
    return f"{small[n] if n < 10 else f'{n:,}'} {one if n == 1 else many or one + 's'}"


def _box(key: str, name: str, kind: str, state: str, line: str, items=(), **kw) -> dict:
    return {"key": key, "name": name, "kind": kind, "state": state, "line": line,
            "items": list(items), "day_cents": 0, "max_cents": 0, **kw}


# --- the boxes -----------------------------------------------------------------------------

def _email_box(db: Session, tenant_id, business_id) -> dict:
    from .connectors import instantly as I

    if not I.configured():
        return _box("email", "Email", "email", "off", "Instantly isn't connected.")
    rows = db.scalars(select(JarvisEmail).where(
        JarvisEmail.tenant_id == tenant_id, JarvisEmail.business_id == business_id,
        JarvisEmail.status.in_(("ready", "started")))
        .order_by(JarvisEmail.created_at)).all()
    ready = [r for r in rows if r.status == "ready"]
    live = [r for r in rows if r.status == "started"]
    if not ready:
        if live:
            return _box("email", "Email", "email", "going", f"{live[0].name} is sending.",
                        live=[str(r.id) for r in live])
        return _box("email", "Email", "email", "empty", "No campaign lined up.")
    r = ready[0]
    pace = f", up to {r.daily_limit:,} a day" if r.daily_limit else ""
    return _box("email", "Email", "email", "ready",
                f"{r.name}: {r.people:,} {'person' if r.people == 1 else 'people'}{pace}.",
                [{"kind": "email", "ref": str(r.id), "seen": r.seen, "title": r.name}],
                say=f"an email campaign to {_n(r.people, 'person', 'people')}{pace}",
                later=len(ready) - 1, live=[str(x.id) for x in live])


def _post_boxes(db: Session, tenant_id, business_id) -> list[dict]:
    from .community_preview import COMMUNITY
    from .community_preview import configured as community_configured
    from .connectors import social
    from .preview import approved, sha
    from .safeguards import tz

    start = datetime.now(tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == business_id,
        ContentItem.channel != "email", (ContentItem.status == "approved") | (
            (ContentItem.status == "scheduled")
            & (ContentItem.scheduled_for >= start)
            & (ContentItem.scheduled_for < start + timedelta(days=1))))
        .order_by(ContentItem.approved_at, ContentItem.created_at).limit(200)).all()
    by: dict[str, list] = {}
    for c in rows:
        by.setdefault(c.channel, []).append(c)
    out = []
    for ch, items in by.items():
        name, key = CHANNELS.get(ch, ch.title()), f"post-{ch}"
        due = [c for c in items if c.status == "scheduled"]
        fit = [c for c in items if c.status == "approved" and approved(c)
               and not (c.review or {}).get("held")]
        live = community_configured(ch) if ch in COMMUNITY else social.configured()
        if fit and not live:
            out.append(_box(key, name, "post", "off", f"{name} posting isn't connected."))
        elif fit:
            c = fit[0]
            bad = _blocked(c)
            more = f" {_n(len(fit) - 1, 'more waits', 'more wait').capitalize()} after it." \
                if len(fit) > 1 else ""
            out.append(_box(key, name, "post", "blocked" if bad else "ready",
                            f"{_title(c)}: {bad}" if bad else f"{_title(c)}.{more}",
                            [] if bad else [{"kind": "post", "ref": str(c.id), "seen": sha(
                                f"{c.channel}|{c.body}|{json.dumps(c.assets, sort_keys=True)}"),
                                "title": _title(c)}],
                            say=f"one {name} post", later=len(fit) - 1))
        elif due:
            at = due[0].scheduled_for.astimezone(tz())
            out.append(_box(key, name, "post", "going", f"{_title(due[0])} goes out at "
                            f"{at.strftime('%I:%M %p').lstrip('0')}."))
        else:
            out.append(_box(key, name, "post", "blocked", f"{_title(items[0])}: look at it in "
                            "Preview and approve the words first."))
    return out


def _title(c: ContentItem) -> str:
    t = (c.title or "").strip() or " ".join((c.body or "").split()[:8]) or "Untitled post"
    return t[:90].rstrip(".")


def _blocked(c: ContentItem) -> str | None:
    from .community_preview import COMMUNITY
    from .connectors.social import missing_media
    from .preview import has_placeholder
    from .reality import PLACEHOLDER

    if PLACEHOLDER in (c.body or "") or has_placeholder(c.body):
        return "a link in it is still a placeholder."
    if c.channel not in COMMUNITY:
        why = missing_media(c.channel, c.assets or [])
        if why:
            return why.split(":")[0] + "."
    return None


def _ad_boxes(db: Session, tenant_id, business_id) -> list[dict]:
    from .connectors.ads import connected
    from .launches import metrics
    from .safeguards import tz

    t = datetime.now(UTC)
    las = [x for x in db.scalars(select(Launch).where(
        Launch.tenant_id == tenant_id, Launch.business_id == business_id,
        Launch.status == "active").order_by(Launch.created_at.desc()))
        if (x.channels or {}).get("ads") and x.starts_at <= t < x.ends_at]
    left = {x.id: metrics(db, x)["budget_left_cents"] for x in las}
    rows = db.scalars(select(AdCampaign).where(
        AdCampaign.tenant_id == tenant_id, AdCampaign.business_id == business_id,
        AdCampaign.status.in_(("draft", "active"))).order_by(AdCampaign.created_at)).all()
    out = []
    for p, name in PLATFORMS.items():
        mine = [c for c in rows if c.platform == p]
        live = [c for c in mine if c.status == "active"]
        drafts = [c for c in mine if c.status == "draft"]
        key = f"ads-{p}"
        if not connected(p):
            out.append(_box(key, name, "ad", "off", "Not connected."))
            continue
        la = next((x for x in las if p in ((x.channels or {}).get("ad_platforms") or [])), None)
        full = [c for c in drafts if c.external_ad_id]
        running = [str(c.id) for c in live]
        if not drafts:
            out.append(_box(key, name, "ad", "going" if live else "empty",
                            f"{_n(len(live), 'ad').capitalize()} running." if live else
                            "No ad drafted.", live=running))
        elif not full:
            out.append(_box(key, name, "ad", "blocked", f"{drafts[0].name}: the ad itself isn't "
                            "added yet.", live=running))
        elif la is None:
            out.append(_box(key, name, "ad", "blocked", "No approved Launch covers these ads.",
                            live=running))
        else:
            c = full[0]
            day, top = S.most(c, la, left[la.id])
            left[la.id] -= top
            end = la.ends_at.astimezone(tz())
            until = f"{end.strftime('%B')} {end.day}"
            a_day = S.money(c.daily_budget_cents)
            cost = f"{a_day} a day until {until}, {S.money(top)} at the very most"
            out.append(_box(key, name, "ad", "ready", f"{c.name}: {cost}.", [{
                "kind": "ad", "ref": str(c.id), "seen": f"{c.external_ad_id}|"
                f"{c.daily_budget_cents}|{la.id}|{la.version}|{la.ends_at.isoformat()}",
                "title": c.name, "launch_id": str(la.id)}], day_cents=day, max_cents=top,
                say=f"{name} at {cost}", later=len(full) - 1, live=running))
    return out


def line(db: Session, tenant_id, business_id) -> list[dict]:
    """Every box for this company today, in order: email, posts, ads."""
    held = set(db.scalars(select(JarvisHold.box).where(
        JarvisHold.tenant_id == tenant_id, JarvisHold.business_id == business_id)))
    out = [_email_box(db, tenant_id, business_id), *_post_boxes(db, tenant_id, business_id),
           *_ad_boxes(db, tenant_id, business_id)]
    busy = starting(db, tenant_id, business_id)
    for b in out:
        b["held"] = b["key"] in held
        if any(i["ref"] in busy for i in b["items"]):  # okayed already, the worker has it
            b.update(state="going", items=[], day_cents=0, max_cents=0, line="Starting now.")
    return out


def starting(db: Session, tenant_id, business_id) -> set[str]:
    """What an earlier okay set off that hasn't finished starting. It can't go twice."""
    rows = db.scalars(select(JarvisReadback.results).where(
        JarvisReadback.tenant_id == tenant_id, JarvisReadback.business_id == business_id,
        JarvisReadback.status == "used",
        JarvisReadback.used_at >= datetime.now(UTC) - timedelta(days=2)))
    refs = {uuid.UUID(i["run_id"]): i["ref"] for r in rows for i in r if i.get("run_id")}
    if not refs:
        return set()
    return {refs[x] for x in db.scalars(select(WorkflowRun.id).where(
        WorkflowRun.id.in_(refs), WorkflowRun.status.in_(("queued", "running",
                                                          "waiting_approval"))))}


def ready(boxes: list[dict]) -> list[dict]:
    return [b for b in boxes if b["state"] == "ready" and not b["held"]]


def fingerprint(boxes: list[dict]) -> str:
    raw = json.dumps([[b["key"], b["day_cents"], b["items"]] for b in ready(boxes)],
                     sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


# --- reading it back --------------------------------------------------------------------------

def spoken(name: str, boxes: list[dict], problem: str | None) -> str:
    go = ready(boxes)
    held = [b["name"] for b in boxes if b["held"] and b["state"] in ("ready", "blocked")]
    off = [b["name"] for b in boxes if b["state"] == "blocked" and not b["held"]]
    if not go:
        why = f" {_and(held)} {'is' if len(held) == 1 else 'are'} on hold." if held else ""
        why += f" {_and(off)} {'needs' if len(off) == 1 else 'need'} something first." if off \
            else ""
        return f"Nothing is ready to go out for {name}.{why}"
    parts = [f"For {name}: {_and([b['say'] for b in go])}."]
    if held:
        parts.append(f"{_and(held)} {'stays' if len(held) == 1 else 'stay'} on hold.")
    if off:
        parts.append(f"{_and(off)} {'needs' if len(off) == 1 else 'need'} something first, so "
                     f"{'it stays' if len(off) == 1 else 'they stay'} here.")
    if any(b["max_cents"] for b in go):
        parts.append(f"{problem} Hold the ads to send the rest." if problem else
                     "Say okay and your phrase.")
    else:
        parts.append("Say okay and it goes.")
    return " ".join(parts)


def _and(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + f" and {xs[-1]}"


def _changed_emails(db: Session, boxes: list[dict]) -> None:
    """Look at a lined-up campaign in Instantly right before reading it out."""
    from .connectors import instantly as I

    for b in boxes:
        if b["kind"] != "email" or b["state"] != "ready" or b["held"]:
            continue
        r = db.get(JarvisEmail, uuid.UUID(b["items"][0]["ref"]))
        try:
            now = I.backend().look(r.campaign_id)
        except Exception as e:  # noqa: BLE001 - said out loud, and the box waits
            b.update(state="blocked", items=[], line=f"{r.name}: Instantly didn't answer "
                     f"({type(e).__name__}).")
            continue
        if now["seen"] != r.seen:
            b.update(state="blocked", items=[], line=f"{r.name} changed in Instantly since you "
                     "lined it up. Line it up again.")


def read_back(db: Session, tenant_id, user_id, business_id, name: str) -> tuple[list, dict]:
    """The boxes, and what Jarvis says about them. Opens the one okay that counts next."""
    stop_open(db, tenant_id, user_id)
    boxes = line(db, tenant_id, business_id)
    _changed_emails(db, boxes)
    go = ready(boxes)
    day, top = sum(b["day_cents"] for b in go), sum(b["max_cents"] for b in go)
    problem = None
    if top:
        wait = S.locked(S.row(db, tenant_id))
        problem = f"Spending is locked for another {wait}." if wait else \
            S.over(db, tenant_id, day, top)
    if db.scalar(select(Tenant.stopped_at).where(Tenant.id == tenant_id)) is not None:
        return boxes, {"id": None, "answer": "Global Stop is on, so nothing can go out."}
    text = spoken(name, boxes, problem)
    if not go or problem:
        return boxes, {"id": None, "answer": text}
    secs = len(text) // LETTERS_PER_S + OKAY_S
    r = JarvisReadback(tenant_id=tenant_id, business_id=business_id, user_id=user_id,
                       items=[{**i, "box": b["key"], "box_name": b["name"]} for b in go
                              for i in b["items"]],
                       seen=fingerprint(boxes), spoken=text, day_cents=day, max_cents=top,
                       status="open", results=[],
                       expires_at=datetime.now(UTC) + timedelta(seconds=secs))
    db.add(r)
    db.flush()
    return boxes, {"id": str(r.id), "answer": text, "seconds": secs, "after_s": OKAY_S,
                   "needs_phrase": bool(top)}


def stop_open(db: Session, tenant_id, user_id) -> int:
    return db.execute(update(JarvisReadback).where(
        JarvisReadback.tenant_id == tenant_id, JarvisReadback.user_id == user_id,
        JarvisReadback.status == "open").values(status="stopped")).rowcount


def open_one(db: Session, tenant_id, user_id, business_id, rid) -> JarvisReadback | None:
    """The reading this okay answers: same person, same company, still in time."""
    if not rid:
        return None
    r = db.scalar(select(JarvisReadback).where(
        JarvisReadback.id == rid, JarvisReadback.tenant_id == tenant_id,
        JarvisReadback.user_id == user_id, JarvisReadback.business_id == business_id,
        JarvisReadback.status == "open").with_for_update()
        .execution_options(populate_existing=True))
    return r if r is not None and r.expires_at > datetime.now(UTC) else None


# --- holding a box ----------------------------------------------------------------------------

_HOLD = re.compile(r"^(?:(?:ok|okay|wait|no|jarvis|please|but|actually) )*(?:hold|skip|pause|"
                   r"stop|leave out|don't send|dont send|not|kill)(?: off)?(?: on)?\b(.*)$")
_LET = re.compile(r"^(?:(?:ok|okay|jarvis|please|now) )*(?:let go of|release|unhold|put back|"
                  r"bring back|take|include|add back|un hold)\b(.*?)(?: off hold| back in| back)?$")
_KIND = {"ad": r"\bads?\b|\badvertis", "email": r"\be ?mails?\b|\binstantly\b",
         "post": r"\bposts?\b|\bposting\b"}


def which(text: str, boxes: list[dict]) -> list[str]:
    """The boxes a few words mean. "the ads" is every ad box, "the TikTok ads" is one."""
    s = clean(text)
    if re.search(r"\b(?:everything|all of it|all of them|the lot)\b", s):
        return [b["key"] for b in boxes]
    kind = next((k for k, rx in _KIND.items() if re.search(rx, s)), None)
    named = [b for b in boxes if re.search(rf"\b(?:{_said(b)})\b", s)]
    if kind and named and any(b["kind"] == kind for b in named):
        return [b["key"] for b in named if b["kind"] == kind]
    if kind:
        return [b["key"] for b in boxes if b["kind"] == kind]
    return [b["key"] for b in named]


def _said(b: dict) -> str:
    k = b["key"].split("-", 1)[-1]
    return {"meta": "meta|facebook|instagram|face book", "tiktok": "tiktok|tik tok",
            "youtube_shorts": "youtube|you tube|shorts", "x": "x|twitter",
            "linkedin": "linkedin|linked in"}.get(k, k)


def hold_words(heard: str, boxes: list[dict]) -> tuple[str, list[str]] | None:
    """("hold" | "let_go", boxes), or None when the sentence is about neither."""
    s = clean(heard)
    for verb, rx in (("let_go", _LET), ("hold", _HOLD)):
        m = rx.match(s)
        if m:
            keys = which(m.group(1), boxes)
            if keys:
                return verb, keys
    return None


def hold(db: Session, tenant_id, user_id, business_id, keys: list[str]) -> None:
    from sqlalchemy.dialects.postgresql import insert

    for k in keys:
        db.execute(insert(JarvisHold).values(tenant_id=tenant_id, business_id=business_id,
                                             box=k, held_by=user_id).on_conflict_do_nothing())


def let_go(db: Session, tenant_id, business_id, keys: list[str]) -> None:
    db.execute(delete(JarvisHold).where(JarvisHold.tenant_id == tenant_id,
                                        JarvisHold.business_id == business_id,
                                        JarvisHold.box.in_(keys)))


# --- what happened after an okay ----------------------------------------------------------------

def outcomes(db: Session, tenant_id, business_id) -> list[dict]:
    """The last okay today, item by item, from the real runs. "Sent" is only ever the
    platform's own yes."""
    r = db.scalar(select(JarvisReadback).where(
        JarvisReadback.tenant_id == tenant_id, JarvisReadback.business_id == business_id,
        JarvisReadback.status == "used",
        JarvisReadback.used_at >= datetime.now(UTC) - timedelta(hours=18))
        .order_by(JarvisReadback.used_at.desc()).limit(1))
    out = []
    for i in (r.results if r else []):
        run = db.get(WorkflowRun, uuid.UUID(i["run_id"])) if i.get("run_id") else None
        why = i.get("why")
        if run is None:
            state = "stopped"
        else:
            state = {"queued": "going", "running": "going", "waiting_approval": "waiting",
                     "succeeded": "out"}.get(run.status, "stopped")
            if state == "stopped":
                why = db.scalar(select(Task.error).where(Task.run_id == run.id,
                                                         Task.error.is_not(None)).limit(1))
        out.append({"box": i["box"], "box_name": i["box_name"], "title": i["title"],
                    "state": state, "why": why,
                    "words": {"going": "Going out now", "out": "Out", "waiting":
                              "Waiting on your yes in Approvals", "stopped": "Didn't go"}[state],
                    "at": r.used_at.isoformat()})
    return out


def with_outcomes(boxes: list[dict], went: list[dict]) -> list[dict]:
    """The line keeps showing what today's okay set off: a box stays where it was and says how
    it went, unless something new is waiting in it."""
    out = [dict(b) for b in boxes]
    by = {b["key"]: b for b in out}
    for o in went:
        text = o["title"] if not o["why"] else f"{o['title']}: {o['why']}"
        b = by.get(o["box"])
        if b is None:
            kind = o["box"].split("-", 1)[0]
            b = {"key": o["box"], "name": o["box_name"], "kind": {"ads": "ad"}.get(kind, kind),
                 "held": False, "max_cents": 0, "items": []}
            at = next((n for n, x in enumerate(out) if x["kind"] == "ad"), len(out))
            out.insert(at, b)
            by[o["box"]] = b
        elif b["state"] not in ("going", "empty"):
            continue
        b.update(state=o["state"], line=text.rstrip(".") + ".")
    return out

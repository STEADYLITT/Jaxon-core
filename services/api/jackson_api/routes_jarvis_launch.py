"""ADR-263: the launch line's API. Owner only.

POST /jarvis/launch/{company}/heard is the one door for speech while the line is open. It
answers with what happened and never keeps the words, because the private phrase may be in
them. An okay fires only what the open reading listed; see jarvis_launch.py for the rules.
"""

import logging
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import jarvis_board as B
from . import jarvis_launch as L
from . import jarvis_spend as S
from .db import bind_tenant
from .deps import DB, TenantMember
from .governance import audit
from .jarvis_words import clean, scrub
from .models import (
    AdCampaign,
    Approval,
    Business,
    ContentItem,
    JarvisEmail,
    JarvisGroup,
    JarvisReadback,
    JarvisSpend,
    Task,
)
from .routes_jarvis_board import owner
from .runs import CommandError, create_run

router = APIRouter(tags=["jarvis"])
log = logging.getLogger(__name__)
_STOP = {"no", "stop", "cancel", "wait", "never mind", "nevermind", "not yet", "don't",
         "dont send it", "don't send it", "no no", "hold on", "hold it", "no stop", "stop it"}
_AGAIN = {"read it back", "read it again", "say it again", "read it", "again", "repeat that",
          "what's going out", "whats going out", "read it out", "one more time"}


def _company(db, tenant_id, key: str) -> tuple[JarvisGroup, Business]:
    B.ensure_groups(db, tenant_id)
    g = db.scalar(select(JarvisGroup).where(
        JarvisGroup.tenant_id == tenant_id, JarvisGroup.key == key,
        JarvisGroup.kind == "company", JarvisGroup.archived_at.is_(None)))
    b = db.get(Business, g.business_id) if g is not None and g.business_id else None
    if g is None:
        raise HTTPException(404, f"no company '{key}'")
    if b is None:
        raise HTTPException(409, f"{g.name} isn't one of Jackson's companies yet, so nothing "
                                 "can go out for it")
    return g, b


def _out(db, tenant_id, g, b, boxes, film: bool, **kw) -> dict:
    hide = B.names(db, tenant_id) if film else ()

    def s(t):
        return scrub(t, hide) if film and t else t

    went = L.outcomes(db, tenant_id, b.id)
    return {"company": {"key": g.key, "name": s(g.name)},
            "boxes": [{"key": x["key"], "name": x["name"], "kind": x["kind"],
                       "state": "held" if x["held"] and x["state"] in ("ready", "blocked", "empty")
                       else x["state"], "line": s(x["line"]), "held": x["held"],
                       "spends": bool(x["max_cents"]), "running": bool(x.get("live"))}
                      for x in L.with_outcomes(boxes, went)],
            "went": [{**o, "title": s(o["title"]), "why": s(o["why"])} for o in went],
            **{k: s(v) if k == "answer" else v for k, v in kw.items()}}


@router.get("/tenants/{tenant_id}/jarvis/launch/{key}")
def look(tenant_id: uuid.UUID, key: str, m: TenantMember, db: DB, film: bool = False) -> dict:
    """The boxes as they are now. Reads nothing out and opens no okay."""
    owner(m)
    g, b = _company(db, tenant_id, key)
    out = _out(db, tenant_id, g, b, L.line(db, tenant_id, b.id), film)
    db.commit()
    return out


class ReadIn(BaseModel):
    film: bool = False


def _read(db, m, g, b, film: bool, before: str = "") -> dict:
    boxes, r = L.read_back(db, m.tenant_id, m.user_id, b.id, g.name)
    r["answer"] = f"{before} {r['answer']}".strip()
    out = _out(db, m.tenant_id, g, b, boxes, film, kind="reading", answer=r.pop("answer"),
               reading=r if r["id"] else None)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/jarvis/launch/{key}/read")
def read(tenant_id: uuid.UUID, key: str, body: ReadIn, m: TenantMember, db: DB) -> dict:
    """Read the line out. Only an okay after this, on this screen, sets it off."""
    owner(m)
    g, b = _company(db, tenant_id, key)
    return _read(db, m, g, b, body.film)


class HeardIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    reading: uuid.UUID | None = None
    film: bool = False


@router.post("/tenants/{tenant_id}/jarvis/launch/{key}/heard")
def heard(tenant_id: uuid.UUID, key: str, body: HeardIn, m: TenantMember, db: DB) -> dict:
    owner(m)
    g, b = _company(db, tenant_id, key)
    said = clean(body.text)

    def answer(text: str, kind: str = "waiting", **kw) -> dict:
        out = _out(db, tenant_id, g, b, L.line(db, tenant_id, b.id), body.film, kind=kind,
                   answer=text, **kw)
        db.commit()
        return out

    if said in _STOP:
        n = L.stop_open(db, tenant_id, m.user_id)
        return answer("Okay, nothing went out." if n else "Nothing is waiting to go.", "stopped")
    if said in _AGAIN:
        return _read(db, m, g, b, body.film)
    move = L.hold_words(body.text, L.line(db, tenant_id, b.id))
    if move:
        return _hold(db, m, g, b, *move, body.film)
    yes, rest = S.after_okay(body.text)
    r = L.open_one(db, tenant_id, m.user_id, b.id, body.reading)
    spend = S.row(db, tenant_id)
    if r is None:
        if yes and not rest or S.holds_phrase(spend, body.text):
            # an okay with nothing read out just before it never fires: read it first
            return _read(db, m, g, b, body.film, "Let me read it back first.")
        out = answer("", "other")  # not about the line: the page sends it to /jarvis/say
        return out
    if r.max_cents:
        if not rest:
            return answer("I need your phrase too, because this spends money." if yes else
                          "Still waiting for your okay.")
        near = spend and abs(len(rest.split()) - spend.phrase_words) <= 1
        if not S.same(spend, rest) and not (yes and near):
            return answer("Still waiting for your okay.")  # room noise costs no tries
        wrong = S.check(db, tenant_id, rest)
        if wrong:
            if S.locked(S.row(db, tenant_id)):
                L.stop_open(db, tenant_id, m.user_id)
            audit(db, tenant_id, m.user_id, "jarvis.phrase_refused", "JarvisReadback", r.id)
            return answer(f"{wrong} Nothing went out.")
    elif not yes or rest:
        return answer("Still waiting for your okay.")
    boxes = L.line(db, tenant_id, b.id)
    if L.fingerprint(boxes) != r.seen:
        return _read(db, m, g, b, body.film, "Something changed since I read it, so nothing "
                                             "went out.")
    if r.max_cents:
        over = S.over(db, tenant_id, r.day_cents, r.max_cents)
        if over:
            L.stop_open(db, tenant_id, m.user_id)
            return answer(f"{over} Nothing went out.", "stopped")
    r.status, r.used_at = "used", datetime.now(UTC)
    audit(db, tenant_id, m.user_id, "jarvis.okayed", "JarvisReadback", r.id,
          items=len(r.items), day_cents=r.day_cents, max_cents=r.max_cents)
    rid, items = r.id, list(r.items)
    db.commit()  # the okay is spent before anything starts, so it can never count twice
    results = []
    for i in items:
        bind_tenant(db, tenant_id)
        run_id, why = _fire(db, m, b, i)
        results.append({"box": i["box"], "box_name": i["box_name"], "title": i["title"],
                        "ref": i["ref"], "run_id": run_id, "why": why})
        bind_tenant(db, tenant_id)
        db.get(JarvisReadback, rid).results = list(results)
        db.commit()
    bind_tenant(db, tenant_id)
    return answer(_said(results), "went")


class HoldIn(BaseModel):
    box: str = Field(max_length=40)
    on: bool
    film: bool = False


@router.post("/tenants/{tenant_id}/jarvis/launch/{key}/hold")
def hold(tenant_id: uuid.UUID, key: str, body: HoldIn, m: TenantMember, db: DB) -> dict:
    """The button on a box: hold it, or let it go. Same as saying it."""
    owner(m)
    g, b = _company(db, tenant_id, key)
    if body.box not in {x["key"] for x in L.line(db, tenant_id, b.id)}:
        raise HTTPException(404, "that box isn't on the line")
    return _hold(db, m, g, b, "hold" if body.on else "let_go", [body.box], body.film)


def _said(results: list[dict]) -> str:
    ok = [r["box_name"] for r in results if r["run_id"]]
    bad = [r for r in results if not r["run_id"]]
    parts = [f"Going out now: {L._and(ok)}."] if ok else []
    parts += [f"{r['box_name']} didn't start: {(r['why'] or 'no reason given').rstrip('.')}."
              for r in bad]
    return " ".join(parts) or "Nothing went out."


def _fire(db, m, b: Business, i: dict) -> tuple[str | None, str | None]:
    """Start one item through the same door as its button. (run id, why it didn't start)."""
    try:
        if i["kind"] == "post":
            return _fire_post(db, m, i), None
        if i["kind"] == "ad":
            return _fire_ad(db, m, i), None
        return _fire_email(db, m, b, i), None
    except HTTPException as e:
        db.rollback()
        d = e.detail
        return None, str(d.get("message") if isinstance(d, dict) else d)[:300]
    except CommandError as e:
        db.rollback()
        return None, e.message[:300]
    except Exception:  # noqa: BLE001 - one box failing never stops the others
        db.rollback()
        log.exception("launch line: %s %s didn't start", i["kind"], i["ref"])
        return None, "something broke on Jackson's side"


def _fire_post(db, m, i: dict) -> str:
    from .routes_content import PostIn, post_now

    c = db.get(ContentItem, uuid.UUID(i["ref"]))
    return post_now(m.tenant_id, c.id, PostIn(), m, db)["run_id"]


def _fire_ad(db, m, i: dict) -> str:
    from .routes_ads import ActivateIn, activate

    c = db.get(AdCampaign, uuid.UUID(i["ref"]))
    return activate(m.tenant_id, c.id, ActivateIn(
        launch_id=uuid.UUID(i["launch_id"]), idempotency_key=f"okay-{uuid.uuid4().hex}"),
        m, db)["run_id"]


def _fire_email(db, m, b: Business, i: dict) -> str:
    """The okay is recorded as the outbound approval for exactly this campaign, these words."""
    from sqlalchemy import func

    from .jarvis_email import start_action

    r = db.get(JarvisEmail, uuid.UUID(i["ref"]))
    run, _ = create_run(db, m.tenant_id, m.user_id, {
        "type": "EXECUTE", "objective": f"Start email campaign: {r.name}"[:300],
        "idempotency_key": f"instantly-start-{uuid.uuid4().hex}", "business_id": b.id},
        first_task={"kind": "instantly_start", "title": "Start the Instantly campaign",
                    "tool_scope": [], "input": {"jarvis_email_id": str(r.id),
                                                "seen": i["seen"]}})
    task = db.scalar(select(Task).where(Task.run_id == run.id))
    act = start_action(r.id, i["seen"])
    db.add(Approval(tenant_id=m.tenant_id, run_id=run.id, task_id=task.id,
                    category=act.category.value, description=act.description, amount_cents=0,
                    fingerprint=act.fingerprint(task.id), status="approved",
                    reason="Steady said okay right after Jarvis read it back",
                    decided_by=m.user_id, decided_at=func.now(),
                    decision_note="spoken okay on the signed-in screen"))
    audit(db, m.tenant_id, m.user_id, "jarvis.email_okayed", "JarvisEmail", r.id,
          people=r.people)
    out = str(run.id)
    db.commit()
    return out


def _hold(db, m, g, b, verb: str, keys: list[str], film: bool) -> dict:
    boxes = {x["key"]: x for x in L.line(db, m.tenant_id, b.id)}
    names = L._and([boxes[k]["name"] for k in keys])
    many = len(keys) > 1
    if verb == "let_go":
        L.let_go(db, m.tenant_id, b.id, keys)
        audit(db, m.tenant_id, m.user_id, "jarvis.let_go", "Business", b.id, boxes=keys)
        return _read(db, m, g, b, film, f"{names} {'are' if many else 'is'} back on the line.")
    L.hold(db, m.tenant_id, m.user_id, b.id, keys)
    audit(db, m.tenant_id, m.user_id, "jarvis.held", "Business", b.id, boxes=keys)
    db.commit()
    bind_tenant(db, m.tenant_id)
    n = _pause(db, m, b, [boxes[k] for k in keys])
    bind_tenant(db, m.tenant_id)
    before = f"Holding {names}."
    if n:
        before += f" I'm pausing what's already running there, {n} in all."
    return _read(db, m, g, b, film, before)


def _pause(db, m, b: Business, boxes: list[dict]) -> int:
    """Stop what's already running in a held box: a stop needs no okay."""
    n = 0
    for x in boxes:
        kind, field = (("ad_pause", "ad_campaign_id") if x["kind"] == "ad" else
                       ("instantly_pause", "jarvis_email_id"))
        for ref in x.get("live") or []:
            try:
                create_run(db, m.tenant_id, m.user_id, {
                    "type": "BUILD", "objective": f"Pause {x['name']}",
                    "idempotency_key": f"hold-{uuid.uuid4().hex}", "business_id": b.id},
                    first_task={"kind": kind, "title": f"Pause {x['name']}", "tool_scope": [],
                                "input": {field: ref}})
                db.commit()
                n += 1
            except CommandError as e:
                db.rollback()
                log.warning("couldn't queue a pause for %s: %s", x["key"], e.message)
            bind_tenant(db, m.tenant_id)
    return n


# --- lining up an email campaign ------------------------------------------------------------------

@router.get("/tenants/{tenant_id}/jarvis/launch/{key}/emails")
def emails(tenant_id: uuid.UUID, key: str, m: TenantMember, db: DB) -> dict:
    """Instantly campaigns that haven't been started, to pick one from."""
    owner(m)
    _company(db, tenant_id, key)
    db.commit()
    return {"campaigns": _instantly(lambda i: i.list())}


def _instantly(ask):
    from .connectors import instantly as I
    from .worker_errors import NonRetryableError

    try:
        return ask(I.backend())
    except NonRetryableError as e:
        raise HTTPException(409, str(e)) from None
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Instantly didn't answer ({type(e).__name__})") from None


class LineUpIn(BaseModel):
    campaign_id: uuid.UUID


@router.post("/tenants/{tenant_id}/jarvis/launch/{key}/emails", status_code=201)
def line_up(tenant_id: uuid.UUID, key: str, body: LineUpIn, m: TenantMember, db: DB) -> dict:
    """Put one Instantly campaign in this company's email box. Starts nothing."""
    from .connectors.claims import check_claims

    owner(m)
    g, b = _company(db, tenant_id, key)
    c = _instantly(lambda i: i.look(str(body.campaign_id)))
    if c["status"] not in (0, 2):
        raise HTTPException(409, "that campaign is already running or finished in Instantly")
    if not c["words"] or not c["people"] or not c["senders"]:
        need = [w for w, ok in (("an email", c["words"]), ("people", c["people"]),
                                ("a sending address", c["senders"])) if not ok]
        raise HTTPException(409, f"that campaign still needs {L._and(need)} in Instantly")
    bad = check_claims("\n".join(f"{w['subject']}\n{w['body']}" for w in c["words"]))
    if bad:
        raise HTTPException(409, "the emails fail the claims check: " + "; ".join(bad)[:300])
    r = db.scalar(select(JarvisEmail).where(JarvisEmail.tenant_id == tenant_id,
                                            JarvisEmail.campaign_id == c["id"]))
    if r is None:
        r = JarvisEmail(tenant_id=tenant_id, campaign_id=c["id"])
        db.add(r)
    r.business_id, r.name, r.people = b.id, c["name"][:200], c["people"]
    r.daily_limit, r.words, r.seen = c["daily_limit"], c["words"], c["seen"]
    r.status, r.added_by = "ready", m.user_id
    db.flush()
    audit(db, tenant_id, m.user_id, "jarvis.email_lined_up", "JarvisEmail", r.id,
          people=r.people)
    out = _out(db, tenant_id, g, b, L.line(db, tenant_id, b.id), False,
               answer=f"{r.name} is lined up for {g.name}, not started.",
               emails=r.words)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/jarvis/launch/{key}/emails/remove")
def take_off(tenant_id: uuid.UUID, key: str, m: TenantMember, db: DB) -> dict:
    """Take the lined-up campaign off this company's line. Instantly keeps it as it is."""
    owner(m)
    g, b = _company(db, tenant_id, key)
    rows = db.scalars(select(JarvisEmail).where(
        JarvisEmail.tenant_id == tenant_id, JarvisEmail.business_id == b.id,
        JarvisEmail.status == "ready").order_by(JarvisEmail.created_at)).all()
    if rows:
        rows[0].status = "removed"
        db.flush()
    out = _out(db, tenant_id, g, b, L.line(db, tenant_id, b.id), False,
               answer="Taken off the line." if rows else "Nothing was lined up.")
    db.commit()
    return out


# --- the spending limits --------------------------------------------------------------------------

@router.get("/tenants/{tenant_id}/jarvis/spend")
def get_spend(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    owner(m)
    return S.view(db, tenant_id)


class SpendIn(BaseModel):
    day_cents: int | None = Field(default=None, ge=0, le=10_000_000)
    total_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    phrase: str | None = Field(default=None, max_length=100)
    old_phrase: str | None = Field(default=None, max_length=100)


@router.post("/tenants/{tenant_id}/jarvis/spend")
def put_spend(tenant_id: uuid.UUID, body: SpendIn, m: TenantMember, db: DB) -> dict:
    """Set the limits and the phrase. Lowering a limit is always free. Raising one, or a new
    phrase, needs the current phrase once there is one."""
    owner(m)
    s = S.row(db, tenant_id, lock=True)
    if s is None:
        s = JarvisSpend(tenant_id=tenant_id, day_cents=0, total_cents=0)
        db.add(s)
        db.flush()
    day = s.day_cents if body.day_cents is None else body.day_cents
    total = s.total_cents if body.total_cents is None else body.total_cents
    if total < day:
        raise HTTPException(422, "the total limit can't be below the daily limit")
    if s.phrase_hash and (day > s.day_cents or total > s.total_cents):
        wrong = S.check(db, tenant_id, body.old_phrase or "")
        if wrong:
            db.commit()  # the wrong try is kept
            raise HTTPException(403, f"{wrong} Raising a limit needs your current phrase.")
    s.day_cents, s.total_cents, s.updated_by = day, total, m.user_id
    waits = False
    if body.phrase:
        bad = S.bad_phrase(body.phrase)
        if bad:
            raise HTTPException(422, f"Pick another phrase: {bad}.")
        waits = S.set_phrase(s, body.phrase, body.old_phrase)
    L.stop_open(db, tenant_id, m.user_id)
    audit(db, tenant_id, m.user_id, "jarvis.spend_rules", "Tenant", tenant_id, day_cents=day,
          total_cents=total, phrase_changed=bool(body.phrase))
    db.flush()
    out = {**S.view(db, tenant_id), "answer": "Saved. You changed the phrase without the old "
           "one, so spending by voice waits 24 hours." if waits else "Saved."}
    db.commit()
    return out

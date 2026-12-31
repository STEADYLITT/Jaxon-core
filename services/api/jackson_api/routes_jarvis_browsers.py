"""ADR-265: the browsers screen (owner) and the helper's own door (its link key).

The /helper routes carry no Clerk sign-in: the link code or key is the credential, it names
one workspace, only its hash is stored, and all it can do is say how the windows are doing and
hear what they should do. Nothing there reads Jackson's data or approves anything."""

import logging
import os
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import jarvis_browsers as W
from .db import bind_tenant
from .deps import DB, TenantMember
from .governance import audit
from .models import JarvisDevice
from .routes_jarvis_board import owner

router = APIRouter(tags=["jarvis"])
log = logging.getLogger(__name__)


@router.get("/tenants/{tenant_id}/jarvis/browsers")
def see(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    owner(m)
    out = W.view(db, tenant_id)
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/jarvis/browsers/link", status_code=201)
def new_link(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    owner(m)
    code = W.new_code(db, tenant_id, m.user_id)
    audit(db, tenant_id, m.user_id, "jarvis.computer_code", "JarvisDevice", None)
    db.commit()
    return {"code": code, "minutes": int(W.CODE_FOR.total_seconds() // 60)}


@router.post("/tenants/{tenant_id}/jarvis/browsers/unlink")
def cut_link(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    owner(m)
    W.stop(db, tenant_id)
    n = W.unlink(db, tenant_id)
    audit(db, tenant_id, m.user_id, "jarvis.computer_unlinked", "JarvisDevice", None, removed=n)
    out = {**W.view(db, tenant_id), "answer": "That computer can't open browsers any more."}
    db.commit()
    return out


class WindowIn(BaseModel):
    n: int = Field(ge=1, le=W.WINDOWS)
    name: str = Field(default="", max_length=40)
    url: str = Field(default="", max_length=500)
    goal: str = Field(default="", max_length=500)
    steps: list[dict] | None = Field(default=None, min_length=1, max_length=60)
    repeat: bool | None = None


class SetIn(BaseModel):
    sites: list[str] | None = Field(default=None, max_length=60)
    windows: list[WindowIn] | None = Field(default=None, max_length=W.WINDOWS)
    record: bool | None = None
    tv: int | None = Field(default=None, ge=-1, le=7)  # -1: work it out


@router.post("/tenants/{tenant_id}/jarvis/browsers")
def set_up(tenant_id: uuid.UUID, body: SetIn, m: TenantMember, db: DB) -> dict:
    owner(m)
    r = W.row(db, tenant_id)
    if r.show_id is not None:
        raise HTTPException(409, "stop the browsers first, then change them")
    try:
        if body.sites is not None:
            r.sites = sorted({W.site(s) for s in body.sites if s.strip()})
        if body.windows is not None:
            have = {w["n"]: w for w in r.windows}
            for w in body.windows:
                raw = {k: v for k, v in w.model_dump().items() if v is not None}
                if have.get(w.n, {}).get("own") and not w.steps and not w.url:
                    continue  # its own saved steps stay unless something replaces them
                have[w.n] = W.window(w.n, raw, r.sites)
            r.windows = [have[n] for n in sorted(have) if have[n]]
        for w in r.windows:  # a site taken off the list takes its windows with it
            for s in w["steps"]:
                W.step(s, r.sites)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, f"{e}.") from None
    if body.record is not None:
        r.record = body.record
    if body.tv is not None:
        r.tv = None if body.tv < 0 else body.tv
    r.updated_by = m.user_id
    audit(db, tenant_id, m.user_id, "jarvis.browsers_set", "JarvisBrowsers", None,
          windows=len(r.windows), sites=len(r.sites))
    db.flush()
    out = {**W.view(db, tenant_id), "answer": "Saved."}
    db.commit()
    return out


class MoveIn(BaseModel):
    action: Literal["go", "stop"]
    record: bool | None = None


def move(db, m, action: str, record: bool | None = None) -> dict:
    if action == "go":
        ok, answer = W.go(db, m.tenant_id, record)
    else:
        ok, answer = True, W.stop(db, m.tenant_id)
    if ok:
        audit(db, m.tenant_id, m.user_id, f"jarvis.browsers_{action}", "JarvisBrowsers", None)
    db.flush()
    return {**W.view(db, m.tenant_id), "answer": answer, "ok": ok}


@router.post("/tenants/{tenant_id}/jarvis/browsers/move")
def go_or_stop(tenant_id: uuid.UUID, body: MoveIn, m: TenantMember, db: DB) -> dict:
    owner(m)
    out = move(db, m, body.action, body.record)
    db.commit()
    return out


class SignInIn(BaseModel):
    n: int = Field(ge=1, le=W.WINDOWS)
    url: str = Field(default="", max_length=500)  # empty: done


@router.post("/tenants/{tenant_id}/jarvis/browsers/signin")
def sign_in(tenant_id: uuid.UUID, body: SignInIn, m: TenantMember, db: DB) -> dict:
    """Open one window, uncovered and never recorded, for Steady to sign in himself."""
    owner(m)
    r = W.row(db, tenant_id)
    if not body.url:
        r.signin, answer = None, "Closed that window. It stays signed in for next time."
    else:
        url = body.url if "//" in body.url else f"https://{body.url}"
        if r.show_id is not None:
            raise HTTPException(409, "stop the browsers first, then sign in")
        if not W.on_list(url, r.sites):
            raise HTTPException(422, "put that site on the safe on camera list first")
        if not W.online(W.device(db, tenant_id)):
            raise HTTPException(409, "your computer isn't answering")
        r.signin = {"n": body.n, "url": url, "id": uuid.uuid4().hex}
        answer = f"Window {body.n} is opening. Sign in there yourself, then press done."
    db.flush()
    out = {**W.view(db, tenant_id), "answer": answer}
    db.commit()
    return out


# --- the helper's door ----------------------------------------------------------------------------

def helper(db: DB, authorization: Annotated[str | None, Header()] = None) -> JarvisDevice:
    token = (authorization or "").removeprefix("Bearer ").strip()
    who = W.split(token)
    if who:
        bind_tenant(db, who[0])
        d = W.device_for(db, *who)
        if d is not None:
            return d
    raise HTTPException(401, "this computer isn't linked")


Helper = Annotated[JarvisDevice, Depends(helper)]


class LinkIn(BaseModel):
    code: str = Field(min_length=20, max_length=120)
    name: str = Field(default="computer", max_length=60)


@router.post("/helper/pair")
def pair(body: LinkIn, db: DB) -> dict:
    who = W.split(body.code.strip())
    got = None
    if who:
        bind_tenant(db, who[0])
        got = W.link(db, who[0], who[1], body.name)
    if got is None:
        raise HTTPException(401, "that code is wrong, used or too old: make a new one")
    d, key = got
    audit(db, d.tenant_id, d.user_id, "jarvis.computer_linked", "JarvisDevice", d.id,
          name=d.name)
    db.commit()
    return {"key": key}


class SyncIn(BaseModel):
    version: str = Field(default="", max_length=20)
    screens: list[dict] = Field(default_factory=list, max_length=16)
    tv: int | None = None
    can_record: bool = False
    state: dict = Field(default_factory=dict)


@router.post("/helper/sync")
def sync(body: SyncIn, d: Helper, db: DB) -> dict:
    try:
        out = W.sync(db, d, body.model_dump())
    except (TypeError, ValueError, AttributeError):
        db.rollback()
        raise HTTPException(422, "that doesn't look like the helper") from None
    db.commit()
    return out


@router.post("/helper/signed-in")
def signed_in(d: Helper, db: DB) -> dict:
    W.row(db, d.tenant_id).signin = None
    db.commit()
    return {}


class NextIn(BaseModel):
    show: str = Field(max_length=40)
    n: int = Field(ge=1, le=W.WINDOWS)
    goal: str = Field(max_length=500)
    page: dict = Field(default_factory=dict)
    done: list[str] = Field(default_factory=list, max_length=20)


def _limit() -> int:
    try:
        return max(0, int(os.environ.get("JARVIS_DAILY_STEPS", "300")))
    except ValueError:
        return 300


@router.post("/helper/next")
def next_step(body: NextIn, d: Helper, db: DB) -> dict:
    """The next step for one window, from Claude. The goal has to be the one saved for that
    window, so the key can't be used to put other words to the model."""
    from .models import AuditEvent
    from .models_ai.base import ModelRequest
    from .routes_jarvis import budget_used, make_router

    r = W.row(db, d.tenant_id)
    w = next((x for x in r.windows if x["n"] == body.n), None)
    if not r.show_id or str(r.show_id) != body.show or not w or not any(
            s["do"] == "look" and s["text"] == body.goal for s in w["steps"]):
        raise HTTPException(409, "that window isn't running")
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    n = int(db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.tenant_id == d.tenant_id, AuditEvent.action == "jarvis.browsed",
        AuditEvent.created_at >= today)) or 0)
    if n >= _limit():
        return {"why_not": "Today's limit for steps I pick is used up"}
    if budget_used(db, d.tenant_id):
        return {"why_not": "This month's AI budget is used up"}
    route = make_router().select("fast")
    if route.provider.name == "mock":
        return {"why_not": "My thinking model isn't connected"}
    tenant_id, user_id = d.tenant_id, d.user_id
    try:
        resp = route.provider.complete(ModelRequest(
            system=W.PICK_SYSTEM, user=W.pick_prompt(body.goal, body.page, body.done),
            max_tokens=2000, effort=route.effort), route.model)
    except Exception as e:  # noqa: BLE001 - the window just stops looking
        log.warning("helper: model call failed: %s", type(e).__name__)
        return {"why_not": "My thinking model didn't answer just now"}
    out = W.read_pick(resp.text or "")
    audit(db, tenant_id, user_id, "jarvis.browsed", "jarvis", None, model=resp.model,
          step=out["do"], input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
          usd=round(resp.cost_usd_micros / 1e6, 6))
    db.commit()
    return out

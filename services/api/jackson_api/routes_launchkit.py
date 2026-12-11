"""Idea to Launch routes (ADR-215). Owner acts; members read. Nothing here posts, sends,
charges or publishes: checks are read-only and approval starts a Preview-gated Launch."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import idea_launch as K
from .deps import DB, TenantMember, TenantWriter
from .flip import Refused

router = APIRouter(prefix="/tenants/{tenant_id}/app/kits", tags=["idea-to-launch"])


def _owner(w):
    if w.role != "owner":
        raise HTTPException(403, "only Steady (the owner) can do this")


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    except LookupError as e:
        raise HTTPException(404, str(e)) from None


class IdeaIn(BaseModel):
    idea: str = Field(min_length=1, max_length=K.MAX_IDEA)


class DoneIn(BaseModel):
    value: str | None = Field(default=None, max_length=300)


class ApproveIn(BaseModel):
    daily_cap_usd: float = Field(gt=0, le=10_000)
    monthly_cap_usd: float = Field(gt=0, le=100_000)


@router.get("")
def list_kits(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return {"kits": K.summary(db, tenant_id)}


@router.post("", status_code=201)
def new_kit(tenant_id: uuid.UUID, body: IdeaIn, writer: TenantWriter, db: DB) -> dict:
    """Steady: 'Jackson, here's an idea, build it.' Jackson answers with plan + needs."""
    _owner(writer)
    out = _run(K.create, db, tenant_id, writer.user_id, body.idea)
    db.commit()
    return out


@router.post("/from-idea/{opp_id}", status_code=201)
def kit_from_idea(tenant_id: uuid.UUID, opp_id: uuid.UUID, writer: TenantWriter,
                  db: DB) -> dict:
    """'Jackson, find me an idea' → one of his sourced ideas → the same plan + needs."""
    _owner(writer)
    out = _run(K.from_idea, db, tenant_id, writer.user_id, opp_id)
    db.commit()
    return out


def _kit(db, tenant_id, kid):
    k = K.load(db, tenant_id, kid)
    if k is None:
        raise HTTPException(404, "no such launch plan")
    return k


@router.get("/{kid}")
def get_kit(tenant_id: uuid.UUID, kid: uuid.UUID, member: TenantMember, db: DB) -> dict:
    return K.view(db, tenant_id, _kit(db, tenant_id, str(kid)))


@router.post("/{kid}/needs/{key}/done")
def need_done(tenant_id: uuid.UUID, kid: uuid.UUID, key: str, body: DoneIn,
              writer: TenantWriter, db: DB) -> dict:
    """Steady says a row is done; Jackson checks it (read-only, spends nothing)."""
    _owner(writer)
    out = _run(K.mark_done, db, tenant_id, writer.user_id, str(kid), key[:64], body.value)
    db.commit()
    return out


@router.post("/{kid}/needs/{key}/recheck")
def need_recheck(tenant_id: uuid.UUID, kid: uuid.UUID, key: str, writer: TenantWriter,
                 db: DB) -> dict:
    _owner(writer)
    out = _run(K.recheck, db, tenant_id, writer.user_id, str(kid), key[:64])
    db.commit()
    return out


@router.post("/{kid}/needs/{key}/undo")
def need_undo(tenant_id: uuid.UUID, kid: uuid.UUID, key: str, writer: TenantWriter,
              db: DB) -> dict:
    _owner(writer)
    out = _run(K.undo, db, tenant_id, writer.user_id, str(kid), key[:64])
    db.commit()
    return out


@router.post("/{kid}/approve")
def approve_kit(tenant_id: uuid.UUID, kid: uuid.UUID, body: ApproveIn, writer: TenantWriter,
                db: DB) -> dict:
    """The one approval: only when every required row is Verified (409 otherwise)."""
    _owner(writer)
    k = _kit(db, tenant_id, str(kid))
    if k["status"] not in ("approved", "running") and not K.ready(k):
        left = [r["title"] for r in k["needs"] if r["required"] and r["status"] != "verified"]
        raise HTTPException(409, {"code": "not_ready", "message": "these required steps "
                                  "aren't Verified yet: " + "; ".join(left)})
    return _run(K.approve, db, tenant_id, writer, str(kid), body.daily_cap_usd,
                body.monthly_cap_usd)


@router.get("/{kid}/report")
def kit_report(tenant_id: uuid.UUID, kid: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """Weekly report: real numbers from the launch only."""
    return {"report": K.report(db, tenant_id, _kit(db, tenant_id, str(kid)))}


@router.get("/{kid}/activity")
def kit_activity(tenant_id: uuid.UUID, kid: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _kit(db, tenant_id, str(kid))
    return {"activity": K.activity(db, tenant_id, str(kid))}

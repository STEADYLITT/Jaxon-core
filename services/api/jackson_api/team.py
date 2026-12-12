"""ADR-224: give someone a login for one area (real estate) without sending them anything.

The owner makes a one-time link and hands it over himself. Whoever opens it, signs in and
accepts gets a `realestate` membership: the real estate desk and pipeline, nothing else.
Jackson never emails or texts the link. Only a hash of the code is kept; a link works once
and for 7 days; the owner can cancel a link or remove a login at any time.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from . import areas
from .db import bind_tenant
from .governance import audit
from .models import Membership, MemoryRecord, User

KEY = "team:invite:"
DAYS = 7


class Refused(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _clean(raw: dict) -> dict:
    name = " ".join(str(raw.get("name") or "").split())[:120]
    if len(name) < 2:
        raise Refused("name: who the login is for")
    email = str(raw.get("email") or "").strip()[:320] or None
    if email and ("@" not in email or " " in email):
        raise Refused("email: an email address, or leave it empty")
    area = raw.get("area") or areas.RE_ROLE
    if area not in areas.AREAS:
        raise Refused("area: " + ", ".join(areas.AREAS))
    return {"name": name, "email": email, "area": area}


def invite(db, tenant_id, user_id, raw: dict) -> dict:
    """A one-time join code. Returned once; only its hash is stored."""
    d = _clean(raw)
    code = secrets.token_urlsafe(24)
    exp = (_now() + timedelta(days=DAYS)).isoformat(timespec="seconds")
    rec = MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                       key=KEY + _hash(code), impact="low", source_type="owner",
                       access_scope="owner_only", created_by_user=user_id,
                       content=json.dumps({**d, "expires": exp}))
    db.add(rec)
    db.flush()
    audit(db, tenant_id, user_id, "team.invite_created", "MemoryRecord", rec.id,
          area=d["area"])
    return {"id": str(rec.id), "join": f"{tenant_id}.{code}", "expires": exp, **d,
            "area_label": areas.AREAS[d["area"]]}


def _open(db, tenant_id):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(KEY + "%"),
        MemoryRecord.status == "active")).all()


def team(db, tenant_id) -> dict:
    rows = db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                      .where(Membership.tenant_id == tenant_id,
                             Membership.status == "active")
                      .order_by(Membership.created_at)).all()
    now = _now().isoformat(timespec="seconds")
    links = []
    for r in _open(db, tenant_id):
        b = json.loads(r.content)
        if b["expires"] > now:
            links.append({"id": str(r.id), "name": b["name"], "email": b.get("email"),
                          "area": b["area"], "area_label": areas.AREAS.get(b["area"]),
                          "expires": b["expires"]})
    return {"members": [{"id": str(m.id), "name": u.display_name or u.email,
                         "email": u.email, "role": m.role, "area": areas.area_of(m.role),
                         "since": m.created_at.isoformat(timespec="seconds")}
                        for m, u in rows],
            "links": links, "areas": areas.AREAS,
            "rule": "Jackson never sends the link. You hand it to the person yourself. "
                    "It works once, for 7 days."}


def cancel(db, tenant_id, user_id, rec_id: uuid.UUID) -> None:
    r = db.get(MemoryRecord, rec_id)
    if r is None or r.tenant_id != tenant_id or not r.key.startswith(KEY) \
            or r.status != "active":
        raise LookupError("link")
    r.status = "rejected"
    audit(db, tenant_id, user_id, "team.invite_cancelled", "MemoryRecord", r.id)


def remove(db, tenant_id, user_id, membership_id: uuid.UUID) -> None:
    m = db.get(Membership, membership_id)
    if m is None or m.tenant_id != tenant_id or m.status != "active":
        raise LookupError("member")
    if m.role not in areas.AREAS:
        raise Refused("only area logins can be removed here")
    m.status = "inactive"
    audit(db, tenant_id, user_id, "team.member_removed", "Membership", m.id, role=m.role)


def join(db, claims: dict, raw: str) -> dict:
    """Turn a join code into a membership for the signed-in person. One use, 7 days."""
    tid_s, _, code = str(raw or "").strip().partition(".")
    try:
        tenant_id = uuid.UUID(tid_s)
    except ValueError:
        raise Refused("this link isn't complete: ask for a new one") from None
    if len(code) < 20:
        raise Refused("this link isn't complete: ask for a new one")
    bind_tenant(db, tenant_id)
    r = db.scalar(select(MemoryRecord).where(MemoryRecord.tenant_id == tenant_id,
                                             MemoryRecord.key == KEY + _hash(code)))
    if r is None or r.status != "active":
        raise Refused("this link was already used or cancelled: ask for a new one")
    b = json.loads(r.content)
    if b["expires"] <= _now().isoformat(timespec="seconds"):
        raise Refused("this link expired: ask for a new one")
    sub = str(claims.get("sub") or "")
    if not sub:
        raise Refused("sign in first")
    user = db.scalar(select(User).where(User.auth_subject == sub))
    if user is not None:
        m = db.scalar(select(Membership).where(Membership.tenant_id == tenant_id,
                                               Membership.user_id == user.id))
        if m is not None and m.status == "active":
            raise Refused("you already have a login for this workspace")
        if user.status != "active":
            raise Refused("this account is switched off")
    else:
        email = claims.get("email") if isinstance(claims.get("email"), str) else None
        user = User(auth_subject=sub, email=(email or b.get("email") or "unknown")[:320],
                    display_name=b["name"])
        db.add(user)
        db.flush()
        m = None
    if m is not None:  # an old, removed login: switch it back on in the new area
        m.status, m.role = "active", b["area"]
    else:
        m = Membership(tenant_id=tenant_id, user_id=user.id, role=b["area"])
        db.add(m)
    r.status = "superseded"  # used
    db.flush()
    audit(db, tenant_id, user.id, "team.joined", "Membership", m.id, area=b["area"])
    return {"tenant_id": str(tenant_id), "area": b["area"],
            "area_label": areas.AREAS[b["area"]]}

"""ADR-224: area logins. The owner makes a one-time link and hands it over himself; the
person signs in and joins. Jackson never sends the link to anyone."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException

from . import team
from .auth import AuthError, TokenVerifier
from .deps import DB, TenantMember, get_verifier

router = APIRouter()
P = "/tenants/{tenant_id}/team"


def _owner(m) -> None:
    if m.role != "owner":
        raise HTTPException(403, "only the owner manages logins")


@router.get(P)
def get_team(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    _owner(member)
    return team.team(db, tenant_id)


@router.post(P + "/invites", status_code=201)
def make_invite(tenant_id: uuid.UUID, body: dict, member: TenantMember, db: DB) -> dict:
    _owner(member)
    try:
        out = team.invite(db, tenant_id, member.user_id, body)
    except team.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()
    return out


@router.delete(P + "/invites/{rec_id}", status_code=204)
def cancel_invite(tenant_id: uuid.UUID, rec_id: uuid.UUID, member: TenantMember,
                  db: DB) -> None:
    _owner(member)
    try:
        team.cancel(db, tenant_id, member.user_id, rec_id)
    except LookupError:
        raise HTTPException(404, "no open link with that id") from None
    db.commit()


@router.delete(P + "/members/{membership_id}", status_code=204)
def remove_member(tenant_id: uuid.UUID, membership_id: uuid.UUID, member: TenantMember,
                  db: DB) -> None:
    _owner(member)
    try:
        team.remove(db, tenant_id, member.user_id, membership_id)
    except LookupError:
        raise HTTPException(404, "no login with that id") from None
    except team.Refused as e:
        raise HTTPException(422, {"code": "bad_input", "message": str(e)}) from None
    db.commit()


@router.post("/join")
def join(body: dict, db: DB, verifier: Annotated[TokenVerifier, Depends(get_verifier)],
         authorization: Annotated[str | None, Header()] = None) -> dict:
    """Accept a one-time link: the signed-in person gets the area login it was made for."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "sign in first", headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = verifier.verify(authorization.split(" ", 1)[1].strip())
    except AuthError:
        raise HTTPException(401, "invalid token", headers={"WWW-Authenticate": "Bearer"}) from None
    try:
        out = team.join(db, claims, str(body.get("join") or ""))
    except team.Refused as e:
        db.rollback()
        raise HTTPException(409, {"code": "cannot_join", "message": str(e)}) from None
    db.commit()
    return out

"""ADR-254: the Galaxy board: Jackson, his seven legs, three sub-legs each, every agent."""

import uuid

from fastapi import APIRouter

from .deps import DB, TenantMember

router = APIRouter(tags=["galaxy"])


@router.get("/tenants/{tenant_id}/app/galaxy")
def galaxy_board(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    """Read only: each leg's Lead and three sub-legs with their agents (switch, key state,
    drafts waiting, last time each wrote something) and the week's fires."""
    from .galaxy import galaxy

    return galaxy(db, tenant_id, owner=member.role == "owner")

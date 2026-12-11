"""ADR-210: which views the console shows. The City is kept (nothing deleted) but hidden
until Steady turns it on; Real Estate is the default Home."""

from __future__ import annotations

import json

from sqlalchemy import select

from .models import MemoryRecord

KEY = "ui:views"
DEFAULTS = {"city": False}


def _row(db, tenant_id):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def get(db, tenant_id) -> dict:
    r = _row(db, tenant_id)
    v = json.loads(r.content) if r is not None else {}
    return {**DEFAULTS, **{k: bool(v[k]) for k in DEFAULTS if k in v}}


def save(db, tenant_id, user_id, raw: dict) -> dict:
    cur = get(db, tenant_id)
    new = {**cur, **{k: bool(raw[k]) for k in DEFAULTS if k in raw and
                     isinstance(raw[k], bool)}}
    old = _row(db, tenant_id)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="fact", key=KEY, content=json.dumps(new), impact="low",
                        source_type="owner", created_by_user=user_id,
                        supersedes_id=old.id if old else None))
    db.flush()
    return new

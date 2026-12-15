"""n8n (ADR-239): the hook n8n posts to, the status page, and the owner's install / turn on /
turn off / test buttons. Every hook call is logged in webhook_receipts (source "n8n"),
never with its body or the key."""

import json
import os
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import n8n_bridge as B
from .db import bind_tenant
from .deps import DB, TenantMember, TenantWriter
from .governance import audit

router = APIRouter(tags=["n8n"])


def _receipt(db, tenant_id, *, ok: bool, code: int, reason: str, event_type=None,
             event_id=None, result=None, test=False) -> None:
    from .models import Tenant, WebhookReceipt

    try:
        db.rollback()  # a refused event may have left half a change behind
        if db.get(Tenant, tenant_id) is None:
            return
        bind_tenant(db, tenant_id)
        db.add(WebhookReceipt(tenant_id=tenant_id, source="n8n", signature_ok=ok,
                              status_code=code, reason=(reason or "")[:300] or None,
                              event_type=(event_type or None) and str(event_type)[:64],
                              event_id=(event_id or None) and str(event_id)[:128],
                              result=(result or None) and str(result)[:300], test=test))
        db.commit()
    except Exception:  # noqa: BLE001 - the log never blocks the hook
        db.rollback()


def _refuse(db, tenant_id, code: int, reason: str, **kw):
    _receipt(db, tenant_id, ok=code not in (401, 503), code=code, reason=reason, **kw)
    raise HTTPException(code, reason)


def run_event(db, tenant_id, kind: str, data: dict, source: str, event_id, test=False):
    try:
        out = B.handle(db, tenant_id, kind, data, source)
    except B.Refused as e:
        _refuse(db, tenant_id, e.code, e.reason, event_type=kind, event_id=event_id, test=test)
    _receipt(db, tenant_id, ok=True, code=200, reason="key OK", event_type=kind,
             event_id=event_id, result=out.get("recorded"), test=test)
    return out


@router.post("/hooks/n8n/{tenant_id}", include_in_schema=False)
async def n8n_hook(tenant_id: uuid.UUID, request: Request, db: DB):
    """Events from Jackson's n8n workflows. Needs the X-Jackson-Key header (the 'Jackson'
    credential Jackson made in n8n). Records only: never texts, emails or pays anyone."""
    ok, why = B.check_key(request.headers.get(B.HEADER))
    if not ok:
        _refuse(db, tenant_id, 503 if "not set" in why else 401, why)
    body = (await request.body())[:2_000_000]
    try:
        ev = json.loads(body)
        kind, data = str(ev.get("type") or ""), ev.get("data") or {}
        assert isinstance(data, dict)
    except (ValueError, AttributeError, AssertionError):
        _refuse(db, tenant_id, 400, "key OK but the body isn't a Jackson event "
                                    "({type, data, source, event_id})")
    eid = str(ev.get("event_id") or "")[:128] or None
    bind_tenant(db, tenant_id)
    if B.events_today(db, tenant_id) >= B.DAILY_CAP:
        _refuse(db, tenant_id, 429, f"daily cap reached ({B.DAILY_CAP} n8n events today)",
                event_type=kind, event_id=eid)
    return run_event(db, tenant_id, kind, data, str(ev.get("source") or "n8n")[:80], eid,
                     test=kind == "jackson.test")


def _client():
    from .connectors.n8n import N8n

    return N8n()


def _owner(writer):
    if writer.role != "owner":
        raise HTTPException(403, "only the owner installs or turns on n8n workflows")


def _n8n_error(e: Exception):
    from .connections import scrub

    raise HTTPException(502, scrub(str(e))) from None


@router.get("/tenants/{tenant_id}/n8n")
def n8n_status(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    from .connectors import n8n as N
    from .models import WebhookReceipt

    have = B.installed(db, tenant_id)
    live = {}
    if N.configured():
        try:
            live = {str(w["id"]): bool(w.get("active")) for w in _client().workflows(250)}
        except Exception:  # noqa: BLE001 - the page still shows what Jackson knows
            live = None
    cat = []
    for tid, t in B.templates().items():
        mine = have.get(tid)
        wid = mine and mine.get("workflow_id")
        cat.append({**t["meta"], "installed": bool(mine), "workflow_id": wid,
                    "on": (live or {}).get(str(wid)) if wid and live is not None else None})
    rows = db.scalars(select(WebhookReceipt).where(WebhookReceipt.tenant_id == tenant_id,
                                                   WebhookReceipt.source == "n8n")
                      .order_by(WebhookReceipt.id.desc()).limit(15)).all()
    return {"connected": N.configured(), "n8n_reachable": live is not None if N.configured()
            else None, "n8n_url": N.base_url() or None, "key_set": B.key_ok(),
            "hook_url": B.hook_url(tenant_id), "hook_path": B.hook_path(tenant_id),
            "daily_cap": B.DAILY_CAP, "templates": cat,
            "receipts": [{"at": r.received_at.isoformat(), "event_type": r.event_type,
                          "event_id": r.event_id, "key_ok": r.signature_ok,
                          "status_code": r.status_code, "reason": r.reason,
                          "result": r.result, "test": r.test} for r in rows]}


class InstallIn(BaseModel):
    template: str = Field(min_length=3, max_length=64)
    business: str | None = Field(default=None, max_length=100)
    list_type: str | None = Field(default=None, max_length=32)


@router.post("/tenants/{tenant_id}/n8n/install", status_code=201)
def n8n_install(tenant_id: uuid.UUID, body: InstallIn, writer: TenantWriter, db: DB) -> dict:
    """Put one of Jackson's templates into n8n, switched OFF. The owner connects the app
    account inside n8n (if the template needs one), then turns it on here."""
    from .connectors import n8n as N
    from .models import Business

    _owner(writer)
    t = B.templates().get(body.template)
    if t is None:
        raise HTTPException(404, f"no template '{body.template}'")
    if not N.configured():
        raise HTTPException(409, "n8n isn't connected: set N8N_BASE_URL and N8N_API_KEY")
    if not B.key_ok():
        raise HTTPException(409, f"set {B.KEY_VAR} first (a long random value, "
                                 f"{B.MIN_KEY}+ characters)")
    hook = B.hook_url(tenant_id)
    if hook is None:
        raise HTTPException(409, "set PUBLIC_BASE_URL to Jackson's https address first")
    biz = body.business or t["meta"].get("business")
    if biz and biz != "realestate" and db.scalar(select(Business.id).where(
            Business.tenant_id == tenant_id, Business.source_id == biz)) is None:
        raise HTTPException(422, f"no business '{biz}' in Jackson")
    if body.list_type:
        from .re_hub import LIST_TYPES
        if body.list_type not in LIST_TYPES:
            raise HTTPException(422, f"unknown list_type '{body.list_type}'")
    if body.template in B.installed(db, tenant_id):
        raise HTTPException(409, "already installed (turn it off and delete it in n8n to "
                                 "install it again)")
    try:
        c = _client()
        cred = B.credential_id(db, tenant_id, writer.user_id, c)
        wf = B.fill(t, hook=hook, cred_id=cred, business=biz, list_type=body.list_type)
        errs = B.installed(db, tenant_id).get("ops-errors-to-jackson")
        if errs and body.template != "ops-errors-to-jackson":
            wf.setdefault("settings", {})["errorWorkflow"] = str(errs["workflow_id"])
        made = c.create_workflow(wf)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        db.commit()  # keep the credential id if it was made
        _n8n_error(e)
    B.remember(db, tenant_id, writer.user_id, body.template, {
        "workflow_id": str(made["id"]), "name": made.get("name"), "business": biz,
        "installed_at": made.get("createdAt")})
    audit(db, tenant_id, writer.user_id, "n8n.install", "Tenant", tenant_id,
          template=body.template, workflow_id=str(made["id"]))
    db.commit()
    return {"template": body.template, "workflow_id": str(made["id"]), "on": False,
            "next": "Open it in n8n, connect the app account it asks for (if any), then "
                    "turn it on in Jackson."}


class SwitchIn(BaseModel):
    template: str = Field(min_length=3, max_length=64)
    on: bool


@router.post("/tenants/{tenant_id}/n8n/switch")
def n8n_switch(tenant_id: uuid.UUID, body: SwitchIn, writer: TenantWriter, db: DB) -> dict:
    """Owner only: turn an installed workflow on or off in n8n."""
    _owner(writer)
    mine = B.installed(db, tenant_id).get(body.template)
    if not mine:
        raise HTTPException(404, "that template isn't installed")
    try:
        c = _client()
        r = c.turn_on(mine["workflow_id"]) if body.on else c.turn_off(mine["workflow_id"])
    except Exception as e:  # noqa: BLE001
        _n8n_error(e)
    audit(db, tenant_id, writer.user_id, "n8n.on" if body.on else "n8n.off", "Tenant",
          tenant_id, template=body.template, workflow_id=mine["workflow_id"])
    db.commit()
    return {"template": body.template, "on": bool(r.get("active", body.on))}


@router.post("/tenants/{tenant_id}/n8n/test")
def n8n_test(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """Owner only: run a 'jackson.test' event through the same key check and handler a real
    n8n call gets. Changes nothing, sends nothing."""
    _owner(writer)
    eid = f"test_{uuid.uuid4().hex[:12]}"
    ok, why = B.check_key(os.environ.get(B.KEY_VAR, ""))
    if not ok:
        _receipt(db, tenant_id, ok=False, code=503, reason=why, event_type="jackson.test",
                 event_id=eid, test=True)
        return {"ok": False, "reason": why}
    out = run_event(db, tenant_id, "jackson.test", {}, "jackson", eid, test=True)
    return {"ok": True, "reason": why, "result": out.get("recorded")}


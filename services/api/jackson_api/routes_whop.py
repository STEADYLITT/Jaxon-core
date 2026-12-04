"""Whop API (ADR-041): status and members, a sync, product/plan -> business links, course
checkout links, and the signed Whop webhook."""

import json
import os
import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .connectors import whop as W
from .db import bind_tenant
from .deps import DB, TenantMember, TenantWriter
from .governance import audit
from .models import Business, Course, WhopLink, WhopMember
from .whop_sync import record_payment, upsert_member

router = APIRouter(tags=["whop"])


def _link(x: WhopLink) -> dict:
    return {"id": str(x.id), "business_id": str(x.business_id),
            "course_id": str(x.course_id) if x.course_id else None,
            "product_id": x.product_id, "variant_id": x.variant_id,
            "purchase_url": x.purchase_url, "created_at": x.created_at.isoformat()}


@router.get("/tenants/{tenant_id}/whop")
def whop_status(tenant_id: uuid.UUID, member: TenantMember, db: DB) -> dict:
    by_status = dict(db.execute(select(WhopMember.status, func.count()).where(
        WhopMember.tenant_id == tenant_id).group_by(WhopMember.status)).all())
    links = db.scalars(select(WhopLink).where(WhopLink.tenant_id == tenant_id)
                       .order_by(WhopLink.created_at.desc()).limit(200)).all()
    return {"connected": W.configured(),
            "webhook_secret_set": bool(os.environ.get("WHOP_WEBHOOK_SECRET")),
            "members_by_status": by_status,
            "members_with_access": sum(n for s, n in by_status.items() if s in W.ACCESS),
            "links": [_link(x) for x in links],
            "webhook_url": f"{os.environ.get('PUBLIC_BASE_URL', '')}/webhooks/whop/{tenant_id}"}


class SyncIn(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=200)


@router.post("/tenants/{tenant_id}/whop/sync", status_code=202)
def whop_sync(tenant_id: uuid.UUID, body: SyncIn, writer: TenantWriter, db: DB) -> dict:
    from .runs import CommandError, create_run

    if not W.configured():
        raise HTTPException(409, "Whop isn't connected: set WHOP_API_KEY in Railway")
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "REPORT", "objective": "Sync members and sales from Whop",
            "idempotency_key": body.idempotency_key},
            first_task={"kind": "whop_sync", "title": "Sync members and sales from Whop",
                        "tool_scope": [], "input": {}})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    db.commit()
    return {"run_id": str(run.id)}


class LinkIn(BaseModel):
    business_id: uuid.UUID
    product_id: str | None = Field(default=None, pattern=r"^prod_[A-Za-z0-9]+$")
    variant_id: str | None = Field(default=None, pattern=r"^plan_[A-Za-z0-9]+$")
    course_id: uuid.UUID | None = None


@router.post("/tenants/{tenant_id}/whop/links", status_code=201)
def whop_link(tenant_id: uuid.UUID, body: LinkIn, writer: TenantWriter, db: DB) -> dict:
    """Tie a Whop product or plan to a business. With a course and a plan, Jackson also asks
    Whop for a checkout link for that plan (no charge; Whop runs the checkout) and the
    course's sales page uses it. Publishing the page is still a launch decision."""
    if not (body.product_id or body.variant_id):
        raise HTTPException(422, "give a Whop product_id (prod_...) or plan id (plan_...)")
    biz = db.get(Business, body.business_id)
    if biz is None or biz.tenant_id != tenant_id:
        raise HTTPException(404, "business not found")
    checkout = None
    if body.course_id:
        c = db.get(Course, body.course_id)
        if c is None or c.tenant_id != tenant_id:
            raise HTTPException(404, "course not found")
        if not body.variant_id:
            raise HTTPException(422, "a course checkout needs the Whop plan id (plan_...)")
        if not W.configured():
            raise HTTPException(409, "Whop isn't connected: set WHOP_API_KEY in Railway")
        try:
            checkout = W.client().checkout(body.variant_id, {
                "jackson_business_id": str(biz.id), "jackson_course_id": str(c.id)})
        except Exception as e:  # noqa: BLE001 - shown (scrubbed) to the owner
            from .connections import scrub
            raise HTTPException(502, scrub(str(e))) from None
    x = WhopLink(tenant_id=tenant_id, business_id=biz.id, course_id=body.course_id,
                 product_id=body.product_id, variant_id=body.variant_id,
                 checkout_id=(checkout or {}).get("id"),
                 purchase_url=(checkout or {}).get("purchase_url"), created_by=writer.user_id)
    db.add(x)
    db.flush()
    audit(db, tenant_id, writer.user_id, "whop.link", "whop_link", x.id,
          business_id=str(biz.id), product_id=body.product_id, variant_id=body.variant_id,
          course_id=str(body.course_id) if body.course_id else None,
          checkout=bool(checkout))
    db.commit()
    return _link(x)


@router.get("/tenants/{tenant_id}/webhooks/whop")
def webhook_log(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    """ADR-099: the Whop webhook's setup and the last calls it received."""
    from .models import WebhookReceipt

    rows = db.scalars(select(WebhookReceipt).where(WebhookReceipt.tenant_id == tenant_id,
                                                   WebhookReceipt.source == "whop")
                      .order_by(WebhookReceipt.id.desc()).limit(15)).all()
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return {"secret_set": bool(os.environ.get("WHOP_WEBHOOK_SECRET")),
            "url": f"{base}/webhooks/whop/{tenant_id}",
            "receipts": [{"at": r.received_at.isoformat(), "event_type": r.event_type,
                          "event_id": r.event_id, "signature_ok": r.signature_ok,
                          "status_code": r.status_code, "reason": r.reason,
                          "result": r.result, "test": r.test} for r in rows]}


@router.post("/tenants/{tenant_id}/webhooks/whop/test")
def webhook_test(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """ADR-099: sign a "jackson.test" event with WHOP_WEBHOOK_SECRET and run it through the
    same check and handler a real Whop call gets. It changes no data and sends nothing."""
    import time

    if writer.role != "owner":
        raise HTTPException(403, "only the owner runs the webhook test")
    secret = os.environ.get("WHOP_WEBHOOK_SECRET", "")
    body = json.dumps({"type": "jackson.test", "data": {"id": "test"}}).encode()
    mid, ts = f"msg_test_{uuid.uuid4().hex[:12]}", int(time.time())
    if not secret:
        _receipt(db, tenant_id, ok=False, code=503, reason="WHOP_WEBHOOK_SECRET is not set",
                 event_type="jackson.test", event_id=mid, test=True)
        return {"ok": False, "reason": "WHOP_WEBHOOK_SECRET is not set"}
    headers = {"webhook-id": mid, "webhook-timestamp": str(ts),
               "webhook-signature": W.sign(secret, mid, ts, body)}
    ok, why = W.check_webhook(secret, headers, body)
    out = handle_event(db, tenant_id, "jackson.test", {"id": "test"}) if ok else {}
    _receipt(db, tenant_id, ok=ok, code=200 if ok else 401, reason=why,
             event_type="jackson.test", event_id=mid, result=out.get("recorded"), test=True)
    return {"ok": ok, "reason": why, "result": out.get("recorded")}


REHEARSAL_CENTS = 100


@router.post("/tenants/{tenant_id}/rehearsal/sale")
def rehearsal_sale(tenant_id: uuid.UUID, writer: TenantWriter, db: DB) -> dict:
    """ADR-152: first-sale rehearsal. A TEST sale goes the same way a real Whop sale does
    (signed with WHOP_WEBHOOK_SECRET and checked, then the webhook handler, then the live
    event Home and the City listen to). It is a different event type, so it never creates a
    payment, never counts as revenue and never ticks the first-sale step."""
    import time

    if writer.role != "owner":
        raise HTTPException(403, "only the owner runs the sale rehearsal")
    secret = os.environ.get("WHOP_WEBHOOK_SECRET", "")
    rid = f"rehearsal_{uuid.uuid4().hex[:12]}"
    data = {"id": rid, "total": REHEARSAL_CENTS / 100, "test": True}
    body = json.dumps({"type": "jackson.rehearsal", "data": data}).encode()
    steps = []
    if secret:
        ts = int(time.time())
        headers = {"webhook-id": rid, "webhook-timestamp": str(ts),
                   "webhook-signature": W.sign(secret, rid, ts, body)}
        ok, why = W.check_webhook(secret, headers, body)
        steps.append({"key": "signature", "ok": ok,
                      "words": "Signature check passed (the same check a real Whop sale gets)"
                      if ok else f"Signature check failed: {why}"})
        if not ok:
            _receipt(db, tenant_id, ok=False, code=401, reason=why,
                     event_type="jackson.rehearsal", event_id=rid, test=True)
            return {"ok": False, "steps": steps}
    else:
        steps.append({"key": "signature", "ok": False, "skipped": True,
                      "words": "Signature check skipped: WHOP_WEBHOOK_SECRET isn't set yet, so "
                               "a real Whop sale would be refused. Set it (More → "
                               "Connections) and rehearse again."})
    out = handle_event(db, tenant_id, "jackson.rehearsal", data)
    steps.append({"key": "handler", "ok": True,
                  "words": "The webhook handler took it and marked it TEST"})
    steps.append({"key": "live", "ok": True, "event_id": out.get("event_id"),
                  "words": "Sent live to Home (a TEST pop-up) and the City (a grey TEST "
                           "beam on the CEO tower)"})
    steps.append({"key": "not_counted", "ok": True,
                  "words": "Not counted: no payment, no revenue, the first-sale step stays "
                           "open"})
    _receipt(db, tenant_id, ok=bool(secret), code=200, reason="rehearsal (TEST)",
             event_type="jackson.rehearsal", event_id=rid, result=out.get("recorded"),
             test=True)
    bind_tenant(db, tenant_id)  # each commit above ends the tenant binding
    audit(db, tenant_id, writer.user_id, "rehearsal.sale", "Tenant", tenant_id,
          signature_checked=bool(secret), event_id=out.get("event_id"))
    db.commit()
    return {"ok": True, "test": True, "amount_cents": REHEARSAL_CENTS, "steps": steps}


def checkout_url(db, tenant_id, course_id) -> str | None:
    return db.scalar(select(WhopLink.purchase_url).where(
        WhopLink.tenant_id == tenant_id, WhopLink.course_id == course_id,
        WhopLink.purchase_url.is_not(None)).order_by(WhopLink.created_at.desc()).limit(1))


def _receipt(db, tenant_id, *, ok: bool, code: int, reason: str, event_type=None,
             event_id=None, result=None, test=False) -> None:
    """ADR-099: keep one row per webhook call (never the body or the secret)."""
    from .models import Tenant, WebhookReceipt

    try:
        if db.get(Tenant, tenant_id) is None:
            return
        bind_tenant(db, tenant_id)
        db.add(WebhookReceipt(tenant_id=tenant_id, source="whop", signature_ok=ok,
                              status_code=code, reason=(reason or "")[:300] or None,
                              event_type=(event_type or None) and str(event_type)[:64],
                              event_id=(event_id or None) and str(event_id)[:128],
                              result=(result or None) and str(result)[:300], test=test))
        db.commit()
    except Exception:  # noqa: BLE001 - the log never blocks a webhook
        db.rollback()


def _refuse(db, tenant_id, code: int, reason: str, **kw):
    _receipt(db, tenant_id, ok=code != 401 and code != 503, code=code, reason=reason, **kw)
    raise HTTPException(code, reason)


@router.post("/webhooks/whop/{tenant_id}", include_in_schema=False)
async def whop_webhook(tenant_id: uuid.UUID, request: Request, db: DB):
    """Sales, refunds and membership changes from Whop. Signed (Standard Webhooks); unsigned
    or stale calls are refused. Every call is logged with the reason (ADR-099)."""
    secret = os.environ.get("WHOP_WEBHOOK_SECRET", "")
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    if not secret:
        _refuse(db, tenant_id, 503, "WHOP_WEBHOOK_SECRET is not set",
                event_id=headers.get("webhook-id"))
    ok, why = W.check_webhook(secret, headers, body)
    if not ok:
        _refuse(db, tenant_id, 401, why, event_id=headers.get("webhook-id"))
    try:
        event = json.loads(body)
        kind, data = str(event.get("type") or ""), event.get("data") or {}
        assert isinstance(data, dict)
    except (ValueError, AttributeError, AssertionError):
        _refuse(db, tenant_id, 400, "signature OK but the body isn't a Whop event",
                event_id=headers.get("webhook-id"))
    out = handle_event(db, tenant_id, kind, data)
    _receipt(db, tenant_id, ok=True, code=200, reason="signature OK", event_type=kind,
             event_id=headers.get("webhook-id") or data.get("id"),
             result=out.get("recorded") or ("ignored" if out.get("ignored") else "ok"),
             test=kind == "jackson.test")
    return out


def handle_event(db, tenant_id, kind: str, data: dict) -> dict:
    bind_tenant(db, tenant_id)
    if kind == "jackson.test":  # ADR-099: the Test button: verified, changes nothing
        return {"ok": True, "recorded": "test event: signature OK, nothing changed"}
    if kind == "jackson.rehearsal":  # ADR-152: a TEST sale: shown live, never counted
        from .city import emit as _emit

        ev = _emit(db, tenant_id, "sale.rehearsal", from_=("ceo", "steady"), payload={
            "amount_cents": REHEARSAL_CENTS, "test": True, "source": "rehearsal",
            "label": "TEST sale (rehearsal): not real money, never counted",
            "reference": f"rehearsal:{str(data.get('id'))[:60]}"})
        db.commit()
        return {"ok": True, "recorded": "TEST sale (rehearsal): not counted",
                "event_id": ev.id}
    from . import sales_loop
    from .city import emit
    from .whop_sync import business_for

    if kind == "payment.succeeded":
        r = record_payment(db, tenant_id, data)
        if r["sale"]:  # ADR-079: the City and console light up; CFO + CRO start
            biz = business_for(db, tenant_id, data)
            emit(db, tenant_id, "revenue.recorded", from_=("ceo", "steady"), payload={
                "amount_cents": W.money_cents(data.get("total")), "source": "whop",
                "reference": f"whop:{data.get('id')}"[:300],
                "business_id": str(biz) if biz else None})
            sales_loop.start(db, tenant_id, "payment", data, biz)
        db.commit()
        return {"ok": True, "recorded": "sale" if r["sale"] else "already recorded"}
    if kind in ("membership.activated", "membership.updated", "membership.deactivated"):
        from sqlalchemy import select as _sel

        from .models import WhopMember

        mid = str(data.get("id") or "")
        was = db.scalar(_sel(WhopMember.status).where(WhopMember.tenant_id == tenant_id,
                                                       WhopMember.membership_id == mid))
        upsert_member(db, tenant_id, data)
        if kind == "membership.activated" and was != "active":
            biz = business_for(db, tenant_id, data)
            name, _ = sales_loop._who(data)
            emit(db, tenant_id, "member.joined", from_=("ceo", "steady"), payload={
                "name": name, "product": sales_loop._product(data), "source": "whop",
                "business_id": str(biz) if biz else None})
            sales_loop.start(db, tenant_id, "membership", data, biz)
        db.commit()
        return {"ok": True, "recorded": "membership"}
    if kind == "refund.created":
        pay = data.get("payment") if isinstance(data.get("payment"), dict) else {}
        pid = pay.get("id") or data.get("payment_id")
        if pid and W.configured():
            try:
                r = record_payment(db, tenant_id, W.client().payment(str(pid)))
            except Exception:  # noqa: BLE001 - the next sync picks it up
                return {"ok": True, "recorded": "refund pending next sync"}
            db.commit()
            return {"ok": True, "recorded": f"refund {r['refund_cents']} cents"}
        return {"ok": True, "recorded": "refund pending next sync"}
    return {"ok": True, "ignored": True}

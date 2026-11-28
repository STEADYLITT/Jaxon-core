"""Signal server routes (ADR-068): tickets, invoices, refund requests and interrupts."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .deps import DB, TenantMember, TenantWriter

router = APIRouter(tags=["signal"])
SIGNAL_KEY = "signal-scan"


def _owner(m) -> None:
    if m.role not in ("owner", "admin"):
        raise HTTPException(403, "only the owner or an admin can do this")


def _biz_ok(db, tenant_id, bid) -> None:
    from .models import Business

    if bid is not None:
        b = db.get(Business, bid)
        if b is None or b.tenant_id != tenant_id:
            raise HTTPException(404, "company not found")


def _scan_run(db, tenant_id):
    from .models import WorkflowRun

    return db.scalar(select(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant_id,
        WorkflowRun.idempotency_key.like(f"{SIGNAL_KEY}-%"),
        WorkflowRun.status.not_in(("succeeded", "failed", "canceled"))).limit(1))


def _iso(d):
    return d.isoformat() if d else None


@router.get("/tenants/{tenant_id}/signal")
def signal(tenant_id: uuid.UUID, m: TenantMember, db: DB,
           business_id: uuid.UUID | None = None) -> dict:
    from .models import Interrupt, Invoice, RefundRequest, Ticket

    def scoped(model, q):
        return q.where(model.business_id == business_id) if business_id else q

    ints = db.scalars(scoped(Interrupt, select(Interrupt).where(
        Interrupt.tenant_id == tenant_id, Interrupt.status == "open"))
        .order_by(Interrupt.created_at.desc()).limit(50)).all()
    tickets = db.scalars(scoped(Ticket, select(Ticket).where(
        Ticket.tenant_id == tenant_id, Ticket.status == "open"))
        .order_by(Ticket.created_at.desc()).limit(50)).all()
    invs = db.scalars(scoped(Invoice, select(Invoice).where(
        Invoice.tenant_id == tenant_id, Invoice.status.in_(("draft", "sent"))))
        .order_by(Invoice.created_at.desc()).limit(50)).all()
    refunds = db.scalars(scoped(RefundRequest, select(RefundRequest).where(
        RefundRequest.tenant_id == tenant_id, RefundRequest.status.in_(("requested",
                                                                       "approved"))))
        .order_by(RefundRequest.created_at.desc()).limit(50)).all()
    now = datetime.now(UTC)
    return {
        "scanning": _scan_run(db, tenant_id) is not None,
        "interrupts": [{"id": str(i.id), "kind": i.kind, "summary": i.summary,
                        "business_id": str(i.business_id) if i.business_id else None,
                        "facts": i.facts, "created_at": _iso(i.created_at)} for i in ints],
        "tickets": [{"id": str(t.id), "channel": t.channel, "from": t.from_address,
                     "subject": t.subject, "body": t.body[:500], "mood": t.mood,
                     "mood_reasons": t.mood_reasons, "routed_to": t.routed_to,
                     "business_id": str(t.business_id) if t.business_id else None,
                     "created_at": _iso(t.created_at)} for t in tickets],
        "invoices": [{"id": str(v.id), "number": v.number, "customer": v.customer,
                      "amount_cents": v.amount_cents, "status": v.status,
                      "due_at": _iso(v.due_at), "reminders_sent": v.reminders_sent,
                      "days_late": (now - v.due_at).days if v.status == "sent" and v.due_at
                      and v.due_at < now else 0} for v in invs],
        "refunds": [{"id": str(r.id), "customer": r.customer, "amount_cents": r.amount_cents,
                     "reason": r.reason, "status": r.status} for r in refunds],
    }


class ScanIn(BaseModel):
    enabled: bool = True


@router.post("/tenants/{tenant_id}/signal/scan")
def toggle_scan(tenant_id: uuid.UUID, body: ScanIn, m: TenantMember, db: DB) -> dict:
    """Turn the Signal scan on (one self-repeating run, every 10 minutes) or off."""
    from .contracts import CommandType
    from .runs import CommandError, control_run, create_run

    _owner(m)
    run = _scan_run(db, tenant_id)
    if not body.enabled:
        if run is not None:
            try:
                control_run(db, run, CommandType.STOP, m.user_id)
            except CommandError as e:
                db.rollback()
                raise HTTPException(e.status, e.message) from None
            db.commit()
        return {"scanning": False}
    if run is not None:
        return {"scanning": True, "run_id": str(run.id)}
    try:
        run, _ = create_run(db, tenant_id, m.user_id, {
            "type": "REPORT", "objective": "Signal scan: leads, payments, tickets",
            "idempotency_key": f"{SIGNAL_KEY}-{uuid.uuid4().hex}"},
            first_task={"kind": "signal_scan", "title": "Signal scan", "tool_scope": [],
                        "input": {"repeat": True}})
    except CommandError as e:
        db.rollback()
        raise HTTPException(e.status, {"code": e.code, "message": e.message}) from None
    db.commit()
    return {"scanning": True, "run_id": str(run.id)}


class TicketIn(BaseModel):
    business_id: uuid.UUID | None = None
    channel: Literal["email", "sms", "discord", "telegram", "web", "manual"] = "manual"
    from_address: str = Field(default="", max_length=320)
    subject: str = Field(default="", max_length=300)
    body: str = Field(min_length=1, max_length=20_000)


def open_ticket(db, tenant_id, t: TicketIn):
    from .models import Ticket
    from .signal import mood

    md, why = mood(f"{t.subject}\n{t.body}")
    row = Ticket(tenant_id=tenant_id, business_id=t.business_id, channel=t.channel,
                 from_address=t.from_address.strip(), subject=t.subject.strip(), body=t.body,
                 mood=md, mood_reasons=why)
    db.add(row)
    db.flush()
    return row


@router.post("/tenants/{tenant_id}/tickets", status_code=201)
def add_ticket(tenant_id: uuid.UUID, body: TicketIn, m: TenantWriter, db: DB) -> dict:
    _biz_ok(db, tenant_id, body.business_id)
    t = open_ticket(db, tenant_id, body)
    out = {"id": str(t.id), "mood": t.mood, "mood_reasons": t.mood_reasons}
    db.commit()
    return out


class StatusIn(BaseModel):
    status: Literal["open", "answered", "closed"]


@router.put("/tenants/{tenant_id}/tickets/{tid}")
def ticket_status(tenant_id: uuid.UUID, tid: uuid.UUID, body: StatusIn, m: TenantWriter,
                  db: DB) -> dict:
    from .models import Ticket

    t = db.get(Ticket, tid)
    if t is None or t.tenant_id != tenant_id:
        raise HTTPException(404, "ticket not found")
    t.status, t.updated_at = body.status, datetime.now(UTC)
    db.commit()
    return {"id": str(tid), "status": body.status}


class InvoiceIn(BaseModel):
    business_id: uuid.UUID
    customer: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    description: str = Field(default="", max_length=5000)
    amount_cents: int = Field(gt=0, le=100_000_000)
    due_days: int = Field(default=14, ge=0, le=120)


@router.post("/tenants/{tenant_id}/invoices", status_code=201)
def add_invoice(tenant_id: uuid.UUID, body: InvoiceIn, m: TenantWriter, db: DB) -> dict:
    from .models import Invoice

    _biz_ok(db, tenant_id, body.business_id)
    n = int(db.scalar(select(func.count()).select_from(Invoice).where(
        Invoice.tenant_id == tenant_id)) or 0) + 1
    inv = Invoice(tenant_id=tenant_id, business_id=body.business_id, customer=body.customer,
                  email=(body.email or "").strip().lower() or None,
                  description=body.description, amount_cents=body.amount_cents,
                  number=f"INV-{datetime.now(UTC):%Y}-{n:04d}",
                  due_at=None, status="draft")
    db.add(inv)
    db.flush()
    out = {"id": str(inv.id), "number": inv.number, "status": "draft",
           "due_days": body.due_days}
    db.commit()
    return out


class SendIn(BaseModel):
    due_days: int = Field(default=14, ge=0, le=120)
    issued_at: datetime | None = None  # when Steady already sent it himself, earlier


@router.post("/tenants/{tenant_id}/invoices/{iid}/sent")
def invoice_sent(tenant_id: uuid.UUID, iid: uuid.UUID, body: SendIn, m: TenantMember,
                 db: DB) -> dict:
    """Steady sent the invoice (his yes): from now the Reminder and the 30-day interrupt
    watch it."""
    from .models import Invoice

    _owner(m)
    inv = db.get(Invoice, iid)
    if inv is None or inv.tenant_id != tenant_id or inv.status != "draft":
        raise HTTPException(409, "only a draft invoice can be marked sent")
    issued = body.issued_at or datetime.now(UTC)
    inv.status, inv.issued_at = "sent", issued
    inv.due_at, inv.updated_at = issued + timedelta(days=body.due_days), datetime.now(UTC)
    db.commit()
    return {"id": str(iid), "status": "sent"}


@router.post("/tenants/{tenant_id}/invoices/{iid}/paid")
def invoice_paid(tenant_id: uuid.UUID, iid: uuid.UUID, m: TenantMember, db: DB) -> dict:
    """Steady confirms the money arrived: the invoice closes and the sale is recorded."""
    from .models import Invoice, RevenueEntry

    _owner(m)
    inv = db.get(Invoice, iid)
    if inv is None or inv.tenant_id != tenant_id or inv.status != "sent":
        raise HTTPException(409, "only a sent invoice can be marked paid")
    now = datetime.now(UTC)
    inv.status, inv.paid_at, inv.updated_at = "paid", now, now
    db.add(RevenueEntry(tenant_id=tenant_id, business_id=inv.business_id, kind="actual",
                        amount_cents=inv.amount_cents, currency=inv.currency,
                        period=f"{now:%Y-%m}", source="manual",
                        reference=f"invoice {inv.number}", recorded_by=m.user_id))
    db.commit()
    return {"id": str(iid), "status": "paid"}


class RefundIn(BaseModel):
    business_id: uuid.UUID | None = None
    customer: str = Field(min_length=1, max_length=200)
    amount_cents: int = Field(gt=0, le=100_000_000)
    reason: str = Field(default="", max_length=5000)
    reference: str = Field(default="", max_length=300)


@router.post("/tenants/{tenant_id}/refunds", status_code=201)
def add_refund(tenant_id: uuid.UUID, body: RefundIn, m: TenantWriter, db: DB) -> dict:
    from .models import RefundRequest

    _biz_ok(db, tenant_id, body.business_id)
    r = RefundRequest(tenant_id=tenant_id, **body.model_dump())
    db.add(r)
    db.flush()
    out = {"id": str(r.id), "status": "requested"}
    db.commit()
    return out


@router.post("/tenants/{tenant_id}/refunds/{rid}/refunded")
def refunded(tenant_id: uuid.UUID, rid: uuid.UUID, m: TenantMember, db: DB) -> dict:
    from .models import RefundRequest

    _owner(m)
    r = db.get(RefundRequest, rid)
    if r is None or r.tenant_id != tenant_id or r.status != "approved":
        raise HTTPException(409, "only an approved refund can be marked refunded")
    r.status, r.decided_by, r.updated_at = "refunded", m.user_id, datetime.now(UTC)
    db.commit()
    return {"id": str(rid), "status": "refunded"}


class ResolveIn(BaseModel):
    note: str = Field(default="", max_length=2000)


@router.post("/tenants/{tenant_id}/interrupts/{iid}/resolve")
def resolve(tenant_id: uuid.UUID, iid: uuid.UUID, body: ResolveIn, m: TenantMember,
            db: DB) -> dict:
    from .governance import audit
    from .models import Interrupt

    _owner(m)
    i = db.get(Interrupt, iid)
    if i is None or i.tenant_id != tenant_id:
        raise HTTPException(404, "interrupt not found")
    if i.status != "open":
        raise HTTPException(409, "already resolved")
    now = datetime.now(UTC)
    i.status, i.resolved_by, i.resolved_at, i.note, i.updated_at = (
        "resolved", m.user_id, now, body.note or None, now)
    audit(db, tenant_id, m.user_id, "interrupt.resolved", "Interrupt", i.id, kind=i.kind)
    db.commit()
    return {"id": str(iid), "status": "resolved"}

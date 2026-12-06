"""The Signal server (ADR-068): leads, payments and tickets for every company, and the six
interrupts that are the only things that reach Steady. Everything else runs without him.

The `signal_scan` task (City: Escalation, on the COO's floor) runs every few minutes:
- routes new tickets to their company by the sender's contact, and reads each ticket's
  mood by plain rules (the words that triggered it are kept; no guessing);
- raises, once per subject, the interrupts:
    hot_lead          a lead replied or asked to meet
    angry_customer    a ticket reads angry
    invoice_late_30   a sent invoice is 30+ days past due
    weird_payment     a sale far above the company's usual, or the same amount twice
                      within minutes, or a refund larger than any recent sale
    refund_over_limit a refund request above REFUND_LIMIT_USD (default 50)
    ai_credits_low    model spend this month at 80%+ of MODEL_MONTHLY_BUDGET_USD
- queues the Reminder for overdue invoices (7 and 14 days) and the Refund Desk for new
  refund requests. Reminders are outbound emails and refunds are payments: policy decides
  (a refund always asks Steady; nothing here moves money).
"""

import os
import re
import statistics
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from .worker_errors import NonRetryableError

SCAN_EVERY = timedelta(minutes=10)
ANGRY = (r"\bscam\b", r"\bfraud", r"\blawyer", r"\bchargeback", r"\bsue\b", r"\bworst\b",
         r"\bterrible\b", r"\bfurious\b", r"\bdisgust", r"\bunacceptable\b", r"\bripped off\b",
         r"\breport you\b", r"\bbbb\b")
UPSET = (r"\brefund\b", r"\bdisappoint", r"\bnot working\b", r"\bbroken\b", r"\bcancel",
         r"\bstill waiting\b", r"\bno response\b", r"\bfrustrat", r"\bupset\b")


def mood(text: str) -> tuple[str, list[str]]:
    """calm / upset / angry from the words actually written (kept as the reasons)."""
    t = text or ""
    hits = [m.group(0) for p in ANGRY for m in [re.search(p, t, re.I)] if m]
    letters = re.sub(r"[^A-Za-z]", "", t)
    if len(letters) >= 12 and letters.isupper():
        hits.append("ALL CAPS")
    if "!!!" in t:
        hits.append("!!!")
    if hits:
        return "angry", hits[:6]
    soft = [m.group(0) for p in UPSET for m in [re.search(p, t, re.I)] if m]
    return ("upset", soft[:6]) if soft else ("calm", [])


def route_to(text: str) -> str:
    t = (text or "").lower()
    if "refund" in t:
        return "refund_desk"
    if any(w in t for w in ("invoice", "charge", "payment", "billing", "receipt")):
        return "billing_manager"
    return "support_manager"


def refund_limit_cents() -> int:
    try:
        return int(float(os.environ.get("REFUND_LIMIT_USD", "50")) * 100)
    except ValueError:
        return 5000


def raise_interrupt(db, tenant_id, business_id, kind: str, ref: str, summary: str,
                    facts: dict) -> bool:
    """Insert once per (kind, subject). True when it is new."""
    from sqlalchemy.dialects.postgresql import insert

    from .models import Interrupt

    r = db.execute(insert(Interrupt).values(
        id=uuid.uuid4(), tenant_id=tenant_id, business_id=business_id, kind=kind,
        subject_ref=ref[:200], summary=summary[:2000], facts=facts, status="open")
        .on_conflict_do_nothing(constraint="uq_interrupt_subject"))
    return bool(r.rowcount)


def _money(c: int) -> str:
    return f"${c / 100:,.2f}"


def scan(db, tenant_id, model_budget_micros: int) -> dict:
    from .crm import norm_email, norm_phone
    from .models import Contact, Invoice, ModelUsage, RefundRequest, RevenueEntry, Task, Ticket

    now = datetime.now(UTC)
    new: dict[str, int] = {}
    follow: list = []

    def hit(kind, biz, ref, summary, facts):
        if raise_interrupt(db, tenant_id, biz, kind, ref, summary, facts):
            new[kind] = new.get(kind, 0) + 1

    # tickets: route to a company by the sender's contact; angry -> interrupt
    for t in db.scalars(select(Ticket).where(Ticket.tenant_id == tenant_id,
                                             Ticket.routed_to.is_(None))).all():
        addr = t.from_address or ""
        c = None
        if "@" in addr:
            c = db.scalar(select(Contact).where(Contact.tenant_id == tenant_id,
                                                Contact.email == norm_email(addr)).limit(1))
        elif norm_phone(addr):
            c = db.scalar(select(Contact).where(Contact.tenant_id == tenant_id,
                                                Contact.phone == norm_phone(addr)).limit(1))
        if c is not None:
            t.contact_id = t.contact_id or c.id
            t.business_id = t.business_id or c.business_id
        t.routed_to = route_to(f"{t.subject} {t.body}")
        t.updated_at = now
    for t in db.scalars(select(Ticket).where(Ticket.tenant_id == tenant_id,
                                             Ticket.status == "open",
                                             Ticket.mood == "angry")).all():
        hit("angry_customer", t.business_id, f"ticket:{t.id}",
            f"Angry customer ({t.channel}, {t.from_address or 'unknown'}): "
            f"{(t.subject or t.body)[:160]}",
            {"ticket_id": str(t.id), "words": t.mood_reasons})

    # hot leads: replied or asked to meet in the last 2 days
    for c in db.scalars(select(Contact).where(
            Contact.tenant_id == tenant_id, Contact.stage.in_(("replied", "meeting")),
            Contact.updated_at >= now - timedelta(days=2))).all():
        hit("hot_lead", c.business_id, f"contact:{c.id}:{c.stage}",
            f"Hot lead: {c.name}{' (' + c.company + ')' if c.company else ''} "
            f"{'replied' if c.stage == 'replied' else 'wants to meet'}",
            {"contact_id": str(c.id), "stage": c.stage})

    # invoices: remind at 7 and 14 days past due; 30+ days -> interrupt
    for inv in db.scalars(select(Invoice).where(
            Invoice.tenant_id == tenant_id, Invoice.status == "sent",
            Invoice.due_at.is_not(None), Invoice.due_at < now)).all():
        late = (now - inv.due_at).days
        if late >= 30:
            hit("invoice_late_30", inv.business_id, f"invoice:{inv.id}",
                f"Invoice {inv.number} to {inv.customer} is {late} days late "
                f"({_money(inv.amount_cents)})",
                {"invoice_id": str(inv.id), "days_late": late})
        due_reminders = (1 if late >= 7 else 0) + (1 if late >= 14 else 0)
        if inv.email and inv.reminders_sent < due_reminders and not db.scalar(
                select(Task.id).where(Task.tenant_id == tenant_id, Task.kind == "invoice_remind",
                                      Task.status.not_in(("succeeded", "failed", "canceled")),
                                      Task.input["invoice_id"].as_string() == str(inv.id))):
            follow.append(("invoice_remind", f"Remind {inv.customer} about {inv.number}",
                           {"invoice_id": str(inv.id)}))

    # payments: outliers against the company's own history, near-duplicates, big refunds
    recent = db.scalars(select(RevenueEntry).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.created_at >= now - timedelta(days=2),
        RevenueEntry.kind.in_(("actual", "refund")))).all()
    for e in recent:
        hist = [int(v) for v in db.scalars(select(RevenueEntry.amount_cents).where(
            RevenueEntry.tenant_id == tenant_id, RevenueEntry.business_id == e.business_id,
            RevenueEntry.kind == "actual", RevenueEntry.id != e.id,
            RevenueEntry.created_at >= now - timedelta(days=90)))]
        if e.kind == "actual" and len(hist) >= 5 and e.amount_cents > 3 * statistics.median(hist):
            hit("weird_payment", e.business_id, f"revenue:{e.id}",
                f"A {_money(e.amount_cents)} payment is over 3x this company's usual "
                f"({_money(int(statistics.median(hist)))})",
                {"revenue_id": str(e.id), "reason": "outlier", "median_cents": int(
                    statistics.median(hist))})
        if e.kind == "actual":
            twin = db.scalar(select(RevenueEntry.id).where(
                RevenueEntry.tenant_id == tenant_id, RevenueEntry.business_id == e.business_id,
                RevenueEntry.kind == "actual", RevenueEntry.id != e.id,
                RevenueEntry.amount_cents == e.amount_cents,
                func.abs(func.extract("epoch", RevenueEntry.created_at - e.created_at)) < 300))
            if twin is not None:
                pair = "|".join(sorted((str(e.id), str(twin))))
                hit("weird_payment", e.business_id, f"twin:{pair}"[:200],
                    f"Two {_money(e.amount_cents)} payments within 5 minutes: a duplicate "
                    f"charge?", {"revenue_ids": pair.split("|"), "reason": "duplicate"})
        if e.kind == "refund" and hist and e.amount_cents > max(hist):
            hit("weird_payment", e.business_id, f"revenue:{e.id}",
                f"A {_money(e.amount_cents)} refund is larger than any recent sale",
                {"revenue_id": str(e.id), "reason": "refund_over_sales"})

    # refund requests: over the limit -> interrupt; each new one -> the Refund Desk
    for rr in db.scalars(select(RefundRequest).where(RefundRequest.tenant_id == tenant_id,
                                                     RefundRequest.status == "requested")).all():
        if rr.amount_cents > refund_limit_cents():
            hit("refund_over_limit", rr.business_id, f"refund:{rr.id}",
                f"Refund of {_money(rr.amount_cents)} for {rr.customer} is over the "
                f"{_money(refund_limit_cents())} limit",
                {"refund_id": str(rr.id), "limit_cents": refund_limit_cents()})
        if not db.scalar(select(Task.id).where(
                Task.tenant_id == tenant_id, Task.kind == "refund_prepare",
                Task.input["refund_id"].as_string() == str(rr.id))):
            follow.append(("refund_prepare", f"Refund request from {rr.customer}",
                           {"refund_id": str(rr.id)}))

    # AI credits: 80%+ of this month's model budget
    spent = int(db.scalar(select(func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0)).where(
        ModelUsage.tenant_id == tenant_id,
        ModelUsage.created_at >= func.date_trunc("month", func.now()))) or 0)
    if model_budget_micros > 0 and spent >= 0.8 * model_budget_micros:
        hit("ai_credits_low", None, f"credits:{now:%Y-%m}",
            f"AI credits low: ${spent / 1e6:,.2f} of ${model_budget_micros / 1e6:,.2f} used "
            f"this month", {"spent_micros": spent, "budget_micros": model_budget_micros})
    return {"new_interrupts": new, "queued": [f[0] for f in follow], "_follow": follow}


def scan_handler(ctx):
    from .worker import TaskResult

    budget = int(float(os.environ.get("MODEL_MONTHLY_BUDGET_USD", "20")) * 1_000_000)
    with ctx.db_session() as db:
        out = scan(db, ctx.tenant_id, budget)
        db.commit()
    follow = out.pop("_follow")
    if (ctx.input or {}).get("repeat", True):
        follow.append(("signal_scan", "Signal scan", dict(ctx.input or {}),
                       {"next_attempt_at": datetime.now(UTC) + SCAN_EVERY}))
    n = sum(out["new_interrupts"].values())
    out["summary"] = f"{n} new interrupt(s)" if n else "nothing needs Steady"
    return TaskResult(out, follow_ups=follow)


def remind_handler(ctx):
    """The Reminder: one polite reminder email for an overdue invoice (with opt-out)."""
    from .connectors import email as E
    from .models import Invoice
    from .policy import Action, Category
    from .worker import TaskResult

    iid = uuid.UUID(str((ctx.input or {})["invoice_id"]))
    with ctx.db_session() as db:
        inv = db.get(Invoice, iid)
        if inv is None or inv.tenant_id != ctx.tenant_id or inv.status != "sent":
            return TaskResult({"skipped": "invoice is no longer open"})
        late = (datetime.now(UTC) - inv.due_at).days if inv.due_at else 0
        to, number, customer, amount = inv.email, inv.number, inv.customer, inv.amount_cents
        db.rollback()
    if not to:
        raise NonRetryableError("the invoice has no email address")
    backend = E.email_backend()
    if backend is None:
        raise NonRetryableError("email isn't connected: set RESEND_API_KEY and RESEND_FROM")
    text = (f"Hi {customer},\n\nA friendly reminder that invoice {number} for "
            f"{_money(amount)} was due {late} day(s) ago. If you've already paid, thank you "
            f"and please ignore this.\n\nReply to this email with any question.")
    # ADR-166: Steady sees the exact email he is saying yes to, every time.
    ctx.authorize(Action(Category.OUTBOUND_CAMPAIGN, f"invoice reminder to {customer} "
                         f"<{to}> for {number} ({_money(amount)}, {late} days late)\n"
                         f"Subject: Reminder: invoice {number}\n\n{text}", channel="email",
                         target="invoice_reminders", always_ask=True))
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    mid = backend.send(to=to, subject=f"Reminder: invoice {number}", text=text,
                       from_addr=backend.default_from, unsubscribe_url=f"{base}/console",
                       idempotency_key=f"remind-{iid}-{late // 7}")
    with ctx.db_session() as db:
        inv = db.get(Invoice, iid)
        inv.reminders_sent += 1
        inv.last_reminded_at = inv.updated_at = datetime.now(UTC)
        db.commit()
    return TaskResult({"invoice": number, "sent": True, "message_id": mid, "days_late": late})


def refund_handler(ctx):
    """The Refund Desk: a refund is a payment, so it always asks Steady. On his yes the
    request is marked approved; Steady issues it where the payment was taken."""
    from .models import RefundRequest
    from .policy import Action, Category
    from .worker import TaskResult

    rid = uuid.UUID(str((ctx.input or {})["refund_id"]))
    with ctx.db_session() as db:
        rr = db.get(RefundRequest, rid)
        if rr is None or rr.tenant_id != ctx.tenant_id or rr.status != "requested":
            return TaskResult({"skipped": "refund request is no longer open"})
        who, amount, reason = rr.customer, rr.amount_cents, rr.reason
        db.rollback()
    # ADR-170: the approval shows the whole reason and what happens on yes
    ctx.authorize(Action(Category.PAYMENT, f"refund {_money(amount)} to {who}\n\n"
                         f"Reason:\n{reason or '(none given)'}\n\n"
                         "On your yes this is only marked approved; you issue the money "
                         "where the payment was taken.", amount,
                         always_ask=True))
    with ctx.db_session() as db:
        rr = db.get(RefundRequest, rid)
        rr.status, rr.updated_at = "approved", datetime.now(UTC)
        db.commit()
    return TaskResult({"refund": str(rid), "approved": True,
                       "next": "issue it where the payment was taken (Whop/Stripe)"})

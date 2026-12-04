"""The Whop sales loop (ADR-079).

A verified Whop payment or new membership (signed webhook, WHOP_WEBHOOK_SECRET) is recorded
once, lights the City within seconds (revenue.recorded / member.joined events) and starts
one run for that customer:

1. CFO · Payment Matcher (`receipt_check`): checks the sale was recorded exactly once with
   the amount Whop reported. A duplicate, a zero or an odd amount raises the weird-payment
   interrupt. Nothing is changed by hand.
2. CRO · Success Manager (`sale_thanks`): drafts a thank-you email from the real payment.
3. CRO · Onboarding (`sale_onboard`): drafts the welcome / how-to-get-access email.

Both emails are drafts: each asks Steady (an Approval with the full text). Nothing is sent
without his yes, and nothing at all while email is MOCK. Until WHOP_WEBHOOK_SECRET is set
the webhook refuses calls and Connections shows the loop as MOCK with the variable named.
"""

import os
import uuid

from sqlalchemy import func, select

from .models import Business, Membership, RevenueEntry
from .runs import CommandError, create_run


def _owner(db, tenant_id) -> uuid.UUID | None:
    return db.scalar(select(Membership.user_id).where(
        Membership.tenant_id == tenant_id, Membership.role == "owner",
        Membership.status == "active").order_by(Membership.created_at).limit(1))


def _who(obj: dict) -> tuple[str, str]:
    """(name, email) exactly as Whop sent them; empty when Whop didn't say."""
    u = obj.get("user") if isinstance(obj.get("user"), dict) else {}
    name = str(u.get("name") or u.get("username") or "").strip()[:120]
    email = str(u.get("email") or obj.get("email") or "").strip()[:320]
    return name, email


def _product(obj: dict) -> str:
    p = obj.get("product") if isinstance(obj.get("product"), dict) else {}
    return str(p.get("title") or p.get("name") or obj.get("product_id") or "")[:200]


def jobs(kind: str, obj: dict, business_id) -> list[tuple[str, str, dict]]:
    """The small jobs a Whop payment or membership starts: (task kind, title, input)."""
    from .connectors import whop as W

    ref = str(obj.get("id") or "")[:80]
    name, email = _who(obj)
    inp = {"whop_id": ref, "event": kind, "customer": name, "email": email,
           "product": _product(obj), "business_id": str(business_id) if business_id else None}
    amount = W.money_cents(obj.get("total")) if kind == "payment" else 0
    cur = W.money_currency(obj.get("total"), obj.get("currency")) if kind == "payment" else "usd"
    who = name or "the buyer"
    todo = ([("receipt_check", f"Check the receipt for {ref}"),
             ("sale_thanks", f"Thank {who}"), ("sale_onboard", f"Welcome {who}")]
            if kind == "payment" else [("sale_onboard", f"Welcome {who}")])
    return [(k, t[:200], {**inp, "amount_cents": amount, "currency": cur}) for k, t in todo]


def start(db, tenant_id, kind: str, obj: dict, business_id) -> uuid.UUID | None:
    """One run per payment / membership (idempotent on Whop's id)."""
    owner = _owner(db, tenant_id)
    ref = str(obj.get("id") or "")[:80]
    if owner is None or not ref:
        return None
    # three small runs, so both drafts wait for Steady side by side (not one after another)
    run = None
    for task_kind, title, inp in jobs(kind, obj, business_id):
        try:
            run, _ = create_run(db, tenant_id, owner, {
                "type": "REPORT", "objective": f"Whop {kind}: {title}"[:200],
                "idempotency_key": f"whop-loop-{ref}-{task_kind}"},
                first_task={"kind": task_kind, "title": title, "tool_scope": [],
                            "input": inp})
        except CommandError:
            return None
    if run is None:
        return None
    return run.id


def _money(c: int, cur: str = "usd") -> str:
    return f"${c / 100:,.2f}" if cur.lower() == "usd" else f"{c / 100:,.2f} {cur.upper()}"


def receipt_handler(ctx):
    """CFO · Payment Matcher: the sale is recorded exactly once, as Whop reported it."""
    from .signal import raise_interrupt
    from .worker import TaskResult

    inp = ctx.input or {}
    ref = f"whop:{inp['whop_id']}"
    with ctx.db_session() as db:
        rows = db.execute(select(RevenueEntry.amount_cents, RevenueEntry.currency).where(
            RevenueEntry.tenant_id == ctx.tenant_id, RevenueEntry.source == "whop",
            RevenueEntry.reference == ref, RevenueEntry.kind == "actual")).all()
        problem = ("not recorded" if not rows else "recorded more than once" if len(rows) > 1
                   else "zero or negative amount" if rows[0][0] <= 0 else "")
        biz = uuid.UUID(inp["business_id"]) if inp.get("business_id") else None
        if problem:
            raise_interrupt(db, ctx.tenant_id, biz, "weird_payment", ref,
                            f"Whop payment {inp['whop_id']}: {problem}",
                            {"whop_id": inp["whop_id"], "rows": len(rows)})
        db.commit()
    amount = rows[0][0] if rows else 0
    if not problem and amount != int(inp.get("amount_cents") or 0):
        problem = "amount differs from what Whop reported"
        with ctx.db_session() as db:
            biz = uuid.UUID(inp["business_id"]) if inp.get("business_id") else None
            raise_interrupt(db, ctx.tenant_id, biz, "weird_payment", ref,
                            f"Whop payment {inp['whop_id']}: {problem}",
                            {"whop_id": inp["whop_id"], "recorded": amount,
                             "reported": inp.get("amount_cents")})
            db.commit()
    return TaskResult({"receipt": problem or "ok", "amount_cents": amount, "reference": ref})


def _draft_and_ask(ctx, subject: str, text: str, what: str, must_keep=()):
    """Ask Steady with the full draft; send only after Steady's yes and only if email is
    LIVE. Claude writes the body when LIVE (ADR-090); the template otherwise."""
    from .connectors import email as E
    from .drafting import label, write
    from .policy import Action, Category
    from .worker import TaskResult

    inp = ctx.input or {}
    to = inp.get("email") or ""
    d = write(ctx, f"sale:{what}", purpose=f"{what} body to a real customer", template=text,
              facts={k: inp.get(k) for k in ("customer", "product", "amount_cents",
                                               "currency")},
              must_keep=list(must_keep))
    text = d["text"]
    ctx.authorize(Action(Category.OUTBOUND_CAMPAIGN,
                         f"{what} to {inp.get('customer') or to or 'the buyer'} "
                         f"<{to or 'no email from Whop'}>\nSubject: {subject}\n\n{text}"
                         f"\n\n---\n{label(d)}",
                         channel="email", target="whop_customers", always_ask=True))
    backend = E.email_backend()
    if backend is None or not to:
        return TaskResult({"approved": True, "sent": False, "subject": subject,
                           "reason": "email is MOCK: set RESEND_API_KEY and RESEND_FROM"
                           if backend is None else "Whop gave no email for this customer"})
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    mid = backend.send(to=to, subject=subject, text=text, from_addr=backend.default_from,
                       unsubscribe_url=f"{base}/console",
                       idempotency_key=f"{ctx.task_id}-{subject}"[:200])
    return TaskResult({"approved": True, "sent": True, "message_id": mid, "subject": subject})


def _brand(ctx) -> str:
    bid = (ctx.input or {}).get("business_id")
    if not bid:
        return "us"
    with ctx.db_session() as db:
        name = db.scalar(select(Business.name).where(Business.id == uuid.UUID(bid)))
        db.rollback()
    return name or "us"


def thanks_handler(ctx):
    """CRO · Success Manager: a thank-you draft built only from the real payment."""
    inp = ctx.input or {}
    first = (inp.get("customer") or "there").split(" ")[0]
    product = inp.get("product") or "your purchase"
    brand = _brand(ctx)
    origin = "" if brand in ("us", product) else f" from {brand}"
    text = (f"Hi {first},\n\nThank you for buying {product}{origin} "
            f"({_money(int(inp.get('amount_cents') or 0), inp.get('currency') or 'usd')}). "
            "Your receipt is in your Whop account.\n\nIf anything isn't right, just reply "
            "to this email and a person will help.")
    return _draft_and_ask(ctx, f"Thank you for your purchase, {first}", text, "thank-you email",
                          must_keep=[first, product])


def onboard_handler(ctx):
    """CRO · Onboarding: the welcome / access email draft."""
    inp = ctx.input or {}
    first = (inp.get("customer") or "there").split(" ")[0]
    product = inp.get("product") or "your membership"
    text = (f"Hi {first},\n\nWelcome to {product}! You can open everything from your Whop "
            "dashboard (whop.com/hub). If a community is included, your access is given "
            "automatically once your Discord or Telegram is linked in Whop.\n\nReply here "
            "with any question.")
    return _draft_and_ask(ctx, f"Welcome to {product}"[:120], text, "welcome email",
                          must_keep=[first, product])


def loop_stats(db, tenant_id) -> dict:
    """For Connections / tests: how many loop runs have started (real rows)."""
    from .models import WorkflowRun

    return {"runs": int(db.scalar(select(func.count()).select_from(WorkflowRun).where(
        WorkflowRun.tenant_id == tenant_id,
        WorkflowRun.idempotency_key.like("whop-loop-%"))) or 0)}

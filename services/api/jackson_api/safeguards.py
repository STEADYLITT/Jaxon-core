"""ADR-243: Steady's own safeguards for Jackson, set by the owner and read on every action.

What already guards every action (policy.py / governance.py, unchanged):
- public posts, outreach campaigns, payments, new accounts, production changes and
  sensitive data always need his yes; live trading is always refused;
- autonomy levels per business and per company agent; spend has to fit a run's budget;
- the Global Stop; append-only audit and ledger; every check logged as `policy.checked`.

What this adds, in his hands from the Console (owner only):
- blocked: categories Jackson may never do, even with an approval on file;
- always_ask: categories that wait for his yes every time, even inside a Launch he approved;
- max_single_spend_cents: any one spend or payment above it waits for his yes;
- daily_spend_cap_cents: spend that would take today's total past it waits for his yes;
- ai_monthly_cap_cents: a lower monthly AI cap than MODEL_MONTHLY_BUDGET_USD.

They only ever add caution. Nothing here can let through what policy.py would stop, and
the worker's database role can read this table but never change it.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .policy import Action, Category, Decision, Outcome

LABELS = {
    Category.READ: "reading and looking things up",
    Category.DRAFT: "writing drafts",
    Category.SIMULATION: "simulations and paper tests",
    Category.SANDBOX_CHANGE: "test-only changes",
    Category.SPEND: "spending money",
    Category.PUBLIC_POST: "public posts",
    Category.OUTBOUND_CAMPAIGN: "messages and emails to people",
    Category.PAYMENT: "payments",
    Category.ACCOUNT_CREATION: "opening accounts",
    Category.PRODUCTION_CHANGE: "changes to live sites and apps",
    Category.SENSITIVE_DATA: "using private data",
    Category.LIVE_TRADE: "live trading",
}
# Reading is how Jackson does anything at all; blocking it would only break him.
SETTABLE = tuple(c.value for c in Category if c is not Category.READ)
MONEY = (Category.SPEND, Category.PAYMENT)


def label(category: str) -> str:
    try:
        return LABELS[Category(category)]
    except ValueError:
        return category


def tz() -> ZoneInfo:
    return ZoneInfo(os.environ.get("JACKSON_TZ", "America/New_York"))


def load(db: Session, tenant_id: uuid.UUID):
    from .models import Safeguards

    return db.get(Safeguards, tenant_id)


def as_dict(row) -> dict:
    return {
        "blocked": list(row.blocked or []) if row else [],
        "always_ask": list(row.always_ask or []) if row else [],
        "max_single_spend_cents": row.max_single_spend_cents if row else None,
        "daily_spend_cap_cents": row.daily_spend_cap_cents if row else None,
        "ai_monthly_cap_cents": row.ai_monthly_cap_cents if row else None,
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
        "choices": [{"category": c, "label": label(c)} for c in SETTABLE],
    }


def spent_today_cents(db: Session, tenant_id: uuid.UUID) -> int:
    """Money held or spent since midnight his time: reservations minus releases."""
    from .models import LedgerEntry

    start = datetime.now(tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = dict(db.execute(
        select(LedgerEntry.kind, func.coalesce(func.sum(LedgerEntry.amount_cents), 0))
        .where(LedgerEntry.tenant_id == tenant_id, LedgerEntry.created_at >= start)
        .group_by(LedgerEntry.kind)).all())
    return max(int(rows.get("reserve", 0)) - int(rows.get("release", 0)), 0)


def check(db: Session, tenant_id: uuid.UUID, action: Action, approved: bool) -> Decision | None:
    """His rule that decides this action, or None when his rules have nothing to add."""
    g = load(db, tenant_id)
    if g is None:
        return None
    cat = str(action.category)
    if cat in (g.blocked or []):
        return Decision(Outcome.DENY, f"you blocked {label(cat)} in Safeguards")
    if approved:
        return None
    if cat in (g.always_ask or []):
        return Decision(Outcome.REQUIRE_APPROVAL,
                        f"you set {label(cat)} to always ask you (Safeguards)")
    if action.category in MONEY and action.amount_cents > 0:
        cap = g.max_single_spend_cents
        if cap is not None and action.amount_cents > cap:
            return Decision(Outcome.REQUIRE_APPROVAL,
                            f"${action.amount_cents / 100:,.2f} is over your "
                            f"${cap / 100:,.2f} limit for one spend (Safeguards)")
        day = g.daily_spend_cap_cents
        if day is not None:
            today = spent_today_cents(db, tenant_id)
            if today + action.amount_cents > day:
                return Decision(Outcome.REQUIRE_APPROVAL,
                                f"this would take today's spend to "
                                f"${(today + action.amount_cents) / 100:,.2f}, over your "
                                f"${day / 100:,.2f} daily cap (Safeguards)")
    return None


def ai_cap_micros(db: Session, tenant_id: uuid.UUID, env_micros: int) -> int:
    """The monthly AI cap: his Safeguards cap when it is lower than the Railway one."""
    g = load(db, tenant_id)
    if g is None or g.ai_monthly_cap_cents is None:
        return env_micros
    return min(env_micros, g.ai_monthly_cap_cents * 10_000)


def save(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None, data: dict):
    from .models import Safeguards
    from .runs import CommandError

    for k in ("blocked", "always_ask"):
        bad = [c for c in data.get(k) or [] if c not in SETTABLE]
        if bad:
            raise CommandError(422, "unknown_category", f"not a category you can set: {bad}")
    for k in ("max_single_spend_cents", "daily_spend_cap_cents", "ai_monthly_cap_cents"):
        v = data.get(k)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            raise CommandError(422, "bad_amount", f"{k} must be a whole number of cents, 0 or more")
    row = db.get(Safeguards, tenant_id)
    before = as_dict(row)
    if row is None:
        row = Safeguards(tenant_id=tenant_id)
        db.add(row)
    for k in ("blocked", "always_ask"):
        if k in data:
            setattr(row, k, sorted(set(data[k] or [])))
    for k in ("max_single_spend_cents", "daily_spend_cap_cents", "ai_monthly_cap_cents"):
        if k in data:
            setattr(row, k, data[k])
    row.updated_by = user_id
    db.flush()
    return row, before


def decision_log(db: Session, tenant_id: uuid.UUID, limit: int = 100) -> list[dict]:
    """Every recent decision in plain words: policy checks, approvals decided, model calls,
    fallbacks and Safeguards changes, newest first. From real rows only."""
    from .models import Approval, AuditEvent, RunEvent

    limit = max(1, min(limit, 500))
    out: list[dict] = []
    for ev in db.scalars(select(RunEvent).where(
            RunEvent.tenant_id == tenant_id,
            RunEvent.type.in_(("policy.checked", "model.called", "model.fallback")))
            .order_by(RunEvent.created_at.desc()).limit(limit)):
        d = ev.data or {}
        if ev.type == "policy.checked":
            what = (f"{d.get('outcome')}: {label(d.get('category', ''))}"
                    + (f" ${int(d.get('amount_cents') or 0) / 100:,.2f}"
                       if d.get("amount_cents") else "") + f". {d.get('reason', '')}")
        elif ev.type == "model.called":
            what = (f"AI call: {d.get('model')} ({d.get('mode')}), "
                    f"${int(d.get('cost_usd_micros') or 0) / 1e6:.4f}. {d.get('route', '')}")
        else:
            what = f"AI fallback from {d.get('from')}: {d.get('reason', '')}"
        out.append({"at": ev.created_at.isoformat(), "kind": ev.type,
                    "run_id": str(ev.run_id), "what": what.strip()})
    def first_line(text: str | None) -> str:
        return (text or "").splitlines()[0][:140] if text else ""

    for a in db.scalars(select(Approval).where(
            Approval.tenant_id == tenant_id, Approval.decided_at.is_not(None))
            .order_by(Approval.decided_at.desc()).limit(limit)):
        out.append({"at": a.decided_at.isoformat(), "kind": f"approval.{a.status}",
                    "run_id": str(a.run_id),
                    "what": f"You {a.status} {label(a.category)}: {first_line(a.description)}"})
    for e in db.scalars(select(AuditEvent).where(
            AuditEvent.tenant_id == tenant_id, AuditEvent.action == "safeguards.changed")
            .order_by(AuditEvent.created_at.desc()).limit(limit)):
        out.append({"at": e.created_at.isoformat(), "kind": "safeguards.changed",
                    "run_id": None, "what": "Safeguards changed"})
    out.sort(key=lambda r: r["at"], reverse=True)
    return out[:limit]

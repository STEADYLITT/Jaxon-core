"""Signal server (ADR-068): support tickets, invoices, refund requests, and the six
interrupts that are the only things that reach Steady.

Revision ID: 0031_signal
Revises: 0030_company
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0031_signal"
down_revision = "0030_company"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON {table} TO {WORKER} "
               f"USING (true) WITH CHECK (true)")


def _base() -> list:
    return [sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False,
                      index=True),
            sa.Column("business_id", sa.Uuid(), sa.ForeignKey("businesses.id"))]


def _times() -> list:
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                      nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                      nullable=False)]


def upgrade() -> None:
    op.create_table(
        "tickets", *_base(),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("contacts.id")),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("from_address", sa.String(320), nullable=False, server_default=""),
        sa.Column("subject", sa.String(300), nullable=False, server_default=""),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("mood", sa.String(8), nullable=False, server_default="calm"),
        sa.Column("mood_reasons", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("routed_to", sa.String(48)),
        *_times(),
        sa.CheckConstraint("channel IN ('email','sms','discord','telegram','web','manual')",
                           name="ck_ticket_channel"),
        sa.CheckConstraint("status IN ('open','answered','closed')", name="ck_ticket_status"),
        sa.CheckConstraint("mood IN ('calm','upset','angry')", name="ck_ticket_mood"),
    )
    op.execute(f"GRANT SELECT, INSERT ON tickets TO {APP}")
    op.execute(f"GRANT UPDATE (status, business_id, contact_id, routed_to, updated_at) "
               f"ON tickets TO {APP}")
    op.execute(f"GRANT SELECT ON tickets TO {WORKER}")
    op.execute(f"GRANT UPDATE (business_id, contact_id, routed_to, updated_at) ON tickets "
               f"TO {WORKER}")
    _rls("tickets")

    op.create_table(
        "invoices", *_base(),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("contacts.id")),
        sa.Column("number", sa.String(32), nullable=False),
        sa.Column("customer", sa.String(200), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("status", sa.String(8), nullable=False, server_default="draft"),
        sa.Column("issued_at", sa.DateTime(timezone=True)),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("reminders_sent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_reminded_at", sa.DateTime(timezone=True)),
        *_times(),
        sa.CheckConstraint("amount_cents > 0", name="ck_invoice_amount"),
        sa.CheckConstraint("status IN ('draft','sent','paid','void')", name="ck_invoice_status"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_invoice_number"),
    )
    op.execute(f"GRANT SELECT, INSERT ON invoices TO {APP}")
    op.execute(f"GRANT UPDATE (status, issued_at, due_at, paid_at, updated_at) ON invoices "
               f"TO {APP}")
    op.execute(f"GRANT SELECT ON invoices TO {WORKER}")
    op.execute(f"GRANT UPDATE (reminders_sent, last_reminded_at, updated_at) ON invoices "
               f"TO {WORKER}")
    _rls("invoices")

    op.create_table(
        "refund_requests", *_base(),
        sa.Column("contact_id", sa.Uuid(), sa.ForeignKey("contacts.id")),
        sa.Column("customer", sa.String(200), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("reference", sa.String(300), nullable=False, server_default=""),
        sa.Column("status", sa.String(10), nullable=False, server_default="requested"),
        sa.Column("decided_by", sa.Uuid(), sa.ForeignKey("users.id")),
        *_times(),
        sa.CheckConstraint("amount_cents > 0", name="ck_refund_amount"),
        sa.CheckConstraint("status IN ('requested','approved','rejected','refunded')",
                           name="ck_refund_status"),
    )
    op.execute(f"GRANT SELECT, INSERT ON refund_requests TO {APP}")
    op.execute(f"GRANT UPDATE (status, decided_by, updated_at) ON refund_requests TO {APP}")
    op.execute(f"GRANT SELECT ON refund_requests TO {WORKER}")
    op.execute(f"GRANT UPDATE (status, updated_at) ON refund_requests TO {WORKER}")
    _rls("refund_requests")

    op.create_table(
        "interrupts", *_base(),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("subject_ref", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("facts", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("resolved_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("note", sa.Text()),
        *_times(),
        sa.CheckConstraint("kind IN ('hot_lead','angry_customer','invoice_late_30',"
                           "'weird_payment','refund_over_limit','ai_credits_low')",
                           name="ck_interrupt_kind"),
        sa.CheckConstraint("status IN ('open','resolved')", name="ck_interrupt_status"),
        sa.UniqueConstraint("tenant_id", "kind", "subject_ref", name="uq_interrupt_subject"),
    )
    op.execute(f"GRANT SELECT ON interrupts TO {APP}")
    op.execute(f"GRANT UPDATE (status, resolved_by, resolved_at, note, updated_at) "
               f"ON interrupts TO {APP}")
    op.execute(f"GRANT SELECT, INSERT ON interrupts TO {WORKER}")  # raised, never resolved
    _rls("interrupts")


def downgrade() -> None:
    for t in ("interrupts", "refund_requests", "invoices", "tickets"):
        op.execute(f"DROP TABLE {t}")

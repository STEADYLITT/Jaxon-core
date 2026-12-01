"""The webhook log (ADR-099): every call to a Jackson webhook (signature OK or failed,
the reason, the event type and what Jackson did with it), so Steady sees the last one
arrive and why a call was refused.

Revision ID: 0035_webhook_receipts
Revises: 0034_whop_people
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0035_webhook_receipts"
down_revision = "0034_whop_people"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "webhook_receipts",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False,
                  index=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("event_type", sa.String(64)),
        sa.Column("event_id", sa.String(128)),
        sa.Column("signature_ok", sa.Boolean(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(300)),
        sa.Column("result", sa.String(300)),
        sa.Column("test", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(f"GRANT SELECT, INSERT ON webhook_receipts TO {APP}")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE webhook_receipts_id_seq TO {APP}")
    op.execute(f"GRANT SELECT ON webhook_receipts TO {WORKER}")
    op.execute("ALTER TABLE webhook_receipts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE webhook_receipts FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON webhook_receipts "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON webhook_receipts TO {WORKER} "
               f"USING (true) WITH CHECK (true)")



def downgrade() -> None:
    op.execute("DROP TABLE webhook_receipts")

"""Rhythm (ADR-069): the Brain's weekly plan per company: goals and tasks for each chief,
from that week's real numbers (live model only; never invented).

Revision ID: 0032_weekly_plans
Revises: 0031_signal
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0032_weekly_plans"
down_revision = "0031_signal"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "weekly_plans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False,
                  index=True),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("businesses.id"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("mode", sa.String(8), nullable=False),
        sa.Column("numbers", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("plan", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("status IN ('ready','skipped')", name="ck_weekly_plan_status"),
        sa.UniqueConstraint("business_id", "week_start", name="uq_weekly_plan"),
    )
    op.execute(f"GRANT SELECT ON weekly_plans TO {APP}")
    op.execute(f"GRANT SELECT, INSERT ON weekly_plans TO {WORKER}")
    op.execute("ALTER TABLE weekly_plans ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE weekly_plans FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON weekly_plans "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON weekly_plans TO {WORKER} "
               f"USING (true) WITH CHECK (true)")


def downgrade() -> None:
    op.execute("DROP TABLE weekly_plans")

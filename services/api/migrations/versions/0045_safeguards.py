"""ADR-243: Steady's own safeguards for Jackson (blocked actions, always-ask, spend caps,
AI monthly cap). One row per workspace, owner-set; the worker may only read it.

Revision ID: 0045_safeguards
Revises: 0044_area_logins
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0045_safeguards"
down_revision = "0044_area_logins"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "safeguards",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("blocked", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        sa.Column("always_ask", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'[]'::jsonb")),
        sa.Column("max_single_spend_cents", sa.Integer()),
        sa.Column("daily_spend_cap_cents", sa.Integer()),
        sa.Column("ai_monthly_cap_cents", sa.Integer()),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("max_single_spend_cents IS NULL OR max_single_spend_cents >= 0",
                           name="ck_safeguards_single"),
        sa.CheckConstraint("daily_spend_cap_cents IS NULL OR daily_spend_cap_cents >= 0",
                           name="ck_safeguards_daily"),
        sa.CheckConstraint("ai_monthly_cap_cents IS NULL OR ai_monthly_cap_cents >= 0",
                           name="ck_safeguards_ai"),
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON safeguards TO {APP}")
    op.execute(f"GRANT SELECT ON safeguards TO {WORKER}")  # the worker can never loosen them
    op.execute("ALTER TABLE safeguards ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE safeguards FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON safeguards "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON safeguards TO {WORKER} USING (true)")


def downgrade() -> None:
    op.drop_table("safeguards")

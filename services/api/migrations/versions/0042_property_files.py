"""Property files (ADR-206): photos, PDFs and other papers Steady uploads for a property,
stored in Postgres (no outside storage service). Insert and read only for the app; the
worker reads them to draft the rehab scope from photos. Removal marks the row removed.

Revision ID: 0042_property_files
Revises: 0041_campaign_needs_yes
Create Date: 2026-12-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0042_property_files"
down_revision = "0041_campaign_needs_yes"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "property_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False,
                  index=True),
        sa.Column("property_id", sa.String(32), nullable=False, index=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("media_type", sa.String(64), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("note", sa.String(300)),
        sa.Column("removed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("kind IN ('photo','pdf','other')", name="ck_property_file_kind"),
        sa.CheckConstraint("size > 0 AND size <= 10485760", name="ck_property_file_size"),
    )
    op.execute(f"GRANT SELECT, INSERT ON property_files TO {APP}")
    op.execute(f"GRANT UPDATE (removed) ON property_files TO {APP}")
    op.execute(f"GRANT SELECT ON property_files TO {WORKER}")
    op.execute("ALTER TABLE property_files ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE property_files FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON property_files "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON property_files TO {WORKER} "
               f"USING (true) WITH CHECK (true)")


def downgrade() -> None:
    op.execute("DROP TABLE property_files")

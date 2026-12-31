"""ADR-265: Jackson's browsers on Steady's own computer. One linked computer at a time, by a
hashed key, and one row saying what the four windows do and whether they should be running.

The worker has no rights on either table.

Revision ID: 0049_jarvis_browsers
Revises: 0048_jarvis_launch
Create Date: 2026-12-31
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049_jarvis_browsers"
down_revision = "0048_jarvis_launch"
branch_labels = None
depends_on = None

APP = "jackson_app"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def _when(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True))


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def _json(name: str, empty: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(), nullable=False,
                     server_default=sa.text(f"'{empty}'::jsonb"))


def upgrade() -> None:
    op.create_table(
        "jarvis_devices",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(60)), sa.Column("code_hash", sa.String(64)),
        _when("code_until"), sa.Column("key_hash", sa.String(64)), _when("last_seen"),
        _when("revoked_at"), _json("info", "{}"), _json("state", "{}"), _now("created_at"),
    )
    op.create_index("ix_jarvis_devices_tenant", "jarvis_devices", ["tenant_id", "created_at"])
    op.create_table(
        "jarvis_browsers",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        _json("sites", "[]"), _json("windows", "[]"), sa.Column("tv", sa.Integer()),
        sa.Column("record", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("show_id", sa.Uuid()), _when("show_at"),
        sa.Column("show_records", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("signin", postgresql.JSONB(none_as_null=True)),
        sa.Column("updated_by", sa.Uuid()), _now("updated_at"),
    )
    for t in ("jarvis_devices", "jarvis_browsers"):
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {t} TO {APP}")
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} "
                   f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")


def downgrade() -> None:
    op.drop_table("jarvis_browsers")
    op.drop_table("jarvis_devices")

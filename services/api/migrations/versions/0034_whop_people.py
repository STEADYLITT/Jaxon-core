"""Whop people (ADR-098): whop_members gains the member's name and username exactly as
Whop sends them, and their purchase history (paid payments: product, amount, when).
Shown only to the owner.

Revision ID: 0034_whop_people
Revises: 0033_remove_trading
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0034_whop_people"
down_revision = "0033_remove_trading"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("whop_members", sa.Column("name", sa.String(120)))
    op.add_column("whop_members", sa.Column("username", sa.String(120)))
    op.add_column("whop_members", sa.Column("purchases", postgresql.JSONB(), nullable=False,
                                            server_default="[]"))
    op.add_column("whop_members", sa.Column("last_paid_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for c in ("last_paid_at", "purchases", "username", "name"):
        op.drop_column("whop_members", c)

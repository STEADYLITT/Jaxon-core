"""ADR-141: where each business sells (businesses.sells_on).

Revision ID: 0037_sells_on
Revises: 0036_operating
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0037_sells_on"
down_revision = "0036_operating"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("sells_on", sa.String(16), nullable=True))
    op.create_check_constraint("ck_business_sells_on", "businesses",
                               "sells_on IS NULL OR sells_on IN ('whop', 'shopify', 'stripe')")


def downgrade() -> None:
    op.drop_constraint("ck_business_sells_on", "businesses", type_="check")
    op.drop_column("businesses", "sells_on")

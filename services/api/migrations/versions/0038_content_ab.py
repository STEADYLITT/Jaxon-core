"""ADR-147: an A/B variant per post draft (content_items.ab).

{"chosen": "A"|"B", "a": {"angle", "hook"}, "b": {"angle", "hook", "body"}, "checks": [...]}
The other version's full text lives in b.body; swapping is an API action that clears any
approval (like any edit), so the worker still can't get unapproved words posted.

Revision ID: 0038_content_ab
Revises: 0037_sells_on
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0038_content_ab"
down_revision = "0037_sells_on"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_items", sa.Column("ab", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("content_items", "ab")

"""ADR-153: the stop rule is enforced by the hourly Track B check, which runs as the worker.
It may mark a business stopped (status, and the updated_at that goes with it) and nothing
else: no other column, no insert, no delete.

Revision ID: 0039_stop_rule
Revises: 0038_content_ab
Create Date: 2026-12-05
"""

from alembic import op

revision = "0039_stop_rule"
down_revision = "0038_content_ab"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT UPDATE (status, updated_at) ON businesses TO jackson_worker")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (status, updated_at) ON businesses FROM jackson_worker")

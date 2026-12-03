"""ADR-136: goal ancestry (workflow_runs.parent_run_id) and playbook memories
(memory_records kind 'playbook').

Revision ID: 0036_operating
Revises: 0035_webhook_receipts
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0036_operating"
down_revision = "0035_webhook_receipts"
branch_labels = None
depends_on = None

KINDS_OLD = ("'preference', 'business_fact', 'decision', 'project_state', 'tool_result', "
             "'lesson'")
KINDS_NEW = KINDS_OLD + ", 'playbook'"


def upgrade() -> None:
    op.add_column("workflow_runs", sa.Column("parent_run_id", sa.Uuid(),
                                             sa.ForeignKey("workflow_runs.id"), nullable=True))
    op.create_index("ix_workflow_runs_parent", "workflow_runs", ["parent_run_id"])
    op.drop_constraint("ck_memory_kind", "memory_records", type_="check")
    op.create_check_constraint("ck_memory_kind", "memory_records", f"kind IN ({KINDS_NEW})")


def downgrade() -> None:
    op.execute("DELETE FROM memory_records WHERE kind = 'playbook'")
    op.drop_constraint("ck_memory_kind", "memory_records", type_="check")
    op.create_check_constraint("ck_memory_kind", "memory_records", f"kind IN ({KINDS_OLD})")
    op.drop_index("ix_workflow_runs_parent", "workflow_runs")
    op.drop_column("workflow_runs", "parent_run_id")

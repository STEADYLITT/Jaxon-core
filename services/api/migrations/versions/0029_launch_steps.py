"""Ventures (ADR-063): a Launch's ordered plan steps, run by Jackson after one approval.

Revision ID: 0029_launch_steps
Revises: 0028_follower_snapshots
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0029_launch_steps"
down_revision = "0028_follower_snapshots"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
STATUSES = "('pending','running','done','failed','waiting_human','skipped')"


def upgrade() -> None:
    op.create_table(
        "launch_steps",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("launch_id", sa.Uuid(), sa.ForeignKey("launches.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("ask", sa.Text()),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id")),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint(f"status IN {STATUSES}", name="ck_launch_step_status"),
        sa.UniqueConstraint("launch_id", "seq", name="uq_launch_step_seq"),
    )
    op.create_index("ix_launch_steps_tenant_id", "launch_steps", ["tenant_id"])
    op.create_index("ix_launch_steps_launch_id", "launch_steps", ["launch_id"])
    # The owner's API writes a proposal's steps and marks a human step done; the worker
    # only moves steps along and records results. Nobody edits a step's kind or params.
    op.execute(f"GRANT SELECT, INSERT ON launch_steps TO {APP}")
    op.execute(f"GRANT UPDATE (status, ask, result, done_at, updated_at) ON launch_steps "
               f"TO {APP}")
    op.execute(f"GRANT SELECT ON launch_steps TO {WORKER}")
    op.execute(f"GRANT UPDATE (status, ask, task_id, result, done_at, updated_at) "
               f"ON launch_steps TO {WORKER}")
    op.execute("ALTER TABLE launch_steps ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE launch_steps FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON launch_steps "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON launch_steps TO {WORKER} "
               f"USING (true) WITH CHECK (true)")


def downgrade() -> None:
    op.execute("DROP TABLE launch_steps")

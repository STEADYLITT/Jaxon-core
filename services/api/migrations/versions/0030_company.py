"""Business operating model (ADR-067): per-company agent autonomy set by the owner, and
each company's knowledge layer (/company /brand /offer /sales /operations /finance
/compliance /reporting).

Revision ID: 0030_company
Revises: 0029_launch_steps
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "0030_company"
down_revision = "0029_launch_steps"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
FOLDERS = "('company','brand','offer','sales','operations','finance','compliance','reporting')"


def _rls(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON {table} "
               f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"CREATE POLICY worker_access ON {table} TO {WORKER} "
               f"USING (true) WITH CHECK (true)")


def _times() -> list:
    return [sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                      nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                      nullable=False)]


def upgrade() -> None:
    op.create_table(
        "company_agents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("businesses.id"), nullable=False),
        sa.Column("key", sa.String(48), nullable=False),
        sa.Column("autonomy", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        *_times(),
        sa.CheckConstraint("autonomy BETWEEN 0 AND 3", name="ck_company_agent_autonomy"),
        sa.UniqueConstraint("business_id", "key", name="uq_company_agent"),
    )
    op.create_index("ix_company_agents_tenant_id", "company_agents", ["tenant_id"])
    op.execute(f"GRANT SELECT, INSERT ON company_agents TO {APP}")
    op.execute(f"GRANT UPDATE (autonomy, updated_by, updated_at) ON company_agents TO {APP}")
    op.execute(f"GRANT SELECT ON company_agents TO {WORKER}")  # agents never raise their own
    _rls("company_agents")

    op.create_table(
        "knowledge_docs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("businesses.id"), nullable=False),
        sa.Column("folder", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
        sa.Column("written_by", sa.String(48), nullable=False),  # "steady" or an agent key
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        *_times(),
        sa.CheckConstraint(f"folder IN {FOLDERS}", name="ck_knowledge_folder"),
        sa.UniqueConstraint("business_id", "folder", "title", name="uq_knowledge_doc"),
    )
    op.create_index("ix_knowledge_docs_tenant_id", "knowledge_docs", ["tenant_id"])
    op.create_index("ix_knowledge_docs_business_id", "knowledge_docs", ["business_id"])
    op.execute(f"GRANT SELECT, INSERT, DELETE ON knowledge_docs TO {APP}")
    op.execute(f"GRANT UPDATE (title, body, written_by, updated_by, updated_at) "
               f"ON knowledge_docs TO {APP}")
    op.execute(f"GRANT SELECT, INSERT ON knowledge_docs TO {WORKER}")
    op.execute(f"GRANT UPDATE (body, written_by, updated_at) ON knowledge_docs TO {WORKER}")
    _rls("knowledge_docs")


def downgrade() -> None:
    op.execute("DROP TABLE knowledge_docs")
    op.execute("DROP TABLE company_agents")

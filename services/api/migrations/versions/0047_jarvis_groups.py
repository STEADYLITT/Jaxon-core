"""ADR-262: Jarvis remembers. Groups, saved conversations, asks filed into a group, and the
pieces of work each group shows. Owner's rows only; the worker has no rights on them.

Revision ID: 0047_jarvis_groups
Revises: 0046_linkedin_channel
Create Date: 2026-12-31
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0047_jarvis_groups"
down_revision = "0046_linkedin_channel"
branch_labels = None
depends_on = None

APP = "jackson_app"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"
TABLES = ("jarvis_groups", "jarvis_asks", "jarvis_messages", "jarvis_work", "jarvis_settings")


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def _tenant() -> sa.Column:
    return sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False)


def _group(name: str) -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey("jarvis_groups.id"))


def _json(name: str, default: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(), nullable=False,
                     server_default=sa.text(f"'{default}'::jsonb"))


def upgrade() -> None:
    op.create_table(
        "jarvis_groups",
        sa.Column("id", sa.Uuid(), primary_key=True), _tenant(),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("business_id", sa.Uuid(), sa.ForeignKey("businesses.id")),
        _json("words", "[]"),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        sa.UniqueConstraint("tenant_id", "key", name="uq_jarvis_group_key"),
        sa.CheckConstraint("kind IN ('work','company')", name="ck_jarvis_group_kind"),
    )
    op.create_table(
        "jarvis_asks",
        sa.Column("id", sa.Uuid(), primary_key=True), _tenant(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        _group("work_group_id"), _group("company_group_id"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="saved"),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("workflow_runs.id")),
        _ts("created_at"), _ts("updated_at"),
        sa.CheckConstraint("status IN ('saved','started','done','dropped')",
                           name="ck_jarvis_ask_status"),
        sa.CheckConstraint("status <> 'started' OR run_id IS NOT NULL",
                           name="ck_jarvis_ask_started"),
    )
    op.create_index("ix_jarvis_asks_tenant", "jarvis_asks", ["tenant_id", "created_at"])
    op.create_table(
        "jarvis_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True), _tenant(),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        _group("group_id"),
        sa.Column("who", sa.String(8), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        _json("meta", "{}"),
        sa.Column("client_id", sa.String(64)),
        _ts("created_at"),
        sa.CheckConstraint("who IN ('me','jarvis')", name="ck_jarvis_message_who"),
        sa.UniqueConstraint("tenant_id", "user_id", "client_id", "who",
                            name="uq_jarvis_message_client"),
    )
    op.create_index("ix_jarvis_messages_place", "jarvis_messages",
                    ["tenant_id", "user_id", "group_id", "id"])
    op.create_table(
        "jarvis_work",
        sa.Column("id", sa.Uuid(), primary_key=True), _tenant(),
        _group("work_group_id"), _group("company_group_id"),
        sa.Column("external_key", sa.String(120), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("film_title", sa.String(200)),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("steps_done", sa.Integer()), sa.Column("steps_total", sa.Integer()),
        sa.Column("about", sa.Text()), sa.Column("needs", sa.Text()),
        sa.Column("link", sa.String(500)),
        sa.Column("source", sa.String(80), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True)),
        _ts("checked_at"),
        sa.UniqueConstraint("tenant_id", "external_key", name="uq_jarvis_work_key"),
        sa.CheckConstraint("state IN ('not_started','building','waiting','finished')",
                           name="ck_jarvis_work_state"),
        sa.CheckConstraint("(steps_done IS NULL) = (steps_total IS NULL) AND "
                           "(steps_done IS NULL OR (steps_done >= 0 AND steps_total > 0 "
                           "AND steps_done <= steps_total))", name="ck_jarvis_work_steps"),
        sa.CheckConstraint("link IS NULL OR link LIKE 'https://%'", name="ck_jarvis_work_link"),
    )
    op.create_table(
        "jarvis_settings",
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), primary_key=True),
        _json("names", "[]"),  # filming view: [{"match": [...], "say": "a client"}]
        sa.Column("updated_by", sa.Uuid()), _ts("updated_at"),
    )
    for t in TABLES:
        grant = "SELECT, INSERT, UPDATE" + (", DELETE" if t == "jarvis_messages" else "")
        op.execute(f"GRANT {grant} ON {t} TO {APP}")
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} "
                   f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"GRANT USAGE ON SEQUENCE jarvis_messages_id_seq TO {APP}")


def downgrade() -> None:
    for t in ("jarvis_settings", "jarvis_work", "jarvis_messages", "jarvis_asks",
              "jarvis_groups"):
        op.drop_table(t)

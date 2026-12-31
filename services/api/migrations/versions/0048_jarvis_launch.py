"""ADR-263/264: the launch line. Email campaigns lined up from Instantly, held boxes, what was
read back before each okay, spending limits with a hashed phrase, and Google as an ad platform.

The worker may read a lined-up email and mark it started or paused. It has no rights at all
on holds, read-backs or the spending limits.

Revision ID: 0048_jarvis_launch
Revises: 0047_jarvis_groups
Create Date: 2026-12-31
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0048_jarvis_launch"
down_revision = "0047_jarvis_groups"
branch_labels = None
depends_on = None

APP, WORKER = "jackson_app", "jackson_worker"
TENANT_PREDICATE = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)


def _ref(name: str, to: str, null: bool = False, **kw) -> sa.Column:
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(f"{to}.id"), nullable=null, **kw)


def _json(name: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(), nullable=False,
                     server_default=sa.text("'[]'::jsonb"))


def _cents(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=False, server_default="0")


def upgrade() -> None:
    op.drop_constraint("ck_ad_platform", "ad_campaigns", type_="check")
    op.create_check_constraint("ck_ad_platform", "ad_campaigns",
                               "platform IN ('meta','tiktok','google')")
    op.create_table(
        "jarvis_emails",
        sa.Column("id", sa.Uuid(), primary_key=True), _ref("tenant_id", "tenants"),
        _ref("business_id", "businesses"),
        sa.Column("campaign_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("people", sa.Integer(), nullable=False),
        sa.Column("daily_limit", sa.Integer()), _json("words"),
        sa.Column("seen", sa.String(64), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="ready"),
        _ref("added_by", "users"), _ts("created_at"), _ts("updated_at"),
        sa.UniqueConstraint("tenant_id", "campaign_id", name="uq_jarvis_email_campaign"),
        sa.CheckConstraint("status IN ('ready','started','paused','removed')",
                           name="ck_jarvis_email_status"),
    )
    op.create_table(
        "jarvis_holds",
        _ref("tenant_id", "tenants", primary_key=True),
        _ref("business_id", "businesses", primary_key=True),
        sa.Column("box", sa.String(40), primary_key=True),
        _ref("held_by", "users"), _ts("created_at"),
    )
    op.create_table(
        "jarvis_readbacks",
        sa.Column("id", sa.Uuid(), primary_key=True), _ref("tenant_id", "tenants"),
        _ref("business_id", "businesses"), _ref("user_id", "users"), _json("items"),
        sa.Column("seen", sa.String(64), nullable=False),
        sa.Column("spoken", sa.Text(), nullable=False),
        _cents("day_cents"), _cents("max_cents"),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)), _json("results"), _ts("created_at"),
        sa.CheckConstraint("status IN ('open','used','stopped')",
                           name="ck_jarvis_readback_status"),
    )
    op.create_index("ix_jarvis_readbacks_open", "jarvis_readbacks",
                    ["tenant_id", "business_id", "created_at"])
    op.create_table(
        "jarvis_spend",
        _ref("tenant_id", "tenants", primary_key=True),
        _cents("day_cents"), _cents("total_cents"),
        sa.Column("phrase_salt", sa.String(64)), sa.Column("phrase_hash", sa.String(128)),
        sa.Column("phrase_words", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("tries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("updated_by", sa.Uuid()), _ts("updated_at"),
        sa.CheckConstraint("day_cents >= 0 AND total_cents >= day_cents",
                           name="ck_jarvis_spend_limits"),
    )
    for t in ("jarvis_emails", "jarvis_holds", "jarvis_readbacks", "jarvis_spend"):
        grant = "SELECT, INSERT, UPDATE" + (", DELETE" if t == "jarvis_holds" else "")
        op.execute(f"GRANT {grant} ON {t} TO {APP}")
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolation ON {t} "
                   f"USING ({TENANT_PREDICATE}) WITH CHECK ({TENANT_PREDICATE})")
    op.execute(f"GRANT SELECT, UPDATE (status, updated_at) ON jarvis_emails TO {WORKER}")
    op.execute(f"CREATE POLICY worker_access ON jarvis_emails TO {WORKER} "
               "USING (true) WITH CHECK (true)")


def downgrade() -> None:
    for t in ("jarvis_spend", "jarvis_readbacks", "jarvis_holds", "jarvis_emails"):
        op.drop_table(t)
    op.execute("DELETE FROM ad_campaigns WHERE platform = 'google'")
    op.drop_constraint("ck_ad_platform", "ad_campaigns", type_="check")
    op.create_check_constraint("ck_ad_platform", "ad_campaigns",
                               "platform IN ('meta','tiktok')")

"""ADR-224: a membership role for an area login. `realestate` works the real estate pipeline
and nothing else in the workspace (deps + areas.py enforce what it may call).

Revision ID: 0044_area_logins
Revises: 0043_re_public_record
Create Date: 2026-12-11
"""

from alembic import op

revision = "0044_area_logins"
down_revision = "0043_re_public_record"
branch_labels = None
depends_on = None

OLD = ("owner", "admin", "member", "viewer")
NEW = OLD + ("realestate",)


def upgrade() -> None:
    op.drop_constraint("ck_membership_role", "memberships", type_="check")
    op.create_check_constraint("ck_membership_role", "memberships", f"role IN {NEW}")


def downgrade() -> None:
    op.execute("UPDATE memberships SET status = 'inactive', role = 'viewer' "
               "WHERE role = 'realestate'")
    op.drop_constraint("ck_membership_role", "memberships", type_="check")
    op.create_check_constraint("ck_membership_role", "memberships", f"role IN {OLD}")

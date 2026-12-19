"""LinkedIn posts are content drafts that wait in Preview like every other post. A launch's
plan can ask for a LinkedIn post (the no-ad-budget audit, Dec 18) and the draft failed on
the channel check, so the step stopped with nothing saved.

Revision ID: 0046_linkedin_channel
Revises: 0045_safeguards
Create Date: 2026-12-18
"""

from alembic import op

revision = "0046_linkedin_channel"
down_revision = "0045_safeguards"
branch_labels = None
depends_on = None

OLD = ("instagram", "tiktok", "youtube_shorts", "x", "facebook", "email", "blog",
       "reddit", "discord", "telegram")
NEW = OLD + ("linkedin",)


def upgrade() -> None:
    op.drop_constraint("ck_content_channel", "content_items", type_="check")
    op.create_check_constraint("ck_content_channel", "content_items", f"channel IN {NEW}")


def downgrade() -> None:
    op.execute("DELETE FROM content_items WHERE channel = 'linkedin'")
    op.drop_constraint("ck_content_channel", "content_items", type_="check")
    op.create_check_constraint("ck_content_channel", "content_items", f"channel IN {OLD}")

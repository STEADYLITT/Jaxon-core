"""ADR-165: Reddit posts, Discord/Telegram announcements, the community welcome and the
promo bot's words are content drafts that wait in Preview like every other post.

Revision ID: 0040_community_preview
Revises: 0039_stop_rule
Create Date: 2026-12-05
"""

from alembic import op

revision = "0040_community_preview"
down_revision = "0039_stop_rule"
branch_labels = None
depends_on = None

OLD = ("instagram", "tiktok", "youtube_shorts", "x", "facebook", "email", "blog")
NEW = OLD + ("reddit", "discord", "telegram")


def upgrade() -> None:
    op.drop_constraint("ck_content_channel", "content_items", type_="check")
    op.create_check_constraint("ck_content_channel", "content_items", f"channel IN {NEW}")


def downgrade() -> None:
    op.execute("DELETE FROM content_items WHERE channel IN ('reddit', 'discord', 'telegram')")
    op.drop_constraint("ck_content_channel", "content_items", type_="check")
    op.create_check_constraint("ck_content_channel", "content_items", f"channel IN {OLD}")

"""ADR-200: a CRM contact may come from a public record (a county assessment or deed page,
or a paid skip trace of one), so Real Estate sellers can be emailed through campaigns.

Revision ID: 0043_re_public_record
Revises: 0042_property_files
Create Date: 2026-12-07
"""

from alembic import op

revision = "0043_re_public_record"
down_revision = "0042_property_files"
branch_labels = None
depends_on = None

OLD = ("inbound", "referral", "existing_customer", "event", "public_business_listing")
NEW = OLD + ("public_record",)


def upgrade() -> None:
    op.drop_constraint("ck_contact_source", "contacts", type_="check")
    op.create_check_constraint("ck_contact_source", "contacts", f"source_type IN {NEW}")


def downgrade() -> None:
    op.execute("DELETE FROM contacts WHERE source_type = 'public_record'")
    op.drop_constraint("ck_contact_source", "contacts", type_="check")
    op.create_check_constraint("ck_contact_source", "contacts", f"source_type IN {OLD}")

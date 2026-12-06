"""ADR-168: an outreach campaign (email, SMS, calls) is sent only after Steady reviewed its
prepared messages and pressed approve, even inside a Launch that names its list.

Revision ID: 0041_campaign_needs_yes
Revises: 0040_community_preview
Create Date: 2026-12-06
"""

from alembic import op

revision = "0041_campaign_needs_yes"
down_revision = "0040_community_preview"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION campaign_needs_approval() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.status IN ('approved','sending','completed') AND NEW.approved_by IS NULL
             AND (TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM NEW.status)
             AND NOT (TG_OP = 'UPDATE' AND OLD.status IN ('approved','sending')) THEN
            RAISE EXCEPTION 'ck_campaign_needs_approval: campaign needs a person''s approval '
                            'of its prepared messages (a launch is not enough)';
          END IF;
          RETURN NEW;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION campaign_needs_approval() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.status IN ('approved','sending','completed') AND NEW.approved_by IS NULL
             AND (TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM NEW.status)
             AND NOT (TG_OP = 'UPDATE' AND OLD.status IN ('approved','sending')) THEN
            IF NEW.launch_id IS NULL OR NOT launch_covers(
                 NEW.launch_id, NEW.business_id, 'email', NEW.audience->>'list') THEN
              RAISE EXCEPTION 'ck_campaign_needs_approval: campaign needs a person''s approval '
                              'or an active launch approval covering its list';
            END IF;
          END IF;
          RETURN NEW;
        END $$;
    """)

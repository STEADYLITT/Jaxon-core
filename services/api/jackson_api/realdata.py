"""Rule Zero filters (ADR-082): a MOCK connector marks its stand-in results with a "mock-"
id (a post id, a message id). Those rows are never counted as real posts or real emails."""

from sqlalchemy import func

from .models import ContentItem, OutreachMessage


def real_post():
    return func.coalesce(ContentItem.external_post_id, "").not_like("mock-%")


def real_email():
    return func.coalesce(OutreachMessage.external_id, "").not_like("mock-%")

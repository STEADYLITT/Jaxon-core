"""ADR-184: Steady's booking link, pasted once, fills every Steady Ventures draft.

Steady pastes his real booking link (the free 15-minute consult) on the sales kit card.
Jackson saves it and puts it in place of the marked booking placeholder in every unposted
Steady Ventures draft: posts, held ad creatives and the email drafts. The offer site and
the demos page use it too. Drafts added later get it as soon as they are prepared.

Nothing is posted, sent or launched. A draft whose words change loses its approval and
needs Steady's yes in Preview again. A held draft stays held. The placeholder in a
prospect's demo ("[BOOKING LINK: PLACEHOLDER demo page]") is the prospect's link, not
Steady's, and is never touched.
"""

import json
import re
from urllib.parse import urlparse

from sqlalchemy import func, select

from .models import Business, ContentItem, MemoryRecord

KEY = "booking_link:steady-ventures"
BUSINESS = "Steady Ventures"
UNPOSTED = ("draft", "in_review", "approved")
# Steady's own booking placeholders only (ADR-162, ADR-175, ADR-181 and later drafts)
STEADYS = re.compile(r"\[BOOKING LINK: PLACEHOLDER until Steady pastes[^\]]*\]"
                     r"|\{booking_link\}")


class Refused(ValueError):
    pass


def _biz(db, tenant_id):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == BUSINESS.lower()))


def check(url: str) -> str:
    url = (url or "").strip()
    u = urlparse(url)
    if (u.scheme != "https" or not u.netloc or "." not in u.netloc or len(url) > 300
            or any(ch.isspace() for ch in url) or any(ch in url for ch in "[]{}<>\"'")):
        raise Refused("a full https:// booking link, such as your calendar page")
    return url


def _row(db, tenant_id):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def link(db, tenant_id) -> str | None:
    r = _row(db, tenant_id)
    return json.loads(r.content).get("url") if r is not None else None


def _drafts(db, tenant_id, bid):
    return db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == bid,
        ContentItem.status.in_(UNPOSTED))).all()


def waiting(db, tenant_id) -> int:
    """Unposted Steady Ventures drafts still carrying Steady's booking placeholder."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    return sum(1 for c in _drafts(db, tenant_id, b.id) if STEADYS.search(c.body or ""))


def _swap(c: ContentItem, body: str) -> None:
    """New words: the old approval no longer counts. Held stays held."""
    c.body = body
    rv = dict(c.review or {})
    rv.pop("preview", None)
    c.review = rv
    c.approved_by, c.approved_at = None, None
    if c.status == "approved":
        c.status = "in_review"


def fill(db, tenant_id, old: str | None = None) -> int:
    """Put the saved link in place of Steady's placeholders (and of `old`, the link it
    replaces). Returns how many drafts changed."""
    url = link(db, tenant_id)
    b = _biz(db, tenant_id)
    if not url or b is None:
        return 0
    n = 0
    for c in _drafts(db, tenant_id, b.id):
        body = STEADYS.sub(url, c.body or "")
        if old and old != url:
            body = body.replace(old, url)
        if body != (c.body or ""):
            _swap(c, body)
            n += 1
    if n:
        db.flush()
    return n


def save(db, tenant_id, user_id, url: str) -> dict:
    url = check(url)
    old = link(db, tenant_id)
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == KEY,
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    b = _biz(db, tenant_id)
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=b.id if b else None,
                        kind="project_state", epistemic="fact", key=KEY,
                        content=json.dumps({"url": url}), impact="low", source_type="owner",
                        created_by_user=user_id))
    db.flush()
    return {"link": url, "filled": fill(db, tenant_id, old), "waiting": waiting(db, tenant_id)}

"""ADR-184: Steady's booking link, pasted once, fills every Steady Ventures draft.

Steady pastes his real booking link (the free 15-minute consult) on the sales kit card.
Jackson saves it and puts it in place of the marked booking placeholder in every unposted
Steady Ventures draft: posts, held ad creatives and the email drafts. The offer site and
the demos page use it too. Drafts added later get it as soon as they are prepared.

Nothing is posted, sent or launched. A draft whose words change loses its approval and
needs Steady's yes in Preview again. A held draft stays held. The placeholder in a
prospect's demo ("[BOOKING LINK: PLACEHOLDER demo page]") is the prospect's link, not
Steady's, and is never touched.

ADR-185: the postal address works the same way. Commercial email must show one, so every
email draft carries {postal_address}; Steady types it once and the drafts get it.
"""

import json
import re
from urllib.parse import urlparse

from sqlalchemy import func, select

from .models import Business, ContentItem, MemoryRecord

KEY = "booking_link:steady-ventures"
ADDRESS_KEY = "postal_address:steady-ventures"
ADDRESS = re.compile(r"\{postal_address\}")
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


def check_address(text: str) -> str:
    text = ", ".join(p for p in (" ".join(x.split()) for x in (text or "").splitlines()) if p)
    if (not 10 <= len(text) <= 200 or not any(ch.isdigit() for ch in text)
            or any(ch in text for ch in "[]{}<>")):
        raise Refused("a real mailing address (street or PO box, city, ZIP), 10 to 200 "
                      "characters")
    return text


def _row(db, tenant_id, key=KEY):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def link(db, tenant_id) -> str | None:
    r = _row(db, tenant_id)
    return json.loads(r.content).get("url") if r is not None else None


def address(db, tenant_id) -> str | None:
    r = _row(db, tenant_id, ADDRESS_KEY)
    return json.loads(r.content).get("address") if r is not None else None


def _drafts(db, tenant_id, bid):
    return db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == bid,
        ContentItem.status.in_(UNPOSTED))).all()


def waiting(db, tenant_id, pattern=STEADYS) -> int:
    """Unposted Steady Ventures drafts still carrying the placeholder (booking by default)."""
    b = _biz(db, tenant_id)
    if b is None:
        return 0
    return sum(1 for c in _drafts(db, tenant_id, b.id) if pattern.search(c.body or ""))


def _swap(c: ContentItem, body: str) -> None:
    """New words: the old approval no longer counts. Held stays held."""
    c.body = body
    rv = dict(c.review or {})
    rv.pop("preview", None)
    c.review = rv
    c.approved_by, c.approved_at = None, None
    if c.status == "approved":
        c.status = "in_review"


def fill(db, tenant_id, old: str | None = None, old_address: str | None = None) -> int:
    """Put the saved link and address in place of Steady's placeholders (and of `old` /
    `old_address`, the values they replace). Returns how many drafts changed."""
    url, addr = link(db, tenant_id), address(db, tenant_id)
    b = _biz(db, tenant_id)
    if not (url or addr) or b is None:
        return 0
    n = 0
    for c in _drafts(db, tenant_id, b.id):
        body = c.body or ""
        if url:
            body = STEADYS.sub(url, body)
            if old and old != url:
                body = body.replace(old, url)
        if addr:
            body = ADDRESS.sub(lambda _m: addr, body)
            if old_address and old_address != addr:
                body = body.replace(old_address, addr)
        if body != (c.body or ""):
            _swap(c, body)
            n += 1
    if n:
        db.flush()
    return n


def save(db, tenant_id, user_id, url: str) -> dict:
    url = check(url)
    old = link(db, tenant_id)
    _store(db, tenant_id, user_id, KEY, {"url": url})
    return {"link": url, "filled": fill(db, tenant_id, old), "waiting": waiting(db, tenant_id)}


def save_address(db, tenant_id, user_id, text: str) -> dict:
    text = check_address(text)
    old = address(db, tenant_id)
    _store(db, tenant_id, user_id, ADDRESS_KEY, {"address": text})
    return {"address": text, "filled": fill(db, tenant_id, old_address=old),
            "waiting": waiting(db, tenant_id, ADDRESS)}


def _store(db, tenant_id, user_id, key: str, value: dict) -> None:
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    b = _biz(db, tenant_id)
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=b.id if b else None,
                        kind="project_state", epistemic="fact", key=key,
                        content=json.dumps(value), impact="low", source_type="owner",
                        created_by_user=user_id))
    db.flush()

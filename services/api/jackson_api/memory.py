"""Memory with provenance (spec vol. 01, phase 09, ADR-019).

Rules:
- Every record carries its source (owner, run, tool or import + reference), a timestamp,
  an access scope, an optional retention date, and an epistemic status
  (fact / inference / hypothesis).
- Same `key`, different content:
    * low impact, written by a person -> the new record supersedes the old one;
    * written by an agent -> always waits for an owner (agents never overwrite);
    * high impact -> the new record waits as `pending_confirmation` until an owner/admin
      confirms it ("require confirmation for conflicting high-impact facts").
- Corrections create a new version; the old one is kept as `superseded`.
- Deletion removes a record AND every version of it. The audit log keeps only the id.
- Recall returns only active, unexpired records, each with a citation.
- Agents recall `tenant`-scope memories only; `owner_only` stays with the owner.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from .models import Business, MemoryRecord
from .runs import CommandError


def citation(rec: MemoryRecord) -> dict:
    return {
        "memory_id": str(rec.id),
        "source_type": rec.source_type,
        "source_ref": rec.source_ref,
        "epistemic": rec.epistemic,
        "confidence": rec.confidence,
        "recorded_at": rec.created_at.isoformat() if rec.created_at else None,
    }


def _check_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID | None) -> None:
    if business_id is not None and db.scalar(select(Business.id).where(
            Business.id == business_id, Business.tenant_id == tenant_id)) is None:
        raise CommandError(422, "unknown_business", "business not found in this tenant")


def write_memory(
    db: Session, *, tenant_id: uuid.UUID, kind: str, epistemic: str, content: str,
    source_type: str, source_ref: str | None = None, source_detail: dict | None = None,
    key: str | None = None, business_id: uuid.UUID | None = None, impact: str = "low",
    confidence: float = 1.0, access_scope: str = "tenant", retain_days: int | None = None,
    user_id: uuid.UUID | None = None, agent: str | None = None,
) -> MemoryRecord:
    """Agents (agent=...) never overwrite: any conflict they cause waits for an owner.
    That also means the worker DB role needs no UPDATE right on memories at all."""
    _check_business(db, tenant_id, business_id)
    content = content.strip()
    if not content:
        raise CommandError(422, "empty_memory", "content is required")
    status, supersedes = "active", None
    if key:
        q = select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
            MemoryRecord.business_id.is_(None) if business_id is None
            else MemoryRecord.business_id == business_id,
            MemoryRecord.status == "active")
        current = db.scalar(q if agent else q.with_for_update())
        if current is not None:
            if current.content == content and current.epistemic == epistemic:
                return current  # nothing new: no duplicate row
            supersedes = current.id
            if agent or impact == "high" or current.impact == "high":
                status = "pending_confirmation"
            else:
                current.status = "superseded"
    rec = MemoryRecord(
        tenant_id=tenant_id, business_id=business_id, kind=kind, epistemic=epistemic,
        key=key, content=content, impact=impact, confidence=confidence,
        source_type=source_type, source_ref=source_ref, source_detail=source_detail or {},
        access_scope=access_scope, status=status, supersedes_id=supersedes,
        created_by_user=user_id, created_by_agent=agent,
        retain_until=(datetime.now(UTC) + timedelta(days=retain_days)) if retain_days else None,
    )
    db.add(rec)
    db.flush()
    return rec


def confirm(db: Session, rec: MemoryRecord, accept: bool) -> MemoryRecord:
    if rec.status != "pending_confirmation":
        raise CommandError(409, "not_pending", f"memory is {rec.status}")
    if not accept:
        rec.status = "rejected"
        return rec
    if rec.supersedes_id:
        old = db.get(MemoryRecord, rec.supersedes_id)
        if old is not None and old.status == "active":
            old.status = "superseded"
    rec.status = "active"
    return rec


def correct(db: Session, rec: MemoryRecord, user_id: uuid.UUID, content: str,
            epistemic: str | None = None) -> MemoryRecord:
    if rec.status not in ("active", "pending_confirmation"):
        raise CommandError(409, "not_current", f"memory is {rec.status}; correct the latest")
    rec.status = "superseded"
    new = MemoryRecord(
        tenant_id=rec.tenant_id, business_id=rec.business_id, kind=rec.kind,
        epistemic=epistemic or rec.epistemic, key=rec.key, content=content.strip(),
        impact=rec.impact, confidence=1.0, source_type="owner", source_ref=None,
        source_detail={"correction_of": str(rec.id)}, access_scope=rec.access_scope,
        status="active", supersedes_id=rec.id, created_by_user=user_id,
        retain_until=rec.retain_until,
    )
    db.add(new)
    db.flush()
    return new


def history(db: Session, rec: MemoryRecord) -> list[MemoryRecord]:
    """All versions of this memory, oldest first."""
    ids, frontier = {rec.id}, [rec.id]
    while frontier:  # walk both directions of the supersedes chain
        rows = db.scalars(select(MemoryRecord).where(or_(
            MemoryRecord.supersedes_id.in_(frontier),
            MemoryRecord.id.in_(select(MemoryRecord.supersedes_id).where(
                MemoryRecord.id.in_(frontier)))))).all()
        frontier = [r.id for r in rows if r.id not in ids]
        ids.update(frontier)
    return sorted(db.scalars(select(MemoryRecord).where(MemoryRecord.id.in_(ids))),
                  key=lambda r: r.created_at)


def delete_memory(db: Session, rec: MemoryRecord) -> list[uuid.UUID]:
    ids = [r.id for r in history(db, rec)]
    db.execute(delete(MemoryRecord).where(MemoryRecord.id.in_(ids)))
    return ids


# --- ADR-242: recall by meaning ------------------------------------------------------------
# No embedding provider is connected, so "meaning" comes from three cheap, explainable steps:
# word stems with prefix match ("seller" finds "sellers", "selling"), a small vocabulary of
# Steady's business words that mean the same thing, and a ranking that puts his own words,
# lessons and decisions ahead of tool output. Nothing here calls a model or costs money.
STOP = frozenset("a an and are as at be by can do for from has have how i in is it its jackson "
                 "me my of on or our should so that the their them then there this to us was "
                 "we what when where which who why will with you your".split())
SYNONYMS = (
    {"house", "home", "property", "listing", "parcel", "rental"},
    {"seller", "owner", "homeowner", "lead", "prospect"},
    {"buyer", "investor", "cashbuyer"},
    {"price", "cost", "offer", "bid", "spend", "budget"},
    {"sale", "sales", "revenue", "income", "money", "profit"},
    {"ad", "ads", "marketing", "facebook", "meta", "campaign"},
    {"email", "outreach", "mail", "message", "text", "sms"},
    {"course", "class", "university", "student", "lesson"},
    {"deal", "flip", "wholesale", "auction", "sheriff"},
    {"customer", "client", "member", "subscriber"},
    {"video", "clip", "reel", "tiktok", "youtube", "short"},
    {"refund", "chargeback", "complaint"},
    {"product", "item", "store", "shopify"},
    {"influencer", "creator", "character", "persona"},
)
_SYN = {w: g for g in SYNONYMS for w in g}
KIND_BOOST = {"preference": 0.30, "decision": 0.30, "lesson": 0.25, "playbook": 0.20,
              "business_fact": 0.10, "project_state": 0.0, "tool_result": -0.05}
OWNER_BOOST = 0.20
RECENT_DAYS = 30  # memories newer than this get up to +0.1
STATE_FACTOR = 0.3  # a JSON state record (a kit, a funnel) is read by its key, not recalled


def meaning_terms(query: str | None) -> list[str]:
    """The words recall searches for: the query's words minus filler, plus the words that
    mean the same thing in Steady's businesses. Lowercase letters and digits only, so the
    result is always safe inside a tsquery."""
    words = [w for w in "".join(c.lower() if c.isalnum() else " " for c in query or "").split()
             if len(w) > 1 and w not in STOP]
    out: list[str] = []
    for w in words:
        for t in [w, *sorted(_SYN.get(w, ()))]:
            if t not in out:
                out.append(t)
    return out[:24]


def _score(rec: MemoryRecord, rank: float, now: datetime) -> float:
    """Relevance first: the boosts scale the text rank, they never lift a poor match over
    a good one by themselves. Ties go to the newer memory."""
    age = (now - rec.created_at).days if rec.created_at else RECENT_DAYS
    fresh = max(0.0, 1 - age / RECENT_DAYS) * 0.1
    boost = 1 + KIND_BOOST.get(rec.kind, 0.0) + (
        OWNER_BOOST if rec.source_type == "owner" else 0.0) + fresh
    if (rec.content or "").lstrip()[:1] in ("{", "["):
        boost *= STATE_FACTOR
    return (rank + 0.001) * boost


def recall(
    db: Session, tenant_id: uuid.UUID, query: str | None = None, *,
    business_id: uuid.UUID | None = None, kinds: list[str] | None = None,
    include_owner_only: bool = False, limit: int = 10,
) -> list[MemoryRecord]:
    q = select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id,
        MemoryRecord.status == "active",
        or_(MemoryRecord.retain_until.is_(None), MemoryRecord.retain_until > func.now()),
    )
    if not include_owner_only:
        q = q.where(MemoryRecord.access_scope == "tenant")
    if business_id is not None:  # this business's memories plus tenant-wide ones
        q = q.where(or_(MemoryRecord.business_id == business_id,
                        MemoryRecord.business_id.is_(None)))
    if kinds:
        q = q.where(MemoryRecord.kind.in_(kinds))
    terms = meaning_terms(query)
    if not terms:
        return list(db.scalars(q.order_by(MemoryRecord.created_at.desc()).limit(limit)))
    doc = func.to_tsvector("english", MemoryRecord.content)
    # every word (and its stem's prefix) ORed: recall should surface anything relevant
    tsq = func.to_tsquery("english", " | ".join(f"{t}:*" for t in terms))
    # normalization 1: divide by 1 + log(length), so a long state dump that repeats the
    # words doesn't outrank a one-line lesson that says what happened
    rank = func.ts_rank(doc, tsq, 1)
    rows = db.execute(q.add_columns(rank).where(doc.op("@@")(tsq))
                      .order_by(rank.desc(), MemoryRecord.created_at.desc())
                      .limit(limit * 4)).all()
    if not rows:  # stems can miss a name or code ("propstream", "BIDYARD"): plain text match
        like = or_(*[MemoryRecord.content.ilike(f"%{t}%") for t in terms],
                   *[MemoryRecord.key.ilike(f"%{t}%") for t in terms])
        rows = [(r, 0.0) for r in db.scalars(q.where(like).order_by(
            MemoryRecord.created_at.desc()).limit(limit * 4))]
    now = datetime.now(UTC)
    ranked = sorted(rows, key=lambda x: _score(x[0], float(x[1] or 0), now), reverse=True)
    return [r for r, _ in ranked[:limit]]


def purge_expired(db: Session) -> int:
    """Hard-delete records past their retention date. Returns how many were removed."""
    res = db.execute(delete(MemoryRecord).where(MemoryRecord.retain_until <= func.now()))
    return res.rowcount or 0

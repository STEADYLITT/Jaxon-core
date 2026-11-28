"""Companies (ADR-067): each business is its own company with a Brain, four chiefs and 48
agents. Read views are real rows only; only the owner changes an agent's autonomy."""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import company as CO
from .deps import DB, TenantMember, TenantWriter

router = APIRouter(tags=["companies"])

# Steady's own companies (spec §1). Created only when he asks (Set up my companies).
STEADY_COMPANIES = ("Steady Trades University", "Replay Trainer", "CSW Trades",
                    "Steady Ventures", "Atom Labs", "SHRED 90")
# The "servers" each company runs on (spec §3), by the connections behind them.
SERVERS = {
    "signal": ("Signal", "leads, payments, tickets", ("whop", "email", "sms")),
    "content": ("Content", "videos, voice, ads", ("video", "voice", "social", "meta_ads",
                                                  "tiktok_ads")),
    "sales": ("Sales", "calls, proposals, follow-ups", ("email", "sms")),
    "agent": ("Agent", "heads, workflows, traces", ("models",)),
}


def _owner(m) -> None:
    if m.role != "owner":
        raise HTTPException(403, "only the owner can change how a company's agents work")


def _biz(db, tenant_id, bid):
    from .models import Business

    b = db.get(Business, bid)
    if b is None or b.tenant_id != tenant_id:
        raise HTTPException(404, "company not found")
    return b


def _overrides(db, bid) -> dict:
    from .models import CompanyAgent

    return dict(db.execute(select(CompanyAgent.key, CompanyAgent.autonomy).where(
        CompanyAgent.business_id == bid)).all())


def _humans(db, tenant_id) -> int:
    from .models import Membership

    return int(db.scalar(select(func.count()).select_from(Membership).where(
        Membership.tenant_id == tenant_id, Membership.status == "active")) or 0)


def _summary(db, tenant_id, b) -> dict:
    ov = _overrides(db, b.id)
    states = [CO.agent_state(a, ov, b.autonomy_level) for a in (CO.BRAIN, *CO.AGENTS)]
    k = CO.kpis(db, tenant_id, b.id, ("revenue_30d",))["revenue_30d"]
    return {"id": str(b.id), "name": b.name, "line": b.line, "status": b.status,
            "autonomy_level": b.autonomy_level,
            "stats": {"revenue_30d": k, "humans": _humans(db, tenant_id),
                      "ai_agents": len(states),
                      "agents_ready": sum(s["status"] == "ready" for s in states),
                      "waiting_on_yes": CO.waiting_on_yes(db, tenant_id, b.id)}}


@router.get("/tenants/{tenant_id}/companies")
def list_companies(tenant_id: uuid.UUID, m: TenantMember, db: DB) -> dict:
    from .models import Business

    rows = db.scalars(select(Business).where(Business.tenant_id == tenant_id,
                                             Business.status == "active")
                      .order_by(Business.created_at)).all()
    have = {b.name.lower() for b in rows}
    return {"holding": {"name": "Jackson Vale", "shared_services": 15,
                        "waiting_on_yes": CO.waiting_on_yes(db, tenant_id)},
            "companies": [_summary(db, tenant_id, b) for b in rows],
            "suggested": [n for n in STEADY_COMPANIES if n.lower() not in have]}


@router.get("/tenants/{tenant_id}/companies/{bid}")
def company(tenant_id: uuid.UUID, bid: uuid.UUID, m: TenantMember, db: DB) -> dict:
    from .connections import BY_ID, missing
    from .models import KnowledgeDoc

    b = _biz(db, tenant_id, bid)
    ov = _overrides(db, b.id)
    roles = (CO.BRAIN, *CO.AGENTS)
    numbers = CO.kpis(db, tenant_id, b.id, [k for a in roles for k in a.kpis])

    def full(a):
        s = CO.agent_state(a, ov, b.autonomy_level)
        s["kpis"] = [numbers[k] for k in a.kpis]
        return s

    docs = db.scalars(select(KnowledgeDoc).where(KnowledgeDoc.business_id == b.id)
                      .order_by(KnowledgeDoc.folder, KnowledgeDoc.title)).all()
    servers = []
    for key, (name, what, conns) in SERVERS.items():
        ready = [c for c in conns if c in BY_ID and not missing(BY_ID[c])]
        servers.append({"key": key, "name": name, "what": what, "connected": ready,
                        "missing": [c for c in conns if c not in ready]})
    return {**_summary(db, tenant_id, b),
            "brain": full(CO.BRAIN),
            "chiefs": [{"key": c, "title": t, "focus": f,
                        "agents": [full(a) for a in CO.AGENTS if a.chief == c]}
                       for c, (t, f) in CO.CHIEFS.items()],
            "autonomy_levels": CO.AUTONOMY, "interrupts": CO.INTERRUPTS,
            "knowledge": [{"folder": f, "docs": [
                {"id": str(d.id), "title": d.title, "body": d.body, "written_by": d.written_by,
                 "updated_at": d.updated_at} for d in docs if d.folder == f]}
                for f in CO.FOLDERS],
            "servers": servers,
            "handoff": {"you": CO.waiting_on_yes(db, tenant_id, b.id),
                        "customers": "through Signal (tickets arrive in phase 2)",
                        "vendors": "through the Vendor Coordinator (a Human Handoff)"}}


class AutonomyIn(BaseModel):
    autonomy: int = Field(ge=0, le=3)


@router.put("/tenants/{tenant_id}/companies/{bid}/agents/{key}")
def set_autonomy(tenant_id: uuid.UUID, bid: uuid.UUID, key: str, body: AutonomyIn,
                 m: TenantMember, db: DB) -> dict:
    from .governance import audit
    from .models import CompanyAgent

    _owner(m)
    b = _biz(db, tenant_id, bid)
    a = CO.BY_KEY.get(key)
    if a is None:
        raise HTTPException(404, "no such agent in the operating model")
    row = db.scalar(select(CompanyAgent).where(CompanyAgent.business_id == b.id,
                                               CompanyAgent.key == key))
    before = row.autonomy if row else a.autonomy
    if row is None:
        db.add(CompanyAgent(tenant_id=tenant_id, business_id=b.id, key=key,
                            autonomy=body.autonomy, updated_by=m.user_id))
    else:
        row.autonomy, row.updated_by = body.autonomy, m.user_id
        row.updated_at = datetime.now(UTC)
    audit(db, tenant_id, m.user_id, "company.agent_autonomy", "business", b.id,
          agent=key, before=before, after=body.autonomy)
    out = CO.agent_state(a, {**_overrides(db, b.id), key: body.autonomy}, b.autonomy_level)
    db.commit()  # (the tenant binding ends with the transaction: read first)
    return out


class DocIn(BaseModel):
    folder: Literal["company", "brand", "offer", "sales", "operations", "finance",
                    "compliance", "reporting"]
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=50_000)


@router.post("/tenants/{tenant_id}/companies/{bid}/knowledge", status_code=201)
def add_doc(tenant_id: uuid.UUID, bid: uuid.UUID, body: DocIn, m: TenantWriter,
            db: DB) -> dict:
    from .models import KnowledgeDoc

    b = _biz(db, tenant_id, bid)
    if db.scalar(select(KnowledgeDoc.id).where(
            KnowledgeDoc.business_id == b.id, KnowledgeDoc.folder == body.folder,
            KnowledgeDoc.title == body.title.strip())):
        raise HTTPException(409, "a page with that title is already in this folder")
    d = KnowledgeDoc(tenant_id=tenant_id, business_id=b.id, folder=body.folder,
                     title=body.title.strip(), body=body.body, written_by="steady",
                     updated_by=m.user_id)
    db.add(d)
    db.commit()
    return {"id": str(d.id), "folder": d.folder, "title": d.title}


class DocEdit(BaseModel):
    body: str = Field(max_length=50_000)


@router.put("/tenants/{tenant_id}/companies/{bid}/knowledge/{doc_id}")
def edit_doc(tenant_id: uuid.UUID, bid: uuid.UUID, doc_id: uuid.UUID, body: DocEdit,
             m: TenantWriter, db: DB) -> dict:
    from .models import KnowledgeDoc

    _biz(db, tenant_id, bid)
    d = db.get(KnowledgeDoc, doc_id)
    if d is None or d.business_id != bid:
        raise HTTPException(404, "page not found")
    d.body, d.written_by, d.updated_by = body.body, "steady", m.user_id
    d.updated_at = datetime.now(UTC)
    db.commit()
    return {"id": str(d.id), "updated": True}


@router.delete("/tenants/{tenant_id}/companies/{bid}/knowledge/{doc_id}")
def delete_doc(tenant_id: uuid.UUID, bid: uuid.UUID, doc_id: uuid.UUID, m: TenantWriter,
               db: DB) -> dict:
    from .models import KnowledgeDoc

    _biz(db, tenant_id, bid)
    d = db.get(KnowledgeDoc, doc_id)
    if d is None or d.business_id != bid:
        raise HTTPException(404, "page not found")
    db.delete(d)
    db.commit()
    return {"deleted": True}


class SetupIn(BaseModel):
    companies: list[dict] = Field(min_length=1, max_length=20)


@router.post("/tenants/{tenant_id}/companies/setup", status_code=201)
def setup(tenant_id: uuid.UUID, body: SetupIn, m: TenantMember, db: DB) -> dict:
    """Create the named companies that don't exist yet (Steady names them; nothing else)."""
    from .lines import BY_KEY as LINES
    from .models import Business

    _owner(m)
    have = {n.lower() for n in db.scalars(select(Business.name).where(
        Business.tenant_id == tenant_id))}
    made = []
    for c in body.companies:
        name, line = str(c.get("name") or "").strip()[:200], c.get("line")
        if not name or name.lower() in have:
            continue
        if line is not None and line not in LINES:
            raise HTTPException(422, f"unknown line '{line}'")
        b = Business(tenant_id=tenant_id, name=name, kind=line or "company", line=line)
        db.add(b)
        db.flush()
        have.add(name.lower())
        made.append({"id": str(b.id), "name": name, "line": line})
    db.commit()
    return {"created": made}

"""The Second Brain (ADR-110): Jackson's memory as a graph, from real rows only.

Nodes: Jackson at the centre, each business, one hub per memory kind, every active memory
(owner-only memories only for the owner), and Whop customers. Customer names are shown to
the owner only; everyone else sees one aggregated "N customers" node with no names.
Edges: memory -> its kind hub and its business; memories sharing a subject key; customer ->
business; business and hubs -> Jackson. Nothing is invented: an empty brain is empty.
"""

from sqlalchemy import select

from .models import Business, MemoryRecord, WhopMember

KIND_LABEL = {"preference": "Preferences", "business_fact": "Business facts",
              "decision": "Decisions", "project_state": "Projects",
              "tool_result": "Tool results", "lesson": "Lessons",
              "playbook": "Playbooks (what worked, saved after approved runs)"}
MAX_MEMORIES = 300
MAX_CUSTOMERS = 40


def graph(db, tenant_id, owner: bool) -> dict:
    nodes: list[dict] = [{"id": "jackson", "type": "core", "label": "JACKSON"}]
    edges: list[list[str]] = []
    biz = {b.id: b for b in db.scalars(select(Business).where(Business.tenant_id == tenant_id))}
    for b in biz.values():
        nodes.append({"id": f"b:{b.id}", "type": "business", "label": b.name})
        edges.append([f"b:{b.id}", "jackson"])
    q = select(MemoryRecord).where(MemoryRecord.tenant_id == tenant_id,
                                   MemoryRecord.status == "active")
    if not owner:
        q = q.where(MemoryRecord.access_scope == "tenant")
    mems = list(db.scalars(q.order_by(MemoryRecord.created_at.desc()).limit(MAX_MEMORIES)))
    hubs: set[str] = set()
    by_key: dict[str, str] = {}
    for m in mems:
        hub = f"k:{m.kind}"
        if hub not in hubs:
            hubs.add(hub)
            nodes.append({"id": hub, "type": "hub", "label": KIND_LABEL.get(m.kind, m.kind)})
            edges.append([hub, "jackson"])
        nid = f"m:{m.id}"
        nodes.append({"id": nid, "type": "memory", "kind": m.kind,
                      "label": (m.key or m.content)[:60], "content": m.content[:600],
                      "epistemic": m.epistemic, "confidence": m.confidence,
                      "source": m.source_type, "owner_only": m.access_scope == "owner_only",
                      "at": m.created_at.isoformat()})
        edges.append([nid, hub])
        if m.business_id in biz:
            edges.append([nid, f"b:{m.business_id}"])
        if m.key:
            if m.key in by_key:
                edges.append([nid, by_key[m.key]])
            else:
                by_key[m.key] = nid
    members = list(db.scalars(select(WhopMember).where(WhopMember.tenant_id == tenant_id)))
    if owner:
        members.sort(key=lambda w: (len(w.purchases or []), str(w.last_paid_at or "")),
                     reverse=True)
        for w in members[:MAX_CUSTOMERS]:
            label = w.name or w.username
            if not label:
                continue  # never invent a name
            nid = f"c:{w.id}"
            nodes.append({"id": nid, "type": "customer", "label": label,
                          "purchases": len(w.purchases or []), "status": w.status})
            edges.append([nid, f"b:{w.business_id}" if w.business_id in biz else "jackson"])
    elif members:
        nodes.append({"id": "customers", "type": "customers",
                      "label": f"{len(members)} customers", "note": "names: owner only"})
        edges.append(["customers", "jackson"])
    counts = {t: sum(n["type"] == t for n in nodes) for t in
              ("business", "hub", "memory", "customer")}
    return {"nodes": nodes, "edges": edges, "counts": counts, "names_shown": owner}

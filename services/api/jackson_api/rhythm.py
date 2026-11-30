"""Rhythm (ADR-069): how each company's week and morning run.

- Weekly (`weekly_plan`, Mondays 07:00 UTC): for every active company the Brain reads that
  week's real numbers (KPIs, P&L from real rows, open interrupts, the knowledge base) and
  writes the week's goals plus 1-3 concrete tasks for each chief (CMO, CRO, COO, CFO). Only
  the LIVE model plans; with a MOCK model the week is recorded as skipped with the reason
  (Rule Zero: no invented goals). The SOP Writer adds a "How we ran it" page to
  /operations from each finished venture plan (real steps, no model).
- Every morning: the page per company (what came in, what went out, the numbers, what's
  waiting on Steady), sent inside the morning brief (ideas.send_brief).
- Tax Prep: a month-by-month CSV of real revenue, refunds and costs (never filed).
"""

import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["goals", "cmo", "cro", "coo", "cfo"],
    "properties": {
        "goals": {"type": "array", "items": {"type": "string"}},
        **{c: {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["task", "measure"],
            "properties": {"task": {"type": "string"}, "measure": {"type": "string"}}}}
           for c in ("cmo", "cro", "coo", "cfo")},
    },
}
WEEK_KPIS = ("revenue_30d", "refunds_30d", "spend_30d", "model_spend_30d", "leads_7d",
             "pipeline_open", "content_published_7d", "members_active", "members_lost_30d",
             "tickets_open", "invoices_overdue", "tasks_done_7d", "tasks_failed_7d",
             "launches_active", "interrupts_open")


def monday(d: date | None = None) -> date:
    d = d or datetime.now(UTC).date()
    return d - timedelta(days=d.weekday())


def next_monday_7(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    t = datetime.combine(monday(now.date()), datetime.min.time(), UTC).replace(hour=7)
    return t if t > now else t + timedelta(days=7)


def numbers(db, tenant_id, business_id) -> dict:
    from .company import kpis

    k = kpis(db, tenant_id, business_id, WEEK_KPIS)
    rev, ref = k["revenue_30d"]["value"], k["refunds_30d"]["value"] or 0
    costs = (k["spend_30d"]["value"] or 0) + (k["model_spend_30d"]["value"] or 0)
    pnl = None if rev is None else round(rev - ref - costs, 2)
    return {"kpis": {key: {"label": v["label"], "value": v["value"], "note": v["note"]}
                     for key, v in k.items()},
            "pnl_30d": {"value": pnl, "note": "" if pnl is not None else
                        "no sales recorded for this company yet"}}


def plan_company(ctx, db, b) -> dict:
    """The Brain's week for one company. Returns the stored row as a dict."""
    from .models import KnowledgeDoc, WeeklyPlan
    from .models_ai import ModelRequest

    wk = monday()
    have = db.scalar(select(WeeklyPlan).where(WeeklyPlan.business_id == b.id,
                                              WeeklyPlan.week_start == wk))
    if have is not None:
        return {"business": b.name, "status": have.status, "existing": True}
    nums = numbers(db, ctx.tenant_id, b.id)
    docs = db.execute(select(KnowledgeDoc.folder, KnowledgeDoc.title, KnowledgeDoc.body).where(
        KnowledgeDoc.business_id == b.id).limit(40)).all()
    db.rollback()
    resp = ctx.call_model("standard", ModelRequest(
        system=("You are the AI CEO of this one company. Plan the week from the numbers and "
                "knowledge given ONLY. Write 1-3 goals and 1-3 concrete, measurable tasks "
                "for each chief (CMO: content, ads, growth; CRO: sales, outreach, customer "
                "success; COO: delivery, ops, support; CFO: billing, collections, finance). "
                "Cite numbers exactly as given; where a number is missing say what to "
                "connect instead of guessing. No fake engagement, no spam, no "
                "impersonation, no income claims."),
        user=json.dumps({"company": b.name, "line": b.line, "numbers": nums,
                         "knowledge": [{"folder": f, "title": t, "text": x[:1500]}
                                       for f, t, x in docs]}, default=str),
        max_tokens=4000, json_schema=PLAN_SCHEMA, effort="medium"))
    if resp.mode == "mock":
        row = WeeklyPlan(tenant_id=ctx.tenant_id, business_id=b.id, week_start=wk,
                         status="skipped", mode="mock", numbers=nums, plan={},
                         reason="the model is MOCK (set ANTHROPIC_API_KEY): no goals invented")
    else:
        p = json.loads(resp.text)
        plan = {"goals": [str(g)[:300] for g in p.get("goals", [])[:3]],
                **{c: [{"task": str(t.get("task", ""))[:300],
                        "measure": str(t.get("measure", ""))[:200]}
                       for t in p.get(c, [])[:3] if t.get("task")]
                   for c in ("cmo", "cro", "coo", "cfo")}}
        row = WeeklyPlan(tenant_id=ctx.tenant_id, business_id=b.id, week_start=wk,
                         status="ready", mode=resp.mode, numbers=nums, plan=plan)
    db.add(row)
    db.commit()
    return {"business": b.name, "status": row.status, "reason": row.reason}


def sop_pages(db, tenant_id) -> int:
    """SOP Writer: one /operations page per finished venture, from its real steps."""
    from .models import KnowledgeDoc, Launch, LaunchStep

    made = 0
    for la in db.scalars(select(Launch).where(
            Launch.tenant_id == tenant_id, Launch.proposed_by == "jackson",
            Launch.status.in_(("active", "completed", "expired")))).all():
        steps = db.scalars(select(LaunchStep).where(LaunchStep.launch_id == la.id)
                           .order_by(LaunchStep.seq)).all()
        if not steps or any(s.status in ("pending", "running", "waiting_human") for s in steps):
            continue
        title = f"How we ran: {la.title}"[:200]
        if db.scalar(select(KnowledgeDoc.id).where(KnowledgeDoc.business_id == la.business_id,
                                                   KnowledgeDoc.folder == "operations",
                                                   KnowledgeDoc.title == title)):
            continue
        body = "\n".join(f"{s.seq}. {s.title} [{s.kind}] — {s.status}"
                         + (f": {(s.result or {}).get('skipped') or (s.result or {}).get('error')}"
                            if s.status in ("skipped", "failed") else "") for s in steps)
        db.add(KnowledgeDoc(tenant_id=tenant_id, business_id=la.business_id,
                            folder="operations", title=title, body=body,
                            written_by="sop_writer"))
        made += 1
    db.commit()
    return made


def weekly_handler(ctx):
    from .models import Business
    from .worker import TaskResult

    with ctx.db_session() as db:
        companies = db.scalars(select(Business).where(Business.tenant_id == ctx.tenant_id,
                                                      Business.status == "active")
                               .order_by(Business.created_at)).all()
        done = [plan_company(ctx, db, b) for b in companies]
        sops = sop_pages(db, ctx.tenant_id)
    follow = []
    if (ctx.input or {}).get("repeat", True):
        follow.append(("weekly_plan", "Weekly plan", dict(ctx.input or {}),
                       {"next_attempt_at": next_monday_7()}))
    ready = sum(d["status"] == "ready" for d in done)
    return TaskResult({"companies": done, "sop_pages": sops,
                       "summary": f"{ready} of {len(done)} companies planned"},
                      follow_ups=follow)


# --- Morning page ---------------------------------------------------------------------------

def morning_pages(db, tenant_id, business_id=None) -> list[dict]:
    from .company import kpis, waiting_on_yes
    from .models import (
        Business,
        Contact,
        ContentItem,
        Interrupt,
        OutreachCampaign,
        OutreachMessage,
        RevenueEntry,
        Task,
        Ticket,
        WorkflowRun,
    )

    since = datetime.now(UTC) - timedelta(days=1)
    out = []
    from .realdata import real_email, real_post

    bq = select(Business).where(Business.tenant_id == tenant_id, Business.status == "active")
    if business_id is not None:
        bq = bq.where(Business.id == business_id)
    for b in db.scalars(bq.order_by(Business.created_at)).all():
        def n(q):
            return int(db.scalar(q) or 0)
        runs = select(WorkflowRun.id).where(WorkflowRun.business_id == b.id)
        sales = n(select(func.coalesce(func.sum(RevenueEntry.amount_cents), 0)).where(
            RevenueEntry.business_id == b.id, RevenueEntry.kind == "actual",
            RevenueEntry.created_at >= since))
        came_in = {"sales_usd": sales / 100,
                   "new_leads": n(select(func.count()).select_from(Contact).where(
                       Contact.business_id == b.id, Contact.created_at >= since)),
                   "tickets": n(select(func.count()).select_from(Ticket).where(
                       Ticket.business_id == b.id, Ticket.created_at >= since))}
        posted = select(func.count()).select_from(ContentItem).where(
            ContentItem.business_id == b.id, ContentItem.status == "published",
            ContentItem.updated_at >= since)
        sent = select(func.count()).select_from(OutreachMessage).where(
            OutreachMessage.status == "sent", OutreachMessage.sent_at >= since,
            OutreachMessage.campaign_id.in_(select(OutreachCampaign.id).where(
                OutreachCampaign.business_id == b.id)))
        # ADR-089 (Rule Zero): MOCK stand-ins are shown apart, never counted as real
        went_out = {"posts": n(posted.where(real_post())),
                    "posts_mock": n(posted.where(~real_post())),
                    "emails": n(sent.where(real_email())),
                    "emails_mock": n(sent.where(~real_email())),
                    "drafts_waiting": n(select(func.count()).select_from(ContentItem).where(
                        ContentItem.business_id == b.id,
                        ContentItem.status.in_(("draft", "in_review")))),
                    "tasks_done": n(select(func.count()).select_from(Task).where(
                        Task.run_id.in_(runs), Task.status == "succeeded",
                        Task.finished_at >= since))}
        k = kpis(db, tenant_id, b.id, ("revenue_30d", "members_active"))
        waiting = [i.summary for i in db.scalars(select(Interrupt).where(
            Interrupt.business_id == b.id, Interrupt.status == "open")
            .order_by(Interrupt.created_at)).all()]
        out.append({"id": str(b.id), "name": b.name, "date": datetime.now(UTC).date()
                    .isoformat(), "came_in": came_in, "went_out": went_out,
                    "numbers": {"revenue_30d": k["revenue_30d"],
                                "members_active": k["members_active"]},
                    "waiting_on_yes": waiting_on_yes(db, tenant_id, b.id),
                    "interrupts": waiting})
    return out


def connected_text(connected: list[dict] | None, errors: list[dict] | None = None) -> list[str]:
    """ADR-077: the outside services that are LIVE this morning; ADR-085: and any that
    failed their check, with the variables to fix."""
    if connected is None:
        return []
    bad = [f"!! {e['name']} is ERROR: check {' + '.join(e['variables'])} in Railway"
           for e in (errors or [])]
    if bad:
        return [*connected_text(connected), "CONNECTION ERRORS", *bad, ""]
    if not connected:
        return ["CONNECTED (LIVE): nothing yet. Connections lists the keys to add.", ""]
    return ["CONNECTED (LIVE): " + " · ".join(c["name"] for c in connected), ""]


def pages_text(pages: list[dict]) -> list[str]:
    lines = ["YOUR COMPANIES THIS MORNING (last 24 hours)"]
    if not pages:
        return lines + ["No companies yet.", ""]
    for p in pages:
        ci, wo, nb = p["came_in"], p["went_out"], p["numbers"]
        rev = nb["revenue_30d"]
        lines += [f"{p['name']}",
                  f"  Came in: ${ci['sales_usd']:,.2f} sales · {ci['new_leads']} new leads · "
                  f"{ci['tickets']} tickets",
                  f"  Went out: {wo['posts']} posts · {wo['emails']} emails · "
                  f"{wo['tasks_done']} tasks done"
                  + (f" (MOCK, not counted: {wo['posts_mock']} posts, {wo['emails_mock']} "
                     "emails)" if wo.get("posts_mock") or wo.get("emails_mock") else ""),
                  "  Numbers: revenue 30d " + (f"${rev['value']:,.2f}" if rev["value"] is not None
                                              else f"— ({rev['note']})"),
                  f"  Waiting on your yes: {p['waiting_on_yes']}"]
        lines += [f"    ! {s}" for s in p["interrupts"][:5]]
        lines.append("")
    return lines


def export_csv(db, tenant_id, business_id) -> str:
    """Tax Prep: real revenue, refunds and costs by month (an export, never a filing)."""
    from .models import LedgerEntry, ModelUsage, RevenueEntry, WorkflowRun

    month = func.to_char(func.date_trunc("month", RevenueEntry.created_at), "YYYY-MM")
    rows: dict[str, dict] = {}
    for m, kind, cur, v in db.execute(
            select(month, RevenueEntry.kind, RevenueEntry.currency,
                   func.sum(RevenueEntry.amount_cents))
            .where(RevenueEntry.tenant_id == tenant_id, RevenueEntry.business_id == business_id,
                   RevenueEntry.kind.in_(("actual", "refund")))
            .group_by(month, RevenueEntry.kind, RevenueEntry.currency)).all():
        r = rows.setdefault(f"{m} {cur}", {})
        r["revenue" if kind == "actual" else "refunds"] = int(v)
    runs = select(WorkflowRun.id).where(WorkflowRun.business_id == business_id)
    lm = func.to_char(func.date_trunc("month", LedgerEntry.created_at), "YYYY-MM")
    for m, v in db.execute(select(lm, func.sum(LedgerEntry.amount_cents)).where(
            LedgerEntry.run_id.in_(runs), LedgerEntry.kind == "commit").group_by(lm)).all():
        rows.setdefault(f"{m} USD", {})["spend"] = int(v)
    mm = func.to_char(func.date_trunc("month", ModelUsage.created_at), "YYYY-MM")
    for m, v in db.execute(select(mm, func.sum(ModelUsage.cost_usd_micros)).where(
            ModelUsage.run_id.in_(runs)).group_by(mm)).all():
        rows.setdefault(f"{m} USD", {})["model_micros"] = int(v)
    out = ["month,currency,revenue,refunds,tool_and_ad_spend,ai_model_spend"]
    for key in sorted(rows):
        m, cur = key.split(" ")
        r = rows[key]
        out.append(f"{m},{cur},{r.get('revenue', 0) / 100:.2f},{r.get('refunds', 0) / 100:.2f},"
                   f"{r.get('spend', 0) / 100:.2f},{r.get('model_micros', 0) / 1e6:.4f}")
    return "\n".join(out) + "\n"

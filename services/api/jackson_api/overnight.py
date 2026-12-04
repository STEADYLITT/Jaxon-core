"""The nightly self-report (ADR-149): each morning, Home shows what Jackson did overnight,
what it spent, what failed, and the ONE thing Steady must do.

Every number is counted from real rows (tasks, drafts, posts, emails, approvals, model
bills) inside the window; nothing is estimated. MOCK work is counted separately and
labelled. The window is "since 8 PM last night" in Steady's own time zone (the browser
sends it): 8 PM on the day before today, so at 3 AM or 9 AM it's "since 8 PM
yesterday", and in the evening it still covers last night plus today.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select

EVENING_HOUR = 20

WORDS = {
    "plan": ("plan", "plans"), "agent": ("agent job", "agent jobs"),
    "idea_scan": ("idea scan", "idea scans"), "signal_scan": ("signal scan", "signal scans"),
    "content_generate": ("post draft batch", "post draft batches"),
    "content_publish": ("post sent out", "posts sent out"),
    "day_post": ("weekend post draft", "weekend post drafts"),
    "offer_draft": ("offer email draft", "offer email drafts"),
    "stu_say_week": ("STU weekly set drafted (3 posts, 2 DMs, 1 email)",
                     "STU weekly sets drafted"),
    "reality_prepare": ("Track B test prepared", "Track B tests prepared"),
    "reality_stu_week": ("STU week of posts drafted", "STU weeks of posts drafted"),
    "reality_sales": ("sales check", "sales checks"),
    "whop_sync": ("Whop sync", "Whop syncs"), "follower_snapshot":
    ("follower count", "follower counts"),
    "daily_report": ("morning brief", "morning briefs"),
    "web_research": ("web research", "web research runs"),
    "opportunity_research": ("idea researched", "ideas researched"),
    "agent_eval": ("agent sandbox test", "agent sandbox tests"),
    "venture_step": ("venture step", "venture steps"),
    "community_bot": ("community bot run", "community bot runs"),
    "growth_track": ("growth check", "growth checks"),
    "receipt_check": ("receipt check", "receipt checks"),
    "clip_scout": ("clip search", "clip searches"),
    "marketplace_research": ("marketplace search", "marketplace searches"),
    "ad_insights": ("ad results check", "ad results checks"),
    "outreach_prepare": ("email batch prepared", "email batches prepared"),
    "weekly_plan": ("weekly plan", "weekly plans"),
}


def words(kind: str, n: int) -> str:
    one, many = WORDS.get(kind, (kind.replace("_", " "), kind.replace("_", " ") + " runs"))
    return f"{n} {one if n == 1 else many}"


def window(now: datetime | None = None, tz: str | None = None) -> tuple[datetime, datetime,
                                                                       str]:
    """(start, end, the zone used). Start: 8 PM on the day before today, local."""
    now = now or datetime.now(UTC)
    try:
        zone = ZoneInfo(tz or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        zone, tz = ZoneInfo("UTC"), "UTC"
    local = now.astimezone(zone)
    start = (local - timedelta(days=1)).replace(hour=EVENING_HOUR, minute=0, second=0,
                                                microsecond=0)
    return start.astimezone(UTC), now, tz or "UTC"


def report(db, tenant_id, now: datetime | None = None, tz: str | None = None) -> dict:
    from .models import (
        Approval,
        ContentItem,
        ModelUsage,
        Opportunity,
        OutreachMessage,
        Task,
    )
    from .realdata import real_email, real_post
    from .reality import WHERE, next_action

    start, end, zone = window(now, tz)
    n = lambda q: int(db.scalar(q) or 0)  # noqa: E731
    in_win = lambda col: (col >= start, col <= end)  # noqa: E731

    done = db.execute(select(Task.kind, func.count()).where(
        Task.tenant_id == tenant_id, Task.status == "succeeded",
        *in_win(Task.finished_at)).group_by(Task.kind)
        .order_by(func.count().desc(), Task.kind)).all()
    failed = db.execute(select(Task.kind, func.count()).where(
        Task.tenant_id == tenant_id, Task.status == "failed",
        *in_win(Task.updated_at)).group_by(Task.kind).order_by(func.count().desc())).all()

    drafts = n(select(func.count()).select_from(ContentItem).where(
        ContentItem.tenant_id == tenant_id, *in_win(ContentItem.created_at)))
    posted = select(func.count()).select_from(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status == "published",
        *in_win(ContentItem.updated_at))
    sent = select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.tenant_id == tenant_id, OutreachMessage.status == "sent",
        *in_win(OutreachMessage.sent_at))
    ideas = n(select(func.count()).select_from(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"),
        *in_win(Opportunity.created_at)))
    asked = n(select(func.count()).select_from(Approval).where(
        Approval.tenant_id == tenant_id, *in_win(Approval.created_at)))
    waiting = n(select(func.count()).select_from(Approval).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending"))

    spend_rows = db.execute(select(ModelUsage.mode, func.count(),
                                   func.coalesce(func.sum(ModelUsage.cost_usd_micros), 0))
                            .where(ModelUsage.tenant_id == tenant_id,
                                   *in_win(ModelUsage.created_at))
                            .group_by(ModelUsage.mode)).all()
    live_usd = sum(int(c) for m, _, c in spend_rows if m == "live") / 1e6
    live_calls = sum(int(k) for m, k, _ in spend_rows if m == "live")
    mock_calls = sum(int(k) for m, k, _ in spend_rows if m != "live")

    out = {"posts": n(posted.where(real_post())), "posts_mock": n(posted.where(~real_post())),
           "emails": n(sent.where(real_email())), "emails_mock": n(sent.where(~real_email()))}
    did = [words(k, int(c)) for k, c in done]
    tasks_done = sum(int(c) for _, c in done)
    tasks_failed = sum(int(c) for _, c in failed)

    lines = []
    if tasks_done:
        lines.append(f"Finished {tasks_done} job(s): " + ", ".join(did[:6])
                     + (f" and {len(did) - 6} more kinds" if len(did) > 6 else "") + ".")
    if ideas:
        lines.append(f"Found {ideas} new sourced idea(s).")
    if drafts:
        lines.append(f"Wrote {drafts} draft(s) for you to check. Nothing goes out without "
                     "your yes.")
    went = []
    if out["posts"]:
        went.append(f"{out['posts']} post(s)")
    if out["emails"]:
        went.append(f"{out['emails']} email(s)")
    lines.append(("Went out for real: " + " and ".join(went) + ".") if went else
                 "Nothing was posted or sent for real.")
    if out["posts_mock"] or out["emails_mock"]:
        lines.append(f"MOCK only (practice, nobody saw it): {out['posts_mock']} post(s), "
                     f"{out['emails_mock']} email(s).")
    if asked:
        lines.append(f"Asked for your yes {asked} time(s).")
    if tasks_failed:
        lines.append(f"{tasks_failed} job(s) failed: "
                     + ", ".join(words(k, int(c)) for k, c in failed[:3])
                     + ". See More → Safety for why.")

    nxt = next_action(db, tenant_id)
    if nxt.get("who") == "steady":
        one = {"text": nxt["text"], "where": nxt.get("where"), "link": nxt.get("link"),
               "source": "next_step"}
    elif waiting:
        one = {"text": f"Clear the {waiting} approval(s) waiting on you so work can carry on.",
               "where": WHERE["approvals"], "link": None, "source": "approvals"}
    else:
        one = {"text": "Nothing. Jackson can carry on by himself today.",
               "where": None, "link": None, "source": "none"}

    quiet = not (tasks_done or tasks_failed or drafts or ideas or asked or live_calls
                 or mock_calls or any(out.values()))
    return {"from": start.isoformat(), "to": end.isoformat(), "tz": zone, "quiet": quiet,
            "headline": ("Quiet night: Jackson didn't run anything." if quiet else
                         f"Overnight Jackson finished {tasks_done} job(s)"
                         + (f", {tasks_failed} failed" if tasks_failed else "")
                         + f" and spent ${live_usd:.2f} on AI."),
            "lines": lines if not quiet else [],
            "did": [{"kind": k, "count": int(c), "words": words(k, int(c))} for k, c in done],
            "failed": [{"kind": k, "count": int(c)} for k, c in failed],
            "spent": {"ai_usd": round(live_usd, 4), "ai_calls": live_calls,
                      "mock_calls": mock_calls,
                      "words": (f"${live_usd:.2f} on AI ({live_calls} real model call(s))"
                                + (f"; {mock_calls} MOCK call(s) cost nothing"
                                   if mock_calls else "")
                                + ".")},
            "went_out": out, "drafts": drafts, "ideas": ideas, "asked": asked,
            "waiting": waiting, "one_thing": one}


def brief_lines(r: dict) -> list[str]:
    """For the morning email (ADR-149)."""
    out = ["OVERNIGHT", f"- {r['headline']}"]
    out += [f"- {x}" for x in r["lines"]]
    out += [f"- Spent: {r['spent']['words']}",
            f"- The one thing for you: {r['one_thing']['text']}", ""]
    return out

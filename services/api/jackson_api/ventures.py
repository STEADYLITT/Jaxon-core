"""Ventures (ADR-063): Jackson's self-directed plans, run end to end after ONE approval.

A venture is a Launch with an ordered list of steps. Jackson invents the idea and the plan
(daily R&D scan, ADR-061); Steady approves the Launch once (scope, budget, window); then
the `venture_step` runner works through every step on its own:

- each step is a kind from STEPS, done with Jackson's real "hands" (connected accounts).
  Every action still goes through the policy engine: inside the Launch's scope and budget
  it runs with no further asks; anything outside it goes to the approvals inbox as always.
  Payments, account creation, sensitive data and live trades are never covered (launches.py).
- a step whose hand isn't connected, or a `human` step (create an account, verify a
  phone/ID, add a payment method, log in, create a server), becomes ONE clear request to
  Steady in the morning report. When he marks it done, the runner continues by itself.
- a failed step is recorded with its reason and the runner moves on; the morning report
  says what failed.
Nothing is invented: steps report what really happened (ids, counts) or that they failed.
"""

import dataclasses
import uuid
from datetime import UTC, datetime

from .worker_errors import NonRetryableError

# kind -> (hands any-of, what it does, params it takes). Hands are connection ids.
STEPS: dict[str, dict] = {
    "research": {"hands": [["research"]], "what": "Google search via Apify (cited results; "
                 "a capped spend inside the launch budget)", "params": ["terms"]},
    "social_post": {"hands": [["social", "models"]], "what": "write one post in the brand's "
                    "voice (claims and disclosure checked) and publish it to a social account "
                    "the Launch covers", "params": ["channel", "brief"]},
    "announce": {"hands": [["discord"], ["telegram"]], "what": "post an announcement in "
                 "Steady's Discord or Telegram community", "params": ["platform", "text"]},
    "ad_draft": {"hands": [["meta_ads"], ["tiktok_ads"]], "what": "draft a PAUSED ad "
                 "campaign (spends nothing until a Launch with ads switches it on)",
                 "params": ["platform", "name", "objective", "daily_budget_cents", "copy"]},
    "community_setup": {"hands": [["var:DISCORD_BOT_TOKEN", "var:DISCORD_GUILD_ID"]],
                        "what": "build out the community space Steady created once: channels "
                        "and roles (only the missing ones) and a pinned welcome; on Telegram, "
                        "pin the welcome", "params": ["platform", "channels", "roles",
                                                      "welcome"]},
    "community_bot": {"hands": [["var:DISCORD_BOT_TOKEN", "var:DISCORD_GUILD_ID"]],
                      "what": "run one of Jackson's own scheduled bots in the community: "
                      "watchlist (real market data, educational, not financial advice), promo "
                      "(Steady's own offer), role_sync (Whop access)",
                      "params": ["platform", "bot", "channel", "symbols", "text", "hour_utc",
                                 "days"]},
    "community_post": {"hands": [["reddit"]], "what": "one genuinely useful, disclosed post "
                       "in a public community where the audience already is (subreddit); "
                       "Jackson reads its rules first and skips it if they limit promotion; "
                       "paced, and tracked after 1 and 7 days",
                       "params": ["platform", "community", "brief"]},
    "human": {"hands": [], "what": "something only Steady can do (create an account, verify "
              "a phone or ID, add a payment method, log in, create a server); Jackson asks "
              "once and continues after", "params": ["ask"]},
}
STEP_STATUSES = ("pending", "running", "done", "failed", "waiting_human", "skipped")
MAX_STEPS = 25


def _hand_groups(kind: str, params: dict | None) -> list[list[str]]:
    """Which connections a step needs; a step aimed at one platform needs that one."""
    p = params or {}
    if kind == "announce" and p.get("platform") in ("discord", "telegram"):
        return [[str(p["platform"])]]
    if kind == "ad_draft" and p.get("platform") in ("meta", "tiktok"):
        return [[f"{p['platform']}_ads"]]
    if kind in ("community_setup", "community_bot") and p.get("platform") == "telegram":
        return [["var:TELEGRAM_BOT_TOKEN", "var:TELEGRAM_CHAT_ID"]]
    if kind == "community_bot" and p.get("bot") == "watchlist":
        return [[*STEPS[kind]["hands"][0], "var:ALPACA_PAPER_KEY_ID",
                 "var:ALPACA_PAPER_SECRET_KEY"]]
    return STEPS[kind]["hands"]


def hands_missing(kind: str, params: dict | None = None) -> list[str]:
    """Variable names still needed for a step, [] when one of its hand sets is ready."""
    from . import connections as C

    groups = _hand_groups(kind, params)
    if not groups:
        return []
    import os

    best = None
    for group in groups:
        miss = [v for cid in group for v in (
            ([cid[4:]] if not os.environ.get(cid[4:]) else []) if cid.startswith("var:")
            else C.missing(C.BY_ID[cid]))]
        if not miss:
            return []
        best = miss if best is None or len(miss) < len(best) else best
    return best or []


def clean_steps(raw: list, fallback_title: str = "") -> list[dict]:
    """Keep only known step kinds with their own params (the model can't invent hands)."""
    out = []
    for s in raw[:MAX_STEPS] if isinstance(raw, list) else []:
        if not isinstance(s, dict) or s.get("kind") not in STEPS:
            continue
        kind = s["kind"]
        params = {k: v for k, v in (s.get("params") or {}).items() if k in STEPS[kind]["params"]}
        if kind == "human" and not str(params.get("ask") or "").strip():
            continue
        out.append({"kind": kind, "title": str(s.get("title") or kind)[:200],
                    "params": params})
    return out


def scope_for(steps: list[dict], budget_usd: float | None, days: int | None) -> dict:
    """The Launch scope a plan needs, suggested to Steady (he sets the real one)."""
    social = sorted({str(s["params"].get("channel") or "").lower() for s in steps
                     if s["kind"] == "social_post" and s["params"].get("channel")})
    social += sorted({str(s["params"].get("platform")) for s in steps
                      if s["kind"] == "announce" and s["params"].get("platform")})
    social += sorted({"reddit" for s in steps if s["kind"] == "community_post"}
                     - set(social))
    social += sorted({str(s["params"].get("platform") or "discord") for s in steps
                      if s["kind"] in ("community_setup", "community_bot")} - set(social))
    ads = any(s["kind"] == "ad_draft" for s in steps)
    admin = any(s["kind"] == "community_setup" for s in steps)
    budget = max(0, int(round((budget_usd or 0) * 100)))
    d = max(1, min(int(days or 14), 90))
    return {"total_budget_cents": budget, "daily_cap_cents": max(budget // d, min(budget, 500)),
            "duration_days": d, "channels": {"social_accounts": social, "ads": ads,
                                             "shopify_publish": False, "email_lists": [],
                                             "community_admin": admin}}


# --- The runner ----------------------------------------------------------------------------

def _execute(ctx, kind: str, p: dict) -> dict:
    from . import ads, community, content, webresearch

    sub = lambda inp: dataclasses.replace(ctx, input=inp)  # noqa: E731
    if kind == "research":
        terms = [str(t) for t in (p.get("terms") or [])][:10]
        r = webresearch.research_handler(sub({"kind": "search", "terms": terms, "items": 20}))
        return {"results": r.output.get("results"), "artifact_id": r.output.get("artifact_id")}
    if kind == "social_post":
        g = content.generate_handler(sub({"channel": p.get("channel") or "instagram",
                                          "brief": str(p.get("brief") or ""), "count": 1}))
        made = (g.output.get("created") or [None])[0]
        if not made:
            raise NonRetryableError("no post was written (is the model connected?)")
        if not made["passed"]:
            raise NonRetryableError("the post failed its review (claims/disclosure); "
                                    "nothing was published")
        r = content.publish_handler(sub({"content_id": made["id"]}))
        return {"content_id": made["id"], **{k: v for k, v in r.output.items()
                                            if k in ("platform", "url", "external_id",
                                                     "connector", "status")}}
    if kind == "announce":
        r = community.announce_handler(sub({"platform": p.get("platform"),
                                            "text": str(p.get("text") or "")}))
        return dict(r.output)
    if kind == "community_setup":
        from . import community_factory as F
        return F.setup(ctx, p)
    if kind == "community_bot":
        from . import community_factory as F
        if p.get("bot") not in F.BOTS:
            raise NonRetryableError(f"bot must be one of {F.BOTS}")
        nxt = F.next_run(int(p.get("hour_utc") or 13), str(p.get("days") or "weekdays")
                         != "daily")
        return {"bot": p.get("bot"), "scheduled_from": nxt.isoformat(),
                "_follow_ups": [("community_bot", f"Bot: {p.get('bot')}",
                                 {"launch_id": str(ctx.input.get("_launch_id")),
                                  "params": p}, {"next_attempt_at": nxt})]}
    if kind == "community_post":
        from . import growth
        return growth.post(ctx, p)
    if kind == "ad_draft":
        r = ads.draft_handler(sub({k: p.get(k) for k in STEPS[kind]["params"]}))
        return {k: v for k, v in r.output.items() if k in ("ad_campaign_id", "platform",
                                                          "status", "external_id", "mode")}
    raise NonRetryableError(f"unknown step kind {kind}")


def step_handler(ctx):
    """Run the launch's next step; queue the one after. Stops (without failing) on a step
    that needs Steady, and resumes when he marks it done."""
    from sqlalchemy import select

    from .models import Launch, LaunchStep
    from .worker import TaskResult

    lid = uuid.UUID(str((ctx.input or {})["launch_id"]))
    with ctx.db_session() as db:
        la = db.get(Launch, lid)
        if la is None or la.tenant_id != ctx.tenant_id:
            raise NonRetryableError("launch not found")
        if la.status != "active":
            return TaskResult({"launch_id": str(lid), "stopped": f"launch is {la.status}"})
        step = db.scalar(select(LaunchStep).where(
            LaunchStep.launch_id == lid, LaunchStep.status.in_(("pending", "running")))
            .order_by(LaunchStep.seq).limit(1))
        if step is None:
            done = db.scalars(select(LaunchStep.status).where(LaunchStep.launch_id == lid)).all()
            return TaskResult({"launch_id": str(lid), "finished": True,
                               "done": done.count("done"), "failed": done.count("failed"),
                               "waiting_on_steady": done.count("waiting_human"),
                               "summary": f"plan finished: {done.count('done')} done, "
                                          f"{done.count('failed')} failed"})
        sid, kind, params, title = step.id, step.kind, dict(step.params or {}), step.title
        miss = hands_missing(kind, params)
        if kind == "human" or miss:
            step.status = "waiting_human"
            step.ask = (str(params.get("ask")) if kind == "human" else
                        f"Connect {', '.join(sorted(set(miss)))} in Railway so Jackson can: "
                        f"{title}")[:1000]
            step.updated_at = datetime.now(UTC)
            db.commit()
            return TaskResult({"launch_id": str(lid), "step": title, "waiting_on_steady":
                               step.ask, "summary": f"waiting on Steady: {step.ask}"})
        step.status, step.task_id, step.updated_at = "running", ctx.task_id, datetime.now(UTC)
        db.commit()
    from .growth import Skipped

    extra = []
    try:
        result, status = _execute(dataclasses.replace(ctx, input={
            **(ctx.input or {}), "_launch_id": str(lid), "_step_id": str(sid)}), kind,
            params), "done"
        extra = result.pop("_follow_ups", [])
    except Skipped as e:  # on purpose (a community's rules, pacing): recorded, plan moves on
        result, status = {"skipped": str(e)[:500]}, "skipped"
    except NonRetryableError as e:  # recorded; the plan moves on (approval waits propagate)
        result, status = {"error": str(e)[:500]}, "failed"
    with ctx.db_session() as db:
        step = db.get(LaunchStep, sid)
        step.status, step.result = status, result
        step.done_at = step.updated_at = datetime.now(UTC)
        db.commit()
    return TaskResult({"launch_id": str(lid), "step": title, "status": status, **result},
                      follow_ups=[*extra, ("venture_step", "Next venture step",
                                           {"launch_id": str(lid)})])


def waiting_on_steady(db, tenant_id) -> list[dict]:
    """Every one thing Jackson needs from Steady right now, across active ventures."""
    from sqlalchemy import select

    from .models import Launch, LaunchStep

    rows = db.execute(select(LaunchStep.id, LaunchStep.ask, LaunchStep.title, Launch.title,
                             Launch.id).join(Launch, Launch.id == LaunchStep.launch_id)
                      .where(LaunchStep.tenant_id == tenant_id,
                             LaunchStep.status == "waiting_human",
                             Launch.status.in_(("active", "paused")))
                      .order_by(LaunchStep.updated_at)).all()
    return [{"step_id": str(s), "ask": a or t, "step": t, "venture": lt, "launch_id": str(lid)}
            for s, a, t, lt, lid in rows]

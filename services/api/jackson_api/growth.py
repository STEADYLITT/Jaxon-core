"""Member growth (ADR-065): inside an approved venture, Jackson posts genuinely useful,
rules-compliant posts in public communities where the venture's audience already is, from
Steady's own connected account, and tracks how each did.

For every `community_post` step:
1. Read the community first: its rules and settings. Private, restricted, link-only or
   banned communities are skipped. Any rule about self-promotion, advertising, affiliate
   links or spam means Jackson does NOT post there (conservative on purpose), and the step
   is recorded as skipped with the rule's name.
2. Pace: at most one post per community per POST_GAP_DAYS and MAX_POSTS_PER_DAY per tenant.
   No cross-posting the same text, no fake accounts, no fake engagement, no voting.
3. The live model writes one value-first post with the rules in front of it. Every post
   ends with a plain disclosure ("Disclosure: I run <business>."). It is claims-checked.
   A MOCK model never posts (Rule Zero).
4. It is a PUBLIC_POST to "reddit": inside the Launch's social accounts it goes out with no
   per-post ask; otherwise it waits in the approvals inbox.
5. Tracking: `growth_track` reads the post back after 1 day and after 7 days (score,
   comments, upvote ratio, removed or not) exactly as Reddit reports it.
"""

import json
import re
import uuid
from datetime import UTC, datetime, timedelta

from .worker_errors import NonRetryableError

POST_GAP_DAYS = 7
MAX_POSTS_PER_DAY = 3
TRACK_AFTER = (timedelta(days=1), timedelta(days=7))
PROMO_RULE = re.compile(r"self[\s-]*promo|promotion|promoting|advertis|\bads?\b|affiliate|"
                        r"referral|spam|solicit|market(ing)? your|plug", re.I)
POST_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "body"],
               "properties": {"title": {"type": "string"}, "body": {"type": "string"}}}


class Skipped(Exception):
    """Not posting here, on purpose (rules, pacing). Recorded as a skipped step."""


def promo_rules(rules: list[dict]) -> list[str]:
    return [r["name"] or r["text"][:80] for r in rules
            if PROMO_RULE.search(f"{r.get('name', '')} {r.get('text', '')}")]


def disclosure(business: str) -> str:
    return f"Disclosure: I run {business}."


def _recent_posts(db, tenant_id, sub: str | None) -> int:
    from sqlalchemy import func, select

    from .models import LaunchStep

    since = datetime.now(UTC) - (timedelta(days=POST_GAP_DAYS) if sub else timedelta(days=1))
    q = select(func.count()).select_from(LaunchStep).where(
        LaunchStep.tenant_id == tenant_id, LaunchStep.kind == "community_post",
        LaunchStep.status == "done", LaunchStep.done_at >= since)
    if sub:
        q = q.where(func.lower(LaunchStep.result["community"].as_string()) == sub.lower())
    return db.scalar(q) or 0


def post(ctx, p: dict) -> dict:
    from .connectors import reddit as R
    from .connectors.claims import check_claims
    from .models import Business
    from .models_ai import ModelRequest
    from .policy import Action, Category

    if str(p.get("platform") or "reddit") != "reddit":
        raise NonRetryableError("community posts support reddit for now")
    sub = R.sub_name(p.get("community") or "")
    with ctx.db_session() as db:
        if _recent_posts(db, ctx.tenant_id, sub):
            raise Skipped(f"already posted in r/{sub} in the last {POST_GAP_DAYS} days")
        if _recent_posts(db, ctx.tenant_id, None) >= MAX_POSTS_PER_DAY:
            raise Skipped(f"{MAX_POSTS_PER_DAY} community posts already today")
        b = db.get(Business, ctx.business_id) if ctx.business_id else None
        business = b.name if b else ""
        db.rollback()
    if not business:
        raise NonRetryableError("the venture has no business to disclose")
    rd = R.reddit()
    about, rules = rd.about(sub), rd.rules(sub)
    if about.get("user_is_banned"):
        raise Skipped(f"the account is banned in r/{sub}")
    if about.get("subreddit_type") not in (None, "public"):
        raise Skipped(f"r/{sub} is {about.get('subreddit_type')}")
    if about.get("submission_type") == "link":
        raise Skipped(f"r/{sub} only takes links")
    blocked = promo_rules(rules)
    if blocked:
        raise Skipped(f"r/{sub} rules limit promotion ({'; '.join(blocked)[:200]}): "
                      "not posting there")
    system = (
        "Write ONE Reddit post for this community. It must be genuinely useful on its own "
        "(a lesson, a how-to, a real question for the community) and follow every rule "
        "below. Facts only from the brief; no ratings, reviews, testimonials, income or "
        "results claims; no links; no calls to buy; no pretending to be anyone but the "
        "business owner; write plainly. Rules of r/" + sub + ":\n"
        + "\n".join(f"- {r['name']}: {r['text']}" for r in rules)[:6000])
    resp = ctx.call_model("standard", ModelRequest(
        system=system, user=json.dumps({"business": business, "brief": str(
            p.get("brief") or "")[:3000], "community": sub}), max_tokens=3000,
        json_schema=POST_SCHEMA, effort="medium"))
    if resp.mode == "mock":
        raise NonRetryableError("the model is MOCK (set ANTHROPIC_API_KEY): nothing posted")
    d = json.loads(resp.text)
    title, body = str(d.get("title") or "").strip()[:300], str(d.get("body") or "").strip()
    if not title or not body:
        raise NonRetryableError("no post was written")
    if disclosure(business).lower() not in body.lower():
        body = f"{body}\n\n{disclosure(business)}"
    problems = check_claims(f"{title}\n{body}")
    if problems:
        raise NonRetryableError("the post fails the claims check: " + "; ".join(problems))
    ctx.authorize(Action(Category.PUBLIC_POST, f"reddit post in r/{sub}: {title[:120]}",
                         channel="social", target="reddit"))
    made = rd.submit(sub, title, body)
    step_id = str((ctx.input or {}).get("_step_id") or "")
    return {"platform": "reddit", "community": sub, "title": title, "post_id": made["id"],
            "url": made["url"], "rules_read": len(rules),
            "_follow_ups": [("growth_track", f"Track r/{sub} post",
                             {"step_id": step_id, "post_id": made["id"], "check": i},
                             {"next_attempt_at": datetime.now(UTC) + after})
                            for i, after in enumerate(TRACK_AFTER) if step_id]}


def track_handler(ctx):
    """Read a post back exactly as Reddit reports it and keep it on the step."""
    from .connectors import reddit as R
    from .models import LaunchStep
    from .worker import TaskResult

    inp = ctx.input or {}
    seen = R.reddit().info(str(inp["post_id"]))
    reading = {"checked_at": datetime.now(UTC).isoformat(), "found": seen is not None,
               **(seen or {})}
    with ctx.db_session() as db:
        st = db.get(LaunchStep, uuid.UUID(str(inp["step_id"])))
        if st is None or st.tenant_id != ctx.tenant_id:
            raise NonRetryableError("step not found")
        st.result = {**(st.result or {}), "tracked": [*(st.result or {}).get("tracked", []),
                                                      reading]}
        st.updated_at = datetime.now(UTC)
        db.commit()
    return TaskResult({"post_id": inp["post_id"], **{k: v for k, v in reading.items()
                                                     if k != "url"}})



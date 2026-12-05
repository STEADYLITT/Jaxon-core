"""Community factory (ADR-064): inside an approved venture, Jackson builds out a community
space Steady created once (Discord server / Telegram group) and runs his own bots there.

- setup: channels and roles (created only if missing, so it's safe to run again) and a
  welcome (drafted for Preview, pinned once Steady approves and presses Post). Discord
  needs DISCORD_BOT_TOKEN + DISCORD_GUILD_ID (the bot with Manage
  Channels / Roles / Messages); Telegram bots can't create groups, so on Telegram setup
  pins the welcome in TELEGRAM_CHAT_ID. A PRODUCTION_CHANGE on channel "community_admin":
  only a Launch that allows community admin covers it.
- bots, each a scheduled task in the venture's run that stops when the Launch does:
  * promo: Steady's own offer text (claims-checked), labelled as from the community's owner.
  * role_sync: Whop memberships -> Discord/Telegram access (community_sync).
  ADR-165: the welcome and every promo wait in Preview for Steady's yes on their exact
  words (the welcome then goes out on his Post press; the promo bot posts approved words
  on its schedule and waits on anything new). Each post is still a PUBLIC_POST.
"""

import dataclasses
import re
from datetime import UTC, datetime, timedelta

from .worker_errors import NonRetryableError

BOTS = ("promo", "role_sync")


def _names(v, limit: int = 12) -> list[str]:
    raw = v if isinstance(v, list) else str(v or "").split("|")
    out = []
    for x in raw:
        n = re.sub(r"[^a-z0-9\-]", "", str(x).strip().lower().replace(" ", "-"))[:100]
        if n and n not in out:
            out.append(n)
    return out[:limit]


def setup(ctx, p: dict) -> dict:
    from .connectors import community as K
    from .connectors.claims import check_claims
    from .policy import Action, Category

    platform = str(p.get("platform") or "discord")
    welcome = str(p.get("welcome") or "").strip()
    if welcome and check_claims(welcome):
        raise NonRetryableError("the welcome fails the claims check: "
                                + "; ".join(check_claims(welcome)))
    if platform == "telegram":
        K.telegram()  # connected, or one exact ask
        out = {"platform": "telegram", "channels_created": [], "roles_created": []}
        if welcome:
            out.update(_welcome(ctx, "telegram", welcome, {}))
        return out
    if platform != "discord":
        raise NonRetryableError("platform must be discord or telegram")
    channels, roles = _names(p.get("channels")), [str(r).strip()[:100] for r in (
        p.get("roles") if isinstance(p.get("roles"), list) else
        str(p.get("roles") or "").split("|")) if str(r).strip()][:10]
    d = K.discord_admin()
    ctx.authorize(Action(Category.PRODUCTION_CHANGE, f"set up Discord server: channels "
                         f"{', '.join(channels)}; roles {', '.join(roles)}",
                         channel="community_admin", target="discord"))
    have_ch = {c.get("name"): str(c.get("id")) for c in d.channels() if c.get("type") == 0}
    have_roles = {r.get("name") for r in d.roles()}
    made_ch, made_roles = [], []
    for name in channels:
        if name not in have_ch:
            have_ch[name] = str(d.create_channel(name).get("id"))
            made_ch.append(name)
    for name in roles:
        if name not in have_roles:
            d.create_role(name)
            made_roles.append(name)
    out = {"platform": "discord", "channels_created": made_ch, "roles_created": made_roles,
           "channels": sorted(have_ch)}
    if welcome:
        target = "welcome" if "welcome" in have_ch else (channels[0] if channels else None)
        if target and target in have_ch:
            out.update(welcome_channel=target,
                       **_welcome(ctx, "discord", welcome, {"channel": target}))
    return out


def _welcome(ctx, platform: str, text: str, target: dict) -> dict:
    """ADR-165: the welcome waits in Preview; Post pins it once Steady said yes."""
    from . import community_preview as CP

    cid = CP.draft(ctx, (ctx.input or {}).get("_launch_id"), platform, "welcome", "", text,
                   target)
    return {"welcome_content_id": cid, "welcome_waiting_for": CP.WAITING}


# --- Bots ----------------------------------------------------------------------------------

def next_run(hour_utc: int, weekdays: bool, now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    t = now.replace(hour=max(0, min(23, hour_utc)), minute=0, second=0, microsecond=0)
    if t <= now:
        t += timedelta(days=1)
    while weekdays and t.weekday() >= 5:
        t += timedelta(days=1)
    return t


def _post(ctx, platform: str, channel: str | None, text: str) -> str:
    from .connectors import community as K
    from .policy import Action, Category

    ctx.authorize(Action(Category.PUBLIC_POST, f"{platform} bot post: {text[:120]}",
                         channel="social", target=platform))
    if platform == "telegram":
        return K.telegram().post(text)
    d = K.discord_admin()
    ids = {c.get("name"): str(c.get("id")) for c in d.channels() if c.get("type") == 0}
    cid = ids.get(_names(channel or "general")[0] if channel else "general")
    if not cid:
        raise NonRetryableError(f"no #{channel} channel in the server (run setup first)")
    return d.post(cid, text)


def tick(ctx, p: dict) -> dict:
    """One run of a bot. Returns what it really did."""
    from . import community
    from .connectors.claims import check_claims

    bot, platform = str(p.get("bot")), str(p.get("platform") or "discord")
    if bot == "role_sync":
        r = community.sync_handler(dataclasses.replace(ctx, input={}))
        return {"bot": bot, **{k: v for k, v in r.output.items() if isinstance(v, int | str)}}
    if bot == "promo":
        text = str(p.get("text") or "").strip()
        if not text:
            raise NonRetryableError("a promo needs its text")
        problems = check_claims(text)
        if problems:
            raise NonRetryableError("the promo fails the claims check: " + "; ".join(problems))
        text = f"{text}\n\n(Promotion from this community's owner.)"
    else:
        raise NonRetryableError(f"bot must be one of {BOTS}")
    # ADR-165: the bot only posts words Steady approved in Preview. New or changed words
    # make one draft there and the bot waits.
    from . import community_preview as CP

    launch_id = p.get("_launch_id")
    if not CP.approved_words(ctx, launch_id, platform, "bot_promo", text):
        target = {"channel": _names(p.get("channel") or "general")[0]
                  if platform == "discord" else None}
        cid = CP.draft(ctx, launch_id, platform, "bot_promo", "", text, target)
        return {"bot": bot, "posted": False, "platform": platform, "content_id": cid,
                "waiting_for": "Steady's yes on these exact words in Preview"}
    mid = _post(ctx, platform, p.get("channel"), text)
    return {"bot": bot, "posted": True, "platform": platform, "message_id": mid,
            "characters": len(text)}


def bot_handler(ctx):
    """A scheduled bot inside a venture: runs, then queues its next run while the venture's
    Launch is active (it stops by itself when the Launch stops or ends)."""
    import uuid

    from .models import Launch
    from .worker import TaskResult

    inp = ctx.input or {}
    with ctx.db_session() as db:
        la = db.get(Launch, uuid.UUID(str(inp["launch_id"])))
        live = la is not None and la.status == "active" and (
            la.ends_at is None or la.ends_at > datetime.now(UTC))
        db.rollback()
    if not live:
        return TaskResult({"bot": inp.get("params", {}).get("bot"), "stopped":
                           "its venture's launch is no longer active"})
    p = dict(inp.get("params") or {})
    try:
        out = tick(ctx, {**p, "_launch_id": inp["launch_id"]})
    except NonRetryableError as e:  # recorded; the bot tries again next time
        out = {"bot": p.get("bot"), "posted": False, "error": str(e)[:300]}
    nxt = next_run(int(p.get("hour_utc") or 13), str(p.get("days") or "weekdays") != "daily")
    out["next_run_at"] = nxt.isoformat()
    return TaskResult(out, follow_ups=[("community_bot", f"Bot: {p.get('bot')}", inp,
                                        {"next_attempt_at": nxt})])

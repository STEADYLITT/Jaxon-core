"""ADR-165: community posts wait in Preview too.

ADR-163 put every social post behind Steady's word-for-word yes in Preview, even inside a
Launch. Reddit posts, Discord/Telegram announcements, the pinned welcome and the promo bot
still went straight out. Now each of them is a draft in Preview first:

- a plan's Reddit post, announcement or welcome becomes a draft; nothing goes out until
  Steady approves those exact words in Preview and presses Post (publish task);
- the promo bot posts on its schedule only words Steady approved in Preview; new or
  changed words make one draft and the bot waits (it says so in its run result).

There is no email-list sender in Jackson (email drafts are Steady's to load into Instantly,
ADR-162), so there is nothing to gate there.
"""

import os
import uuid

from sqlalchemy import select

from .worker_errors import NonRetryableError

COMMUNITY = ("reddit", "discord", "telegram")
WAITING = "Steady's look and yes in Preview, then Post"


def configured(channel: str) -> bool:
    from .connectors import community as K
    from .connectors import reddit as R

    if channel == "reddit":
        return R.configured()
    if channel == "telegram":
        return K.telegram_configured()
    return K.discord_admin_configured()


def _find(db, tenant_id, launch_id, channel: str, kind: str, body: str):
    from .models import ContentItem

    q = select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.channel == channel,
        ContentItem.kind == kind, ContentItem.body == body,
        ContentItem.status.in_(("draft", "in_review", "approved", "scheduled", "published")))
    q = q.where(ContentItem.launch_id == launch_id) if launch_id else q.where(
        ContentItem.launch_id.is_(None))
    return db.scalars(q.order_by(ContentItem.created_at.desc())).first()


def draft(ctx, launch_id, channel: str, kind: str, title: str, body: str,
          target: dict) -> str:
    """One reviewed draft in Preview (the same words twice make one draft). Never posts."""
    from .content import review
    from .models import ContentItem

    if channel not in COMMUNITY:
        raise NonRetryableError(f"{channel} isn't a community channel")
    lid = uuid.UUID(str(launch_id)) if launch_id else None
    rv = review({"channel": channel, "title": title, "body": body, "hashtags": []}, None)
    rv["target"] = dict(target)
    with ctx.db_session() as db:
        have = _find(db, ctx.tenant_id, lid, channel, kind, body)
        if have is not None:
            cid = str(have.id)
            db.rollback()
            return cid
        c = ContentItem(tenant_id=ctx.tenant_id, business_id=ctx.business_id,
                        run_id=ctx.run_id, launch_id=lid, channel=channel, kind=kind,
                        title=title[:300], body=body, hashtags=[], assets=[], review=rv,
                        status="in_review" if rv["passed"] else "draft")
        db.add(c)
        db.flush()
        cid = str(c.id)
        db.commit()
    return cid


def approved_words(ctx, launch_id, channel: str, kind: str, body: str):
    """The content id when Steady approved exactly these words in Preview, else None."""
    from .preview import approved

    lid = uuid.UUID(str(launch_id)) if launch_id else None
    with ctx.db_session() as db:
        c = _find(db, ctx.tenant_id, lid, channel, kind, body)
        ok = c is not None and approved(c) and not (c.review or {}).get("held")
        cid = str(c.id) if c is not None else None
        db.rollback()
    return cid if ok else None


def send(channel: str, kind: str, title: str, body: str, target: dict) -> dict:
    """Post approved words to Reddit, Discord or Telegram. The caller checked Preview and
    policy. Returns {post_id, url, connector, follow_ups}."""
    from .connectors import community as K
    from .connectors import reddit as R

    if channel == "reddit":
        sub = R.sub_name(str(target.get("community") or ""))
        made = R.reddit().submit(sub, title, body)
        from datetime import UTC, datetime

        from .growth import TRACK_AFTER

        step_id = str(target.get("step_id") or "")
        return {"post_id": made["id"], "url": made.get("url"), "connector": "reddit",
                "community": sub,
                "follow_ups": [("growth_track", f"Track r/{sub} post",
                                {"step_id": step_id, "post_id": made["id"], "check": i},
                                {"next_attempt_at": datetime.now(UTC) + after})
                               for i, after in enumerate(TRACK_AFTER) if step_id]}
    pin = kind == "welcome"
    if channel == "telegram":
        t = K.telegram()
        mid = t.post(body)
        if pin:
            t.pin(mid)
        return {"post_id": mid, "url": None, "connector": "telegram", "follow_ups": []}
    if channel != "discord":
        raise NonRetryableError(f"{channel} isn't a community channel")
    if kind == "announce":
        ch = os.environ.get("DISCORD_ANNOUNCE_CHANNEL_ID")
        if not (K.discord_configured() and ch):
            raise NonRetryableError("set DISCORD_BOT_TOKEN, DISCORD_GUILD_ID, "
                                    "DISCORD_MEMBER_ROLE_ID and DISCORD_ANNOUNCE_CHANNEL_ID")
        return {"post_id": K.discord().post(ch, body), "url": None, "connector": "discord",
                "follow_ups": []}
    d = K.discord_admin()
    want = str(target.get("channel") or "general")
    ids = {c.get("name"): str(c.get("id")) for c in d.channels() if c.get("type") == 0}
    cid = ids.get(want)
    if not cid:
        raise NonRetryableError(f"no #{want} channel in the server (run setup first)")
    mid = d.post(cid, body)
    if pin:
        d.pin(cid, mid)
    return {"post_id": mid, "url": None, "connector": "discord", "follow_ups": []}

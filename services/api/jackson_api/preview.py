"""ADR-161: Preview before posting.

Steady sees every draft exactly as it would go out (platform, length, the exact link and
whether it is a placeholder, the A/B version, which house rules it passed or failed, and
the media it needs or has), then approves, edits, rejects with a reason, or asks Jackson to
make it better. A post can only be posted when Steady approved THIS exact text in Preview
(`review.preview.hash` must match the text now). Any change clears that yes.

Emails and DMs that wait in the approvals inbox are shown here too with their full text.
Generated clips and voice-overs get a player, and a post with a clip can't be approved
until Steady says he watched it. Nothing here posts, sends or pays for anything.
"""

import hashlib
import re

from sqlalchemy import select

from .connectors.claims import check_claims
from .connectors.social import _media
from .house_rules import DISCLAIMER, hype, is_trading
from .models import Approval, Artifact, Business, ContentItem, MemoryRecord

WAITING = ("draft", "in_review", "approved")
LOOK = {  # channel: (how it shows, character limit, media it needs)
    "facebook": ("Facebook post", 63206, None),
    "instagram": ("Instagram caption", 2200, "a photo or a video (Instagram won't take "
                                             "text alone)"),
    "tiktok": ("TikTok caption", 2200, "a vertical video (TikTok is video only)"),
    "youtube_shorts": ("YouTube Shorts description", 5000, "a vertical video"),
    "x": ("X post", 280, None),
    "email": ("Email", 100_000, None),
    "blog": ("Blog post", 200_000, None),
    "reddit": ("Reddit post", 40_000, None),  # ADR-165
    "discord": ("Discord message", 2000, None),
    "telegram": ("Telegram message", 4096, None),
    "linkedin": ("LinkedIn post", 3000, None),
}
LINK = re.compile(r"https?://[^\s)>\]]+|\[[A-Z ]*LINK[^\]]*\]")
REJECT_KEY = "draft_rejected"
SAFE_VIDEO = ("No real person's face or likeness, no celebrities. No money, cash, P&L, account "
              "balances or trading screens showing gains. No on-screen claims of wins, income "
              "or results. Plain, honest, educational.")


def storyboard(script: str, seconds: int) -> str:
    """A still plan: one shot per sentence (at most 4), with rough timings."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", script or "") if p.strip()]
    parts = [p for p in parts if not p.startswith("http")][:4] or ["(no script)"]
    step = max(1, seconds // len(parts))
    return "\n".join(f"{i + 1}. {i * step}-{min(seconds, (i + 1) * step)}s: {p[:140]}"
                      for i, p in enumerate(parts))


def sha(text: str | None) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()[:16]


def has_placeholder(text: str | None) -> bool:
    """A marked placeholder link such as [BOOKING LINK: PLACEHOLDER ...] (ADR-162)."""
    return any(m.startswith("[") for m in LINK.findall(text or ""))


def where(target: dict | None, channel: str, kind: str) -> str | None:
    """ADR-167: where a community post goes, in plain words (None for other posts)."""
    t = target or {}
    if channel == "reddit" and t.get("community"):
        return f"r/{t['community']}"
    if channel == "discord":
        if kind == "announce":
            return "the Discord announcements channel"
        return f"#{t.get('channel') or 'general'} on Discord" + (
            " (pinned)" if kind == "welcome" else "") + (
            " (every bot run)" if kind == "bot_promo" else "")
    if channel == "telegram":
        return "the Telegram chat" + (" (pinned)" if kind == "welcome" else "") + (
            " (every bot run)" if kind == "bot_promo" else "")
    return None


def approved(c: ContentItem) -> bool:
    """Steady approved this exact text in Preview (and nothing changed since)."""
    pv = (c.review or {}).get("preview") or {}
    return bool(pv.get("hash")) and pv["hash"] == sha(c.body)


def rules(text: str, trading: bool, channel: str, assets: list) -> list[dict]:
    """Each house rule, passed or failed, in plain words."""
    from .reality import PLACEHOLDER

    h = {r.split("': ", 1)[-1].split(" (")[0]: r for r in hype(text)}
    claims = [x for x in check_claims(text) if x not in hype(text)]
    out = [
        {"rule": "No income, profit or win-rate claims",
         "ok": not any(k.startswith(("income", "win-rate")) for k in h),
         "why": "; ".join(v for k, v in h.items() if k.startswith(("income", "win-rate")))},
        {"rule": "No get-rich language", "ok": not any(k.startswith("get-rich") for k in h),
         "why": "; ".join(v for k, v in h.items() if k.startswith("get-rich"))},
        {"rule": "No fake urgency", "ok": not any(k.startswith("fake urgency") for k in h),
         "why": "; ".join(v for k, v in h.items() if k.startswith("fake urgency"))},
        {"rule": "No hype or guru talk", "ok": not any(k.startswith("hype") for k in h),
         "why": "; ".join(v for k, v in h.items() if k.startswith("hype"))},
        {"rule": "No unverifiable claims (guarantees, best, ratings)", "ok": not claims,
         "why": "; ".join(claims)},
        {"rule": "Real link (not a placeholder)",
         "ok": PLACEHOLDER not in text and not has_placeholder(text),
         "why": "a link is still a PLACEHOLDER" if PLACEHOLDER in text or
         has_placeholder(text) else ""},
    ]
    if trading:
        out.append({"rule": "Risk line at the end (trading education)",
                    "ok": DISCLAIMER.lower() in text.lower(),
                    "why": "" if DISCLAIMER.lower() in text.lower() else
                    f"add: {DISCLAIMER}"})
    need = LOOK.get(channel, ("", 0, None))[2]
    if need:
        videos, images = _media(assets)
        out.append({"rule": f"Has {need.split(' (')[0]}", "ok": bool(videos or images),
                    "why": "" if (videos or images) else f"needs {need}"})
    return out


def _clip(a: dict, arts: dict) -> dict | None:
    if a.get("kind") == "video" and a.get("artifact_id"):  # ADR-261: a file Jackson keeps
        return {"kind": "video", "url": None, "artifact_id": a["artifact_id"], "mock": False,
                "proof": a.get("proof"), "rights": a.get("rights")}
    if a.get("kind") == "video" or str(a.get("url", "")).split("?")[0].lower().endswith(
            (".mp4", ".mov", ".m4v", ".webm")):
        return {"kind": "video", "url": a.get("url"), "mock": bool(a.get("mock")),
                "proof": a.get("proof"), "rights": a.get("rights")}
    if a.get("kind") == "audio" and a.get("artifact_id") in arts:
        return {"kind": "audio", "artifact_id": a["artifact_id"], "mock": False,
                "proof": a.get("proof")}
    if a.get("url"):
        return {"kind": "image", "url": a.get("url"), "mock": bool(a.get("mock"))}
    return None


def item(c: ContentItem, biz: dict, arts: dict | None = None) -> dict:
    name, kind = biz.get(c.business_id, (None, None))
    trading = is_trading(name, kind)
    look, limit, need = LOOK.get(c.channel, (c.channel.title(), 100_000, None))
    text = c.body or ""
    tags = " ".join("#" + t.lstrip("#") for t in c.hashtags or [])
    count = len(text) + (len(tags) + 1 if tags else 0)
    from .reality import PLACEHOLDER

    links = [{"url": m, "placeholder": m.startswith("[") or PLACEHOLDER in m}
             for m in LINK.findall(text)]
    if PLACEHOLDER in text and not any(x["placeholder"] for x in links):
        links.append({"url": PLACEHOLDER, "placeholder": True})
    ab = c.ab or {}
    b = (ab.get("b") or {}).get("body")
    pv = (c.review or {}).get("preview") or {}
    media = [m for m in (_clip(a, arts or {}) for a in c.assets or []) if m]
    held = (c.review or {}).get("held")
    rs = rules(text, trading, c.channel, c.assets or [])
    return {
        "id": str(c.id), "business": name, "title": c.title, "channel": c.channel,
        "platform": look, "where": where((c.review or {}).get("target"), c.channel, c.kind),
        "status": c.status, "text": text, "hashtags": list(c.hashtags or []),
        "chars": count, "limit": limit, "over_limit": count > limit, "links": links,
        "media_needed": need, "media": media,
        "has_video": any(m["kind"] == "video" for m in media),
        "ab": {"chosen": ab.get("chosen", "A"),
               "angle": (ab.get("a") or {}).get("angle"),
               "other_angle": (ab.get("b") or {}).get("angle"), "other": b} if b else None,
        "rules": rs, "passed": all(r["ok"] for r in rs) and not held,
        "held": held, "trading": trading,
        "approved": approved(c), "watched": bool(pv.get("watched")) and approved(c),
        "approved_at": pv.get("at") if approved(c) else None,
        "stale": bool(pv.get("hash")) and not approved(c),
        "improving": bool((c.review or {}).get("improving")),
        "proposed": ((c.review or {}).get("proposed") or {}).get("text"),
        "proposed_for": ((c.review or {}).get("proposed") or {}).get("instruction"),
        "improve_failed": (c.review or {}).get("improve_failed"),
        "rejected_why": (c.review or {}).get("rejected_why"),
        "hash": sha(text),
    }


def messages(db, tenant_id) -> list[dict]:
    """Emails, DMs and paid-media plans waiting in the approvals inbox, full text."""
    rows = db.scalars(select(Approval).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending")
        .order_by(Approval.created_at.desc()).limit(100)).all()
    out = []
    for a in rows:
        d = a.description or ""
        low = d.lower()
        kind = ("paid media" if a.category == "spend" and ("video" in low or "voice" in low)
                else "email" if "email" in low or "subject" in low
                else "DM" if " dm" in f" {low}" or "message" in low
                else "post" if a.category == "public_post" else a.category)
        out.append({"id": str(a.id), "kind": kind, "category": a.category, "text": d,
                    "amount_cents": a.amount_cents, "chars": len(d),
                    "rules": [] if kind == "paid media" else rules(d, "steady trades" in low,
                                                                   "email", []),
                    "created_at": a.created_at.isoformat() if a.created_at else None})
    return out


def clips(db, tenant_id) -> list[dict]:
    """Every generated clip and voice-over Jackson has (videos live on content items;
    voice-overs are audio artifacts)."""
    out = []
    for c in db.scalars(select(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.status != "rejected")
            .order_by(ContentItem.created_at.desc()).limit(500)).all():
        for a in c.assets or []:
            if a.get("kind") == "video":
                out.append({"kind": "video", "content_id": str(c.id), "title": c.title,
                            "url": a.get("url"), "artifact_id": a.get("artifact_id"),
                            "mock": bool(a.get("mock")), "status": c.status,
                            "approved": approved(c),
                            "watched": bool(((c.review or {}).get("preview") or {})
                                            .get("watched")) and approved(c),
                            "platform": LOOK.get(c.channel, (c.channel,))[0],
                            "script": c.body})
    for art in db.scalars(select(Artifact).where(
            Artifact.tenant_id == tenant_id, Artifact.kind == "audio")
            .order_by(Artifact.created_at.desc()).limit(50)).all():
        m = art.meta or {}
        out.append({"kind": "audio", "artifact_id": str(art.id), "title": m.get("title"),
                    "voice": m.get("voice_id"), "chars": m.get("characters"),
                    "cost_cents": m.get("cost_cents"), "status": "generated",
                    "approved": False, "mock": False})
    return out


def page(db, tenant_id) -> dict:
    biz = {b.id: (b.name, getattr(b, "kind", None)) for b in db.scalars(
        select(Business).where(Business.tenant_id == tenant_id)).all()}
    items = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status.in_(WAITING))
        .order_by(ContentItem.created_at.desc()).limit(200)).all()
    rows = [item(c, biz) for c in items]
    msgs = messages(db, tenant_id)
    cl = clips(db, tenant_id)
    waiting = sum(1 for r in rows if not r["approved"] and not r["held"])
    return {"items": rows, "messages": msgs, "clips": cl, "lessons": lessons(db, tenant_id),
            "counts": {"drafts": len(rows), "approved": sum(r["approved"] for r in rows),
                       "waiting": waiting, "held": sum(1 for r in rows if r["held"]),
                       "messages": len(msgs), "clips": len(cl)},
            "line": (f"{waiting} draft(s) wait for your look. Nothing posts until you "
                     "approve it here and then press Post." if waiting else
                     "No drafts are waiting for your look.")}


def lessons(db, tenant_id, n: int = 8) -> list[str]:
    """Steady's reasons for rejecting earlier drafts, newest first."""
    return [r for r in db.scalars(select(MemoryRecord.content).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == REJECT_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())
        .limit(n)).all()]


def lessons_note(ctx) -> str:
    """The rejection reasons, for a drafting prompt ("" when there are none)."""
    try:
        with ctx.db_session() as db:
            got = lessons(db, ctx.tenant_id)
            db.rollback()
    except Exception:  # noqa: BLE001 - a prompt never fails for want of this
        return ""
    if not got:
        return ""
    return ("Steady rejected earlier drafts for these reasons; don't repeat them:\n- "
            + "\n- ".join(g[:200] for g in got))


def export_md(db, tenant_id) -> str:
    """Every waiting draft, email, DM and clip as one plain markdown file."""
    p = page(db, tenant_id)
    out = ["# Drafts waiting for your look", "",
           "Nothing here has been posted, sent or charged.", ""]
    for r in p["items"]:
        out += [f"## {r['platform']}: {r['title']}", "",
                f"- Business: {r['business'] or '-'}",
                f"- Status: {'APPROVED in Preview' if r['approved'] else r['status']}"
                + (f" (HELD: {r['held']})" if r["held"] else ""),
                f"- Characters: {r['chars']} of {r['limit']}",
                "- Link(s): " + (", ".join(
                    f"{x['url']}{' (PLACEHOLDER)' if x['placeholder'] else ''}"
                    for x in r["links"]) or "none"),
                f"- Media: {', '.join(m['kind'] for m in r['media']) or 'none'}"
                + (f" (needs {r['media_needed']})" if r["media_needed"] else ""),
                "- Rules: " + "; ".join(
                    f"{'PASS' if x['ok'] else 'FAIL'} {x['rule']}"
                    + (f" ({x['why']})" if x["why"] and not x["ok"] else "")
                    for x in r["rules"]), "", "**Version shown (A):**", "",
                *[f"> {line}" if line else ">" for line in r["text"].splitlines()], ""]
        if r["ab"]:
            out += [f"**Version B ({r['ab']['other_angle'] or 'other angle'}):**", "",
                    *[f"> {line}" if line else ">" for line in r["ab"]["other"].splitlines()],
                    ""]
    if p["messages"]:
        out += ["## Emails, DMs and paid-media plans in the approvals inbox", ""]
        for m in p["messages"]:
            out += [f"### {m['kind']}", "",
                    *[f"> {line}" if line else ">" for line in m["text"].splitlines()], ""]
    out += ["## Videos and voice-overs", ""]
    out += [f"- {c['kind']}: {c.get('title') or '-'} ("
            f"{'approved' if c.get('approved') else 'NOT approved'}"
            f"{', MOCK' if c.get('mock') else ''})" for c in p["clips"]] or ["- none"]
    return "\n".join(out) + "\n"


IMPROVE_SYSTEM = (
    "You rewrite one social post, email or DM for Steady, following his instruction. Keep "
    "every link and code exactly as given; never add a link. Keep the same platform and "
    "stay under the character limit. Return JSON {\"text\": \"...\"}.")


def improve_handler(ctx):
    """Rewrite one draft with Steady's instruction, under the house rules. The new words
    replace the draft and clear any Preview yes; if they fail the rules, the old words stay
    and the reason is shown."""
    import json
    import uuid

    from .models_ai.base import ModelRequest
    from .worker import NonRetryableError, TaskResult

    inp = ctx.input or {}
    with ctx.db_session() as db:
        c = db.get(ContentItem, uuid.UUID(inp["content_id"]))
        if c is None or c.tenant_id != ctx.tenant_id:
            raise NonRetryableError("draft not found")
        b = db.get(Business, c.business_id) if c.business_id else None
        before, channel = c.body or "", c.channel
        trading = is_trading(b.name if b else None)
        db.rollback()
    from .house_rules import VOICE, with_disclaimer
    from .reality import PLACEHOLDER

    limit = LOOK.get(channel, ("", 2200, None))[1]
    body = before.replace(f"\n\n{DISCLAIMER}", "") if trading else before
    resp = ctx.call_model("fast", ModelRequest(
        system="\n".join(x for x in (IMPROVE_SYSTEM, VOICE, lessons_note(ctx)) if x),
        user=json.dumps({"platform": LOOK.get(channel, (channel,))[0], "limit": limit,
                         "instruction": inp.get("instruction", "")[:500], "draft": body}),
        max_tokens=1500, json_schema={"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}))
    why, new = "", before
    if resp.mode != "live":
        why = "Claude isn't connected (MOCK): set ANTHROPIC_API_KEY. The draft is unchanged."
    else:
        try:
            got = str(json.loads(resp.text).get("text") or "").strip()
        except ValueError:
            got = ""
        links = set(LINK.findall(body))
        bad = check_claims(got) + [f"dropped the link {x}" for x in links if x not in got] + \
            [f"added a link {x}" for x in LINK.findall(got) if x not in links]
        if not got:
            bad.append("Claude returned nothing")
        if PLACEHOLDER in body and PLACEHOLDER not in got:
            bad.append("dropped the checkout placeholder")
        if len(got) > limit:
            bad.append(f"over the {limit}-character limit")
        if bad:
            why = "the rewrite broke the rules, so the old words stay: " + "; ".join(bad)[:300]
        else:
            new = with_disclaimer(got) if trading else got
    # The worker may never change the words or approve (DB grants): the rewrite is kept as
    # a suggestion. Steady's "Use this version" puts it in (as his edit), then he approves.
    with ctx.db_session() as db:
        c = db.get(ContentItem, uuid.UUID(inp["content_id"]))
        rv = dict(c.review or {})
        rv.pop("improving", None)
        if new != before:
            rv.pop("preview", None)  # whatever he approved before, he looks again
            rv["proposed"] = {"text": new, "instruction": inp.get("instruction", "")[:500],
                              "checks": check_claims(new)}
            rv.pop("improve_failed", None)
            if c.status == "approved":
                c.status = "in_review"
        else:
            rv["improve_failed"] = why
        c.review = rv
        db.commit()
    return TaskResult({"content_id": inp["content_id"], "changed": new != before,
                       "why": why, "summary": "draft rewritten" if new != before else why})


def counts(db, tenant_id) -> dict:
    """Home's card: how many drafts wait for Steady's look (cheap: no rendering)."""
    rows = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.status.in_(WAITING))
        .limit(500)).all()
    waiting = sum(1 for c in rows if not approved(c) and not (c.review or {}).get("held"))
    return {"waiting": waiting, "approved": sum(1 for c in rows if approved(c)),
            "line": (f"{waiting} draft(s) wait for your look. Nothing posts until you approve "
                     "it in Preview and press Post." if waiting else
                     "No drafts wait for your look. New drafts show up in Preview first.")}

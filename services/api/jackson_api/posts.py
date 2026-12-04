"""What has really been posted vs only drafted, per channel (ADR-125).

"Posted" counts only publishes Upload-Post confirmed (connector "upload-post"), with the
link it returned. A MOCK publish (Upload-Post not connected) is counted apart and never
called posted. Approved drafts are not posted until Steady presses Post."""

from sqlalchemy import select

from .connectors.social import missing_media
from .models import ContentItem, RunEvent, Task

WAITING = ("draft", "in_review", "approved")


def summary(db, tenant_id, live: bool, business_id=None) -> dict:
    q = select(ContentItem).where(ContentItem.tenant_id == tenant_id)
    if business_id is not None:
        q = q.where(ContentItem.business_id == business_id)
    items = db.scalars(q.order_by(ContentItem.updated_at.desc()).limit(500)).all()
    pub = {}
    for data, at in db.execute(select(RunEvent.data, RunEvent.created_at).where(
            RunEvent.tenant_id == tenant_id, RunEvent.type == "content.published")
            .order_by(RunEvent.created_at)).all():
        pub[str((data or {}).get("content_id"))] = (data or {}, at)
    failed = {}
    for inp, err in db.execute(select(Task.input, Task.error).where(
            Task.tenant_id == tenant_id, Task.kind == "content_publish",
            Task.status == "failed").order_by(Task.updated_at)).all():
        failed[str((inp or {}).get("content_id"))] = err
    ch: dict[str, dict] = {}
    rows = []
    for c in items:
        k = ch.setdefault(c.channel, {"channel": c.channel, "posted": 0, "mock_posted": 0,
                                      "approved_not_posted": 0, "drafts": 0, "scheduled": 0,
                                      "failed": 0, "links": []})
        ev, at = pub.get(str(c.id), ({}, None))
        real = c.status == "published" and ev.get("connector") not in (None, "mock")
        if c.status == "published":
            k["posted" if real else "mock_posted"] += 1
            if real and ev.get("url"):
                k["links"].append({"url": ev["url"], "title": c.title,
                                   "at": at.isoformat() if at else None})
        elif c.status == "approved":
            k["approved_not_posted"] += 1
        elif c.status == "scheduled" and str(c.id) in failed:
            k["failed"] += 1
        elif c.status == "scheduled":
            k["scheduled"] += 1
        elif c.status in ("draft", "in_review"):
            k["drafts"] += 1
        state = ("posted" if real else "mock_posted" if c.status == "published" else
                 "failed" if c.status == "scheduled" and str(c.id) in failed else
                 "approved_not_posted" if c.status == "approved" else c.status)
        from .preview import approved as previewed
        from .reality import PLACEHOLDER

        blocked = (missing_media(c.channel, c.assets or []) if c.status in WAITING else None)
        if c.status in WAITING and PLACEHOLDER in (c.body or ""):
            blocked = ("the checkout link is still a PLACEHOLDER: pick where this company "
                       "sells (More → Payments) or set the link on the Reality Test card "
                       "before posting")
        held = (c.review or {}).get("held")  # ADR-160 / ADR-153: never posted
        if held and c.status in WAITING:
            blocked = str(held) if str(held).startswith("held") else f"held: {held}"
        rows.append({"id": str(c.id), "channel": c.channel, "title": c.title,
                     "state": state, "url": ev.get("url") if real else None,
                     "scheduled_for": c.scheduled_for.isoformat() if c.scheduled_for else None,
                     "error": failed.get(str(c.id)) if c.status == "scheduled" else None,
                     "blocked": blocked, "body": (c.body or "")[:5000],
                     "previewed": previewed(c),  # ADR-161
                     "can_post": c.status in WAITING and not held, "ab": _ab(c.ab)})
    for k in ch.values():
        k["links"] = k["links"][-5:][::-1]
    total = {f: sum(k[f] for k in ch.values()) for f in
             ("posted", "mock_posted", "approved_not_posted", "drafts", "scheduled",
              "failed")}
    return {"upload_post_connected": live, "channels": sorted(ch.values(),
                                                               key=lambda x: x["channel"]),
            "total": total, "items": rows[:100]}


def plain_line(t: dict) -> str:
    """Home's one sentence, in plain words."""
    waiting = t["approved_not_posted"] + t["drafts"]
    head = (f"{t['posted']} post(s) have really gone out." if t["posted"] else
            "Nothing has been posted yet.")
    if waiting:
        head += (f" {waiting} draft(s) are waiting, and approving a draft does NOT post it: "
                 "nothing goes out until you press Post.")
    return head


def _ab(ab: dict | None) -> dict | None:
    """ADR-147: what the post card shows about the A/B variant (no full B text needed)."""
    if not ab or not (ab.get("b") or {}).get("body"):
        return None
    a, b = ab.get("a") or {}, ab["b"]
    return {"chosen": ab.get("chosen", "A"), "angle": a.get("angle"),
            "other_angle": b.get("angle"), "other": b["body"][:600],
            "checks": [{"ok": x["ok"], "words": x["words"]} for x in a.get("checks") or []]}

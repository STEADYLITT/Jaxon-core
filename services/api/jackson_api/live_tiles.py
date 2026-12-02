"""Live tiles (ADR-092): every tile reads real data where its connector is LIVE.

Read-only calls only, cached for TILE_TTL seconds per tenant so a page load never hammers
an API; each tile says when it was last updated and where the number came from.

- YouTube   channels.list statistics: subscribers, views, videos (YOUTUBE_CHANNEL_IDS)
- Shopify   productsCount: all products and drafts (read only; nothing is written)
- Whop      members (active / lapsed) and sales today and in 7 days, from the Whop rows
            the sync and the webhook keep (real rows; "updated" = the newest row)
- Resend    the last 100 emails by delivery state (delivered, bounced, ...)
- Claude    live calls and cost in 24 hours (ModelUsage rows)
- Health    connections LIVE / ERROR / MOCK from the watchdog's last tests

A connector that isn't configured is MOCK with the variable to set; a call that fails is
ERROR with the reason (never a made-up number).
"""

import os
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select

TILE_TTL = float(os.environ.get("TILE_TTL_SECONDS", "600"))
_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
RESEND = "https://api.resend.com/emails"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _http() -> httpx.Client:
    return httpx.Client(timeout=15)


def _tile(key, label, state, values=None, note="", source="", updated_at=None) -> dict:
    return {"key": key, "label": label, "state": state, "values": values or [],
            "note": note, "source": source, "updated_at": updated_at}


def _v(label: str, value, unit: str = "") -> dict:
    return {"label": label, "value": value, "unit": unit}


def youtube() -> dict:
    from .connectors import analytics as A

    need = [v for v, ok in (("YOUTUBE_API_KEY", bool(os.environ.get("YOUTUBE_API_KEY"))),
                            ("YOUTUBE_CHANNEL_IDS", bool(A._list("YOUTUBE_CHANNEL_IDS"))))
            if not ok]
    if need:  # ADR-100: name only what is actually missing
        return _tile("youtube", "YouTube channel", "MOCK", note="set " + " and ".join(need)
                     + (" (your channel ids, comma-separated, e.g. UC…)"
                        if need == ["YOUTUBE_CHANNEL_IDS"] else ""))
    with A._new_client() as c:
        body = A._check(c.get(A.YT, params={
            "part": "statistics", "id": ",".join(A._list("YOUTUBE_CHANNEL_IDS")[:50]),
            "key": os.environ["YOUTUBE_API_KEY"]}), "YouTube")
    subs = views = vids = 0
    hidden = False
    for it in body.get("items") or []:
        st = it.get("statistics") or {}
        if st.get("hiddenSubscriberCount"):
            hidden = True
        else:
            subs += int(st.get("subscriberCount") or 0)
        views += int(st.get("viewCount") or 0)
        vids += int(st.get("videoCount") or 0)
    n = len(body.get("items") or [])
    return _tile("youtube", "YouTube channel", "LIVE",
                 [_v("subscribers", None if hidden and not subs else subs),
                  _v("views", views), _v("videos", vids)],
                 note=f"{n} channel(s)" + (" · a subscriber count is hidden" if hidden else ""),
                 source="YouTube Data API", updated_at=_now())


def _shopify():
    from .connectors import shopify as S

    return S.backend_for({}, None, None)


def shopify() -> dict:
    from .connectors import shopify as S

    if S.live_config() is None:
        return _tile("shopify", "Shopify store", "MOCK",
                     note="set SHOPIFY_STORE_DOMAIN and SHOPIFY_CLIENT_ID + "
                          "SHOPIFY_CLIENT_SECRET")
    body = _shopify()._gql("{ all: productsCount { count } drafts: productsCount(query: "
                           "\"status:draft\") { count } active: productsCount(query: "
                           "\"status:active\") { count } }", {})
    if body.get("errors"):
        raise RuntimeError(str(body["errors"])[:160])
    d = body.get("data") or {}
    c = lambda k: int(((d.get(k) or {}).get("count")) or 0)  # noqa: E731
    return _tile("shopify", "Shopify store", "LIVE",
                 [_v("products", c("all")), _v("drafts", c("drafts")),
                  _v("active", c("active"))],
                 note="read only", source="Shopify Admin API", updated_at=_now())


def whop(db, tenant_id) -> dict:
    from .models import RevenueEntry, WhopMember
    from .offer_push import ACTIVE

    if not os.environ.get("WHOP_API_KEY"):
        return _tile("whop", "Whop", "MOCK", note="set WHOP_API_KEY")
    now = datetime.now(UTC)
    start = datetime.combine(now.date(), datetime.min.time(), UTC)
    m = {True: 0, False: 0}
    for st, n in db.execute(select(WhopMember.status, func.count()).where(
            WhopMember.tenant_id == tenant_id).group_by(WhopMember.status)).all():
        m[st in ACTIVE] += int(n)

    def sales(since):
        n, cents = db.execute(select(func.count(), func.coalesce(
            func.sum(RevenueEntry.amount_cents), 0)).where(
            RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop",
            RevenueEntry.kind == "actual", RevenueEntry.created_at >= since)).one()
        return int(n), int(cents)

    t, w = sales(start), sales(now - timedelta(days=7))
    newest = max([x for x in (
        db.scalar(select(func.max(WhopMember.updated_at)).where(
            WhopMember.tenant_id == tenant_id)),
        db.scalar(select(func.max(RevenueEntry.created_at)).where(
            RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop")))
        if x is not None], default=None)
    ever = int(db.scalar(select(func.count()).select_from(RevenueEntry).where(
        RevenueEntry.tenant_id == tenant_id, RevenueEntry.source == "whop")) or 0)
    if not ever:  # ADR-127: no rows means the sync hasn't read them, not "$0.00"
        from .models import Task

        last = db.execute(select(Task.status, Task.error, Task.output).where(
            Task.tenant_id == tenant_id, Task.kind == "whop_sync")
            .order_by(Task.created_at.desc()).limit(1)).first()
        if last is None:
            why = "no Whop sync has run yet; it runs on deploy and daily"
        elif last.status == "failed":
            why = f"the last Whop sync failed: {last.error}"
        elif last.status == "succeeded":
            o = last.output or {}
            why = (f"the last sync read {o.get('payments_seen', 0)} payments and "
                   f"{o.get('members_seen', 0)} memberships for {o.get('company_id')}")
        else:
            why = f"a Whop sync is {last.status}"
        return _tile("whop", "Whop", "ERROR" if last is not None and last.status == "failed"
                     else "LIVE",
                     [_v("active members", int(m.get(True, 0))),
                      _v("lapsed", int(m.get(False, 0)))],
                     note=f"no Whop sales synced yet: {why}",
                     source="Whop rows", updated_at=newest.isoformat() if newest else None)
    return _tile("whop", "Whop", "LIVE",
                 [_v("active members", int(m.get(True, 0))),
                  _v("lapsed", int(m.get(False, 0))),
                  _v("sales today", t[0]), _v("today", t[1], "cents"),
                  _v("sales 7 days", w[0]), _v("7 days", w[1], "cents")],
                 note="from the Whop sync and sales webhook" if newest else
                 "connected; no Whop rows synced yet",
                 source="Whop rows", updated_at=newest.isoformat() if newest else None)


def resend() -> dict:
    if not os.environ.get("RESEND_API_KEY"):
        return _tile("resend", "Email (Resend)", "MOCK", note="set RESEND_API_KEY")
    with _http() as c:
        r = c.get(RESEND, params={"limit": 100}, headers={
            "Authorization": f"Bearer {os.environ['RESEND_API_KEY'].strip()}"})
    from .connections import resend_reason, resend_send_only

    if resend_send_only(r):  # valid key, Sending access only: it cannot read delivery stats
        return _tile("resend", "Email (Resend)", "LIVE", [],
                     note="sending-only key: it can send, but delivery stats need a "
                          "Full access key", source="Resend API", updated_at=_now())
    if r.status_code >= 400:
        raise RuntimeError(f"Resend HTTP {r.status_code}: {resend_reason(r)}")
    rows = (r.json() or {}).get("data") or []
    by: dict[str, int] = {}
    for e in rows:
        k = str(e.get("last_event") or "unknown")
        by[k] = by.get(k, 0) + 1
    order = ("delivered", "opened", "clicked", "bounced", "complained", "sent", "queued")
    vals = [_v(k, by.pop(k)) for k in order if k in by] + [_v(k, n) for k, n in by.items()]
    return _tile("resend", "Email (Resend)", "LIVE", [_v("last emails", len(rows))] + vals,
                 note="delivery state of the last 100 emails", source="Resend API",
                 updated_at=_now())


def claude(db, tenant_id) -> dict:
    from .system_health import claude_proof

    p = claude_proof(db, tenant_id)
    if not p["key_set"]:
        return _tile("claude", "Claude", "MOCK", note="set ANTHROPIC_API_KEY")
    return _tile("claude", "Claude", "ERROR" if p["problem"] else "LIVE",
                 [_v("calls 24h", p["live_calls_24h"]),
                  _v("cost 24h", round(p["cost_usd_24h"] * 100), "cents"),
                  _v("drafts by Claude", p["drafts_by_claude_24h"])],
                 note=p["problem"], source="model usage rows",
                 updated_at=p["last_live_call_at"])


def health(db, tenant_id) -> dict:
    from . import connections as C
    from .routes_connections import _last_tests

    last = _last_tests(db, tenant_id)
    n = {"LIVE": 0, "ERROR": 0, "MOCK": 0}
    bad = []
    for c in C.CONNECTORS:
        st = C.status(c, last.get(c.id))["mode"]
        n[st] = n.get(st, 0) + 1
        if st == "ERROR":
            bad.append(c.name)
    newest = max((t["at"] for t in last.values() if t.get("at")), default=None)
    return _tile("health", "Connections", "ERROR" if bad else "LIVE",
                 [_v("live", n["LIVE"]), _v("error", n["ERROR"]), _v("mock", n["MOCK"])],
                 note=("failing: " + ", ".join(bad[:4])) if bad else "all configured ones pass",
                 source="connector watchdog", updated_at=newest)


REMOTE = {"youtube": youtube, "shopify": shopify, "resend": resend}


def tiles(db, tenant_id, refresh: bool = False) -> list[dict]:
    out = []
    for key, fn in REMOTE.items():
        ck = (str(tenant_id), key)
        hit = _CACHE.get(ck)
        if hit and not refresh and time.monotonic() - hit[0] < TILE_TTL:
            out.append({**hit[1], "cached": True})
            continue
        try:
            t = fn()
        except Exception as e:  # noqa: BLE001 - a failing API shows ERROR, never a number
            label = {"youtube": "YouTube channel", "shopify": "Shopify store",
                     "resend": "Email (Resend)"}[key]
            t = _tile(key, label, "ERROR", note=f"couldn't read: {str(e)[:140]}",
                      updated_at=_now())
        if t["state"] == "LIVE":  # ADR-100: a MOCK or ERROR tile is never kept stale
            _CACHE[ck] = (time.monotonic(), t)
        else:
            _CACHE.pop(ck, None)
        out.append({**t, "cached": False})
    for fn in (whop, claude, health):
        try:
            out.append({**fn(db, tenant_id), "cached": False})
        except Exception as e:  # noqa: BLE001
            out.append(_tile(fn.__name__, fn.__name__.title(), "ERROR",
                             note=f"couldn't read: {str(e)[:140]}"))
    order = ["whop", "youtube", "shopify", "resend", "claude", "health"]
    return sorted(out, key=lambda t: order.index(t["key"]) if t["key"] in order else 99)

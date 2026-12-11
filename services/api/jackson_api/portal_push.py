"""ADR-222: Jackson pushes her side of each funded deal to the Base44 investor portal, and
reads the seller leads from the Heartline public site into the Lead Hub.

The Base44 app (Heartline Investments) is a push receiver: POST
/api/public-routes/jackson-sync with header X-Jackson-Token, and GET
/api/public-routes/seller-leads with the same header. It works out funding, return,
total back and tax itself from purchase_price + rehab_budget + sourcing_fee and
return_percent, so Jackson sends those parts and checks first that they add up to the
same funding total Jackson shows her.

MOCK until BASE44_SYNC_URL and JACKSON_SYNC_TOKEN are both set (names only here). Never
sends ARV, comps, sale price, split, team profit or actual numbers. Only shared deals,
only once her money is committed, and never while Global Stop is on. Nothing here runs on
a timer: Steady presses Sync."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from . import flip, portal, re_hub
from .flip import Refused
from .models import MemoryRecord, Tenant

URL_ENV = "BASE44_SYNC_URL"
TOKEN_ENV = "JACKSON_SYNC_TOKEN"
SETTINGS_KEY = "portal_push:settings"
LOG_KEY = "portal_push:log"
SYNC_PATH = "/api/public-routes/jackson-sync"
LEADS_PATH = "/api/public-routes/seller-leads"
MOCK = ("MOCK: Jackson isn't pushing to the Base44 portal. Set BASE44_SYNC_URL (the "
        "published app address) and JACKSON_SYNC_TOKEN on the API service, and the same "
        "JACKSON_SYNC_TOKEN in the Base44 app's Secrets. Names only here.")
# Base44's stages start at Funded: a deal shows in her portal once her money is in.
NEVER_SENT = ("arv", "comps", "sale_price", "split", "team_profit", "actuals", "profit")


class Stopped(Exception):
    pass


def configured() -> bool:
    return bool(os.environ.get(URL_ENV)) and len(os.environ.get(TOKEN_ENV, "")) >= 24


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _rows(db, tenant_id, key: str):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _put(db, tenant_id, user_id, key: str, body: dict) -> None:
    old = next(iter(_rows(db, tenant_id, key)), None)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=key, impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body),
                        supersedes_id=old.id if old is not None else None))


def _get(db, tenant_id, key: str) -> dict:
    r = next(iter(_rows(db, tenant_id, key)), None)
    return json.loads(r.content) if r is not None else {}


def settings(db, tenant_id) -> dict:
    s = _get(db, tenant_id, SETTINGS_KEY)
    return {"investor_id": s.get("investor_id")}


def save_settings(db, tenant_id, user_id, raw: dict) -> dict:
    inv = raw.get("investor_id")
    if not isinstance(inv, str) or not inv.strip() or len(inv) > 64:
        raise Refused("investor_id: her investor record id from the Base44 app")
    _put(db, tenant_id, user_id, SETTINGS_KEY, {"investor_id": inv.strip()})
    return settings(db, tenant_id)


def stage(d: dict) -> str | None:
    """Jackson's stage and money to Base44's stage. None: not funded yet, not sent."""
    if (d.get("returned") or 0) > 0:
        return "Paid out"
    s = d.get("stage")
    if s == "sold":
        return "Sold"
    if s == "listed":
        return "Listed"
    if s == "rehab":
        return "Rehab"
    if s == "under_contract" and (d.get("deployed") or 0) > 0:
        return "Funded"
    return None


def payload(d: dict, investor_id: str) -> dict:
    """Her side of one deal in the Base44 jackson-sync shape. The parts must add up to the
    funding total Jackson shows her, or nothing is sent."""
    w = d["analysis"]["waterfall"]
    p = w["price_parts"]
    purchase = p["purchase"] + p["closing_buy"]
    rehab = p["rehab"] + p["buffer"] + p["extra_funding"] + (p.get("holding") or 0)
    fee = w["fee"]["amount"]
    if abs(purchase + rehab + fee - w["funds_required"]) > 0.01:
        raise Refused(f"{d['inputs']['address']}: the parts don't add up to the "
                      f"{w['funds_required']:,.2f} funding total, so it isn't sent")
    ret = flip.expected_return(d)
    return {"investor_id": investor_id, "deal_id": d["id"],
            "address": d["inputs"]["address"], "stage": stage(d),
            "purchase_price": round(purchase, 2), "rehab_budget": round(rehab, 2),
            "sourcing_fee": round(fee, 2), "return_percent": w["return"]["pct"],
            "expected_payout_date": ret["date"], "photos": [], "documents": []}


def _client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": "Jackson portal sync"})


def _stopped(db, tenant_id) -> bool:
    t = db.get(Tenant, tenant_id)
    return bool(t is not None and t.stopped_at)


def plan(db, tenant_id) -> dict:
    """What a sync would send, without sending."""
    inv = settings(db, tenant_id)["investor_id"]
    send, skip = [], []
    for d in portal._shared(db, tenant_id):
        st = stage(d)
        if st is None:
            skip.append({"id": d["id"], "address": d["inputs"]["address"],
                         "why": "not funded yet: her portal starts at Funded"})
            continue
        try:
            send.append(payload(d, inv or ""))
        except Refused as e:
            skip.append({"id": d["id"], "address": d["inputs"]["address"], "why": str(e)})
    return {"send": send, "skip": skip}


def sync(db, tenant_id, user_id, client: httpx.Client | None = None) -> dict:
    if _stopped(db, tenant_id):
        raise Stopped("Global Stop is on: nothing is sent to the portal until you turn it off")
    if not configured():
        raise Refused(MOCK)
    inv = settings(db, tenant_id)["investor_id"]
    if not inv:
        raise Refused("set her Base44 investor id first")
    p = plan(db, tenant_id)
    url = os.environ[URL_ENV].rstrip("/") + SYNC_PATH
    h = {"X-Jackson-Token": os.environ[TOKEN_ENV]}
    results = []
    own = client is None
    client = client or _client()
    try:
        for body in p["send"]:
            try:
                r = client.post(url, json=body, headers=h)
                ok = 200 <= r.status_code < 300
                results.append({"deal_id": body["deal_id"], "stage": body["stage"],
                                "ok": ok, "status": r.status_code})
            except httpx.HTTPError as e:
                results.append({"deal_id": body["deal_id"], "stage": body["stage"],
                                "ok": False, "status": None, "error": type(e).__name__})
    finally:
        if own:
            client.close()
    out = {"at": _now(), "sent": results, "skipped": p["skip"]}
    _put(db, tenant_id, user_id, LOG_KEY, out)
    return out


def pull_leads(db, tenant_id, user_id, client: httpx.Client | None = None) -> dict:
    """Seller-form leads from the public site into the Lead Hub, as the 'seller_form' list.
    The Lead Hub merges by address, so a repeat pull doesn't duplicate."""
    if _stopped(db, tenant_id):
        raise Stopped("Global Stop is on: the portal isn't read until you turn it off")
    if not configured():
        raise Refused(MOCK)
    url = os.environ[URL_ENV].rstrip("/") + LEADS_PATH
    own = client is None
    client = client or _client()
    try:
        r = client.get(url, params={"limit": 100},
                       headers={"X-Jackson-Token": os.environ[TOKEN_ENV]})
    except httpx.HTTPError as e:
        raise Refused(f"couldn't reach the portal ({type(e).__name__})") from None
    finally:
        if own:
            client.close()
    if r.status_code != 200:
        raise Refused(f"the portal answered {r.status_code}")
    data = r.json()
    leads = data if isinstance(data, list) else data.get("leads") or data.get("items") or []
    lines = ["address,notes"]
    for x in leads:
        addr = str(x.get("property_address") or x.get("address") or "").strip()
        if not addr:
            continue
        bits = [f"Condition: {x['condition']}" if x.get("condition") else "",
                f"How soon: {x.get('how_soon') or x.get('timeline')}"
                if x.get("how_soon") or x.get("timeline") else "",
                "From the Heartline seller form"]
        note = ". ".join(b for b in bits if b).replace('"', "'")
        lines.append(f'"{addr.replace(chr(34), chr(39))}","{note}"')
    if len(lines) == 1:
        return {"read": len(leads), "added": 0, "merged": 0}
    res = re_hub.import_rows(db, tenant_id, user_id, "\n".join(lines), "seller_form")
    return {"read": len(leads), **{k: res.get(k) for k in ("added", "merged")}}



def status(db, tenant_id) -> dict:
    return {"mode": "LIVE" if configured() else "MOCK", "vars": [URL_ENV, TOKEN_ENV],
            "note": None if configured() else MOCK, **settings(db, tenant_id),
            "plan": plan(db, tenant_id), "last": _get(db, tenant_id, LOG_KEY) or None,
            "never_sent": list(NEVER_SENT)}

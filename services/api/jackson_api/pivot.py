"""Track B pivot after 7 days with no sale (ADR-158).

The stop rule (ADR-153) stops a new idea with no real sale after 14 days or at the $20
cap. Halfway, on day 8, with no real sale yet, the hourly Track B check drafts ONE pivot
proposal for Steady from real data only, with up to three options:
  price  a lower test price (the idea's own price, about 40% off, not below $5), and the
         unposted post drafts rewritten to say it. Steady changes the Shopify draft price.
  hook   the unposted post drafts switched to their version B (a different angle that
         already passed the same checks), if they have one.
  idea   stop this test now and start the next ranked idea (never a stopped one), with a
         fresh 14 days and $20.
  keep   change nothing.
A pivot never restarts this test's 14-day clock or its $20 cap: price and hook changes
run on the same clock, so the stop rule still fires on day 15 if nothing sells. Only a
new idea starts a fresh test. Every change clears any approval on those drafts, so nothing
goes out without Post. Nothing is posted, sent or charged here.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

HALF_DAYS = 7
MIN_PRICE = 5.0
CUT = 0.6  # the new test price is about 60% of the old one
UNPOSTED = ("draft", "in_review", "approved")


def _test(db, tenant_id):
    from .reality import track_b_business

    b = track_b_business(db, tenant_id)
    return None if b is None or b.status == "stopped" else b


def _price(db, b) -> float | None:
    from .models import Opportunity

    try:
        o = db.get(Opportunity, uuid.UUID(str(b.source_id)))
    except (ValueError, TypeError):
        return None
    p = (o.economics or {}).get("price_usd") if o else None
    try:
        return float(p) if p is not None else None
    except (TypeError, ValueError):
        return None


def _new_price(old: float) -> float | None:
    p = max(MIN_PRICE, round(old * CUT) - 0.01 if old * CUT >= 6 else round(old * CUT, 2))
    return p if p < old else None


def _drafts(db, tenant_id, b):
    from .models import ContentItem

    return db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.business_id == b.id,
        ContentItem.kind == "post", ContentItem.status.in_(UNPOSTED))).all()


def _next_idea(db, tenant_id, b) -> dict | None:
    from .reality import rank

    r = rank(db, tenant_id)
    for x in [r["pick"], *r["top3"]]:
        if x and x["id"] != str(b.source_id):
            return x
    return None


def options(db, tenant_id, b, day: int | None = None) -> list[dict]:
    """What Steady can pick, from real rows only."""
    out = []
    days = f"{day - 1} days" if day and day > 1 else "the first week"
    old = _price(db, b)
    if old:
        new = _new_price(old)
        if new:
            out.append({"key": "price", "title": f"New price: ${new:g} instead of ${old:g}",
                        "old": old, "new": new,
                        "why": f"No one has bought at ${old:g} in {days}. A lower test price "
                               "checks whether price is what stops people. It's a test price, "
                               "not a forecast.",
                        "does": "Jackson rewrites the unposted post drafts to say the new "
                                "price (they need your Post again). You change the price on "
                                "the Shopify draft product."})
    drafts = _drafts(db, tenant_id, b)
    with_b = [c for c in drafts if (c.ab or {}).get("b") and (c.ab or {}).get("chosen",
                                                                            "A") == "A"]
    if with_b:
        a = (with_b[0].ab or {}).get("a", {}).get("angle") or "the first angle"
        bb = (with_b[0].ab or {}).get("b", {}).get("angle") or "another angle"
        out.append({"key": "hook", "title": f"New hook: switch to version B ({bb})",
                    "count": len(with_b),
                    "why": f"The posts so far lead with {a}. Version B leads with {bb}; it "
                           "passed the same checks.",
                    "does": f"Jackson switches {len(with_b)} unposted draft(s) to version B "
                            "(they need your Post again)."})
    nxt = _next_idea(db, tenant_id, b)
    if nxt:
        out.append({"key": "idea", "title": f"New idea: {nxt['title']}", "id": nxt["id"],
                    "why": f"Next best sourced idea ({nxt['line']}"
                           + (f", ${nxt['price_usd']:g}" if nxt.get("price_usd") else "")
                           + "). " + "; ".join(nxt.get("why", [])[:2])[:1].upper()
                           + "; ".join(nxt.get("why", [])[:2])[1:],
                    "does": "Jackson stops this test now (its posts are held) and starts the "
                            "new idea with a fresh 14 days and $20 cap."})
    out.append({"key": "keep", "title": "Keep going as is",
                "why": "Change nothing.",
                "does": "The stop rule still applies on day 15 if nothing sells."})
    return out


def due(db, tenant_id, now: datetime | None = None):
    """The running Track B test that has reached day 8 with no real sale, or None."""
    from .reality import _money_in

    b = _test(db, tenant_id)
    if b is None or b.created_at is None:
        return None
    now = now or datetime.now(UTC)
    day = (now - b.created_at).days + 1
    if day <= HALF_DAYS:
        return None
    sales, _ = _money_in(db, tenant_id, b.id, b.created_at)
    return None if sales else b


def proposal(db, tenant_id, business_id) -> dict | None:
    """The newest proposal for this test, with Steady's decision if any."""
    from .models import RunEvent

    rows = db.scalars(select(RunEvent).where(
        RunEvent.tenant_id == tenant_id,
        RunEvent.type.in_(("pivot.proposed", "pivot.decided")))
        .order_by(RunEvent.id)).all()
    p = None
    for r in rows:
        if r.data.get("business_id") != str(business_id):
            continue
        if r.type == "pivot.proposed":
            p = {**r.data, "run_id": str(r.run_id), "decided": None}
        elif p is not None:
            p["decided"] = r.data
    return p


def ensure(db, tenant_id, run_id, now: datetime | None = None) -> dict | None:
    """Draft the pivot proposal once per test, when it's due (the hourly check calls this;
    the caller commits)."""
    from .city import emit
    from .models import RunEvent
    from .reality import CAP_CENTS, DAYS, _money_out

    b = due(db, tenant_id, now)
    if b is None or proposal(db, tenant_id, b.id) is not None:
        return None
    now = now or datetime.now(UTC)
    day = (now - b.created_at).days + 1
    data = {"business_id": str(b.id), "name": b.name, "day": day, "days": DAYS,
            "cents_out": _money_out(db, tenant_id, b.id), "cap_cents": CAP_CENTS,
            "made_at": now.isoformat(), "options": options(db, tenant_id, b, day),
            "rule": f"A pivot doesn't restart the clock: this test still stops on day "
                    f"{DAYS + 1} with no real sale, or at ${CAP_CENTS / 100:.0f} spent. Only "
                    "a new idea starts a fresh test."}
    db.add(RunEvent(tenant_id=tenant_id, run_id=run_id, type="pivot.proposed", data=data))
    emit(db, tenant_id, "pivot.proposed", from_=("ceo", "steady"), payload={
        "name": b.name, "business_id": str(b.id), "day": day,
        "options": [o["key"] for o in data["options"]]})
    return data


def _replace_price(text: str, old: float, new: float) -> str:
    for o in {f"${old:g}", f"${old:.2f}"}:
        text = text.replace(o, f"${new:g}")
    return text


def decide(db, tenant_id, user_id, business_id, choice: str) -> dict:
    """Steady's pick. Applies it (drafts only) and records it; the caller commits."""
    from . import copywriting as W
    from .city import emit
    from .governance import audit
    from .models import Business, Opportunity, RunEvent

    b = db.get(Business, business_id)
    if b is None or b.tenant_id != tenant_id or b.source_system != "reality_test":
        raise LookupError("no such Track B test")
    p = proposal(db, tenant_id, b.id)
    if p is None:
        raise LookupError("no pivot proposal for this test")
    if p["decided"] is not None:
        raise ValueError(f"already decided: {p['decided']['choice']}")
    opt = next((o for o in p["options"] if o["key"] == choice), None)
    if opt is None:
        raise ValueError("that option isn't on the proposal")
    if b.status == "stopped" and choice != "keep":
        raise ValueError("this test was already stopped by the stop rule")
    done: dict = {"choice": choice, "posted": False, "sent": False}
    if choice == "price":
        changed = 0
        for c in _drafts(db, tenant_id, b):
            body = _replace_price(c.body, opt["old"], opt["new"])
            ab = dict(c.ab or {})
            if ab.get("b") and ab["b"].get("body"):
                ab["b"] = {**ab["b"], "body": _replace_price(ab["b"]["body"], opt["old"],
                                                             opt["new"])}
            if body != c.body or ab != (c.ab or {}):
                c.body, c.ab = body, ab or None
                c.status, c.approved_by = "in_review", None
                changed += 1
        o = db.get(Opportunity, uuid.UUID(str(b.source_id)))
        if o is not None:
            o.economics = {**(o.economics or {}), "price_usd": opt["new"],
                           "price_was_usd": opt["old"]}
        done.update(drafts_changed=changed,
                    for_you=f"Change the Shopify draft product's price to ${opt['new']:g}.")
    elif choice == "hook":
        changed = 0
        for c in _drafts(db, tenant_id, b):
            ab = c.ab or {}
            if ab.get("b") and ab.get("chosen", "A") == "A":
                c.body, c.ab = W.swap(ab, c.body)
                c.status, c.approved_by = "in_review", None
                changed += 1
        done.update(drafts_changed=changed)
    elif choice == "idea":
        from .reality import start
        from .weekly_review import stop_test

        stop_test(db, tenant_id, b, "Steady chose a new idea (pivot on day "
                                    f"{p['day']})", user_id)
        db.flush()
        done.update(started=start(db, tenant_id, user_id))
    db.add(RunEvent(tenant_id=tenant_id, run_id=uuid.UUID(p["run_id"]), type="pivot.decided",
                    data={"business_id": str(b.id), "choice": choice, "by": str(user_id),
                          "at": datetime.now(UTC).isoformat(), "result": done}))
    audit(db, tenant_id, user_id, "pivot.decided", "Business", b.id, choice=choice)
    emit(db, tenant_id, "pivot.decided", from_=("ceo", "steady"), payload={
        "name": b.name, "business_id": str(b.id), "choice": choice})
    return done


def card(db, tenant_id) -> dict | None:
    """Home: the pivot proposal for the running (or just pivoted) test, if there is one."""
    from .reality import track_b_business

    b = track_b_business(db, tenant_id)
    if b is None:
        return None
    p = proposal(db, tenant_id, b.id)
    if p is None:
        return None
    return {"business_id": str(b.id), "name": p["name"], "day": p["day"],
            "days": p["days"], "cents_out": p["cents_out"], "cap_cents": p["cap_cents"],
            "options": p["options"], "rule": p["rule"], "decided": p["decided"],
            "stopped": b.status == "stopped"}

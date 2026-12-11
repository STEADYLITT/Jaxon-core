"""ADR-209: the API the investor portal (a separate Base44 app) reads and writes.

Read-only deal numbers for deals Steady chose to share, her yes/no, and her "money
landed" reports. Jackson only provides the API: the portal is not built here.

- One token (`INVESTOR_PORTAL_TOKEN`) for one tenant (`INVESTOR_PORTAL_TENANT_ID`). Until
  both are set the API answers MOCK (503) and shares nothing.
- Only deals Steady shared, only on fixed-return funding, only when the protected return
  gate passes (ADR-213), only her side: what she funds as two lines (price + the Jackson
  sourcing service fee), her return %, the amount returned, the expected return date, the
  status, the fee release, additional-funds requests and her payouts. Never the ARV, comps,
  sale price, team profit, split, taxes, ledger, notes or other deals.
- Her yes/no is recorded as hers (via the portal). Money she reports as landed waits for
  Steady to confirm against the bank before it touches the ledger.
"""

from __future__ import annotations

import hmac
import json
import os
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select

from . import deal_money, flip, waterfall
from .flip import Refused, _num
from .models import MemoryRecord

TOKEN_ENV = "INVESTOR_PORTAL_TOKEN"
TENANT_ENV = "INVESTOR_PORTAL_TENANT_ID"
LANDED_KEY = "flip:landed:"
MOCK = ("MOCK: the investor portal isn't connected. Set INVESTOR_PORTAL_TOKEN and "
        "INVESTOR_PORTAL_TENANT_ID on the API service (names only here), then give the same "
        "token to the Base44 portal app.")


def configured() -> bool:
    return bool(os.environ.get(TOKEN_ENV)) and bool(os.environ.get(TENANT_ENV))


def tenant() -> uuid.UUID | None:
    try:
        return uuid.UUID(os.environ.get(TENANT_ENV, ""))
    except ValueError:
        return None


def token_ok(header: str | None) -> bool:
    want = os.environ.get(TOKEN_ENV, "")
    got = (header or "").removeprefix("Bearer ").strip()
    return bool(want) and len(want) >= 24 and hmac.compare_digest(want, got)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def share(db, tenant_id, user_id, deal_id: str, on: bool) -> dict:
    rows = flip._rows(db, tenant_id, deal_id)
    if not rows:
        raise KeyError(deal_id)
    cur = json.loads(rows[-1].content)
    if on and cur["inputs"].get("investor_terms") != "flat":
        raise Refused("only deals on fixed-return funding can be shared")
    if on:
        why = flip.blocked(flip._out(rows[-1]))
        if why:  # ADR-213: never pushed to the portal; change the inputs instead
            raise Refused(why)
    return flip._write(db, tenant_id, user_id, deal_id,
                       {**cur, "portal_share": bool(on),
                        "portal_shared_at": _now() if on else None}, rows[-1])


def _her_view(db, tenant_id, d: dict) -> dict:
    """Her side of one deal. Built field by field: nothing team-side leaks through."""
    n = flip.investor_numbers(d, deal_money.memo_money(db, tenant_id, d))
    lg = deal_money.ledger(db, tenant_id, d["id"])
    paid = [{"kind": e["kind"], "label": e["label"], "date": e["date"],
             "principal": e.get("principal"), "return": e.get("return"),
             "amount": e["amount"]}
            for e in lg["entries"] if e["kind"] in ("investor_payout", "rolled_into_deal")]
    return {
        "id": d["id"], "address": d["inputs"]["address"], "status": n["status"],
        "source": d["inputs"].get("deal_source") or "jackson",
        "projected": {
            "funds_you_provide": n["you_fund"],
            "price_line": {"label": n["price_line_label"], "amount": n["price_line"]},
            "fee_line": {"label": n["fee_line_label"], "amount": n["fee_line"],
                         "what": ("What our service company charges you for using Jackson "
                                  "to find and analyze this deal. No contract is assigned or "
                                  "sold to you. Its own line, shown to you before you "
                                  "decide; never part of the price.")},
            "adds_up": n["adds_up"],
            "return_pct": n["return_pct"], "amount_returned": n["amount_returned"],
            "expected_return_date": n["expected_return"]["date"],
            "expected_return": n["expected_return"]["words"],
            "note": waterfall.PROJECTED},
        "fee_terms": n["fee_terms"], "refund_policy": n["refund_policy"],
        "security": n["security"],
        "fee_release": n["fee_release"] or {
            "line": "Jackson sourcing service fee released at purchase closing",
            "amount": n["fee_line"], "date": None,
            "status": "not yet: released from escrow at purchase closing"},
        "capital_calls": n["capital_calls"],
        "payouts": paid,
        "your_answer": d.get("decision"),
        "your_answer_via": d.get("decision_via"),
        "committed": d.get("committed"), "deployed": d.get("deployed"),
        "returned": d.get("returned"),
    }


def _shared(db, tenant_id) -> list[dict]:
    return [d for d in flip.deals(db, tenant_id)
            if d.get("portal_share") and d["analysis"].get("waterfall")
            and not flip.blocked(d)]  # ADR-213: a BLOCKED deal is never in her portal


def deals(db, tenant_id) -> dict:
    return {"deals": [_her_view(db, tenant_id, d) for d in _shared(db, tenant_id)],
            "as_of": _now(), "note": "Projected numbers from our estimates, not a promise."}


def deal(db, tenant_id, deal_id: str) -> dict:
    for d in _shared(db, tenant_id):
        if d["id"] == deal_id:
            return {**_her_view(db, tenant_id, d),
                    "money_landed": landed(db, tenant_id, deal_id)}
    raise KeyError(deal_id)


def decide(db, tenant_id, deal_id: str, raw: dict) -> dict:
    deal(db, tenant_id, deal_id)  # shared, or KeyError
    v = raw.get("decision")
    if v not in ("yes", "no"):
        raise Refused("decision: yes or no")
    flip.move(db, tenant_id, None, deal_id, {"decision": v})
    rows = flip._rows(db, tenant_id, deal_id)
    cur = json.loads(rows[-1].content)
    flip._write(db, tenant_id, None, deal_id,
                {**cur, "decision_via": "investor portal", "decision_at": _now(),
                 "decision_note": " ".join(str(raw.get("note") or "").split())[:500]},
                rows[-1])
    return deal(db, tenant_id, deal_id)


def decide_call(db, tenant_id, deal_id: str, call_id: str, raw: dict) -> dict:
    """Her answer to a request for additional funds (ADR-213)."""
    deal(db, tenant_id, deal_id)  # shared and PROTECTED, or KeyError
    deal_money.decide_call(db, tenant_id, deal_id, call_id, raw.get("decision"))
    return deal(db, tenant_id, deal_id)


# --- money landed: her report, then Steady's confirmation against the bank ---

def _landed_rows(db, tenant_id, deal_id: str):
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{LANDED_KEY}{deal_id}",
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))
    return r, (json.loads(r.content) if r is not None else [])


def _landed_put(db, tenant_id, user_id, deal_id: str, items: list, old) -> None:
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="hypothesis", key=f"{LANDED_KEY}{deal_id}",
                        content=json.dumps(items), impact="low",
                        source_type="owner" if user_id else "connector",
                        created_by_user=user_id, supersedes_id=old.id if old else None))
    db.flush()


def landed(db, tenant_id, deal_id: str) -> list[dict]:
    return _landed_rows(db, tenant_id, deal_id)[1]


def report_landed(db, tenant_id, deal_id: str, raw: dict) -> dict:
    d = deal(db, tenant_id, deal_id)
    if d["your_answer"] != "yes":
        raise Refused("record your yes on this deal first")
    amount = _num(raw.get("amount"), "amount", 0.01, 100_000_000)
    if amount is None:
        raise Refused("amount: the dollars sent")
    try:
        when = date.fromisoformat(str(raw.get("date") or ""))
    except ValueError:
        raise Refused("date: YYYY-MM-DD") from None
    if when > datetime.now(UTC).date():
        raise Refused("date: not in the future")
    ref = " ".join(str(raw.get("reference") or "").split())[:80]
    if not ref:
        raise Refused("reference: the wire or transfer reference")
    old, items = _landed_rows(db, tenant_id, deal_id)
    for x in items:
        if x["reference"] == ref:
            return x  # the same report again: no duplicate
    if len(items) >= 50:
        raise Refused("too many reports on this deal")
    x = {"id": uuid.uuid4().hex[:10], "amount": round(amount, 2), "date": when.isoformat(),
         "reference": ref, "status": "reported", "reported_at": _now()}
    _landed_put(db, tenant_id, None, deal_id, items + [x], old)
    return x


def confirm_landed(db, tenant_id, user_id, deal_id: str, landed_id: str,
                   ok: bool) -> list[dict]:
    """Steady (owner or admin) checked the escrow statement: confirmed goes into the ledger
    as "funds confirmed in escrow" (confirmed by him) and counts as deployed; rejected stays
    on record as not received."""
    old, items = _landed_rows(db, tenant_id, deal_id)
    x = next((i for i in items if i["id"] == landed_id), None)
    if x is None:
        raise KeyError(landed_id)
    if x["status"] != "reported":
        raise Refused(f"already {x['status']}")
    x["status"] = "confirmed" if ok else "not received"
    x["checked_at"] = _now()
    _landed_put(db, tenant_id, user_id, deal_id, items, old)
    if ok:
        deal_money.add_entry(db, tenant_id, user_id, deal_id, {
            "date": x["date"], "kind": "escrow_funds_confirmed", "amount": x["amount"],
            "party": "Investor (via portal, confirmed)", "note": f"ref {x['reference']}"},
            confirmed=True)
        total = sum(i["amount"] for i in items if i["status"] == "confirmed")
        cur = flip.get(db, tenant_id, deal_id)
        if total > (cur.get("deployed") or 0):
            flip.move(db, tenant_id, user_id, deal_id, {"deployed": total})
    return items


def ready(db, tenant_id) -> dict:
    """ADR-221: the deals Steady could present next. Ready means fixed-return terms, the
    funding numbers filled and the protected return gate passed. Presenting is still his
    tap (PUT .../portal); nothing is shared from here."""
    out = {"ready": [], "not_yet": []}
    for d in flip.deals(db, tenant_id):
        if d.get("portal_share") or d.get("stage") in ("sold", "dead"):
            continue
        a = d["analysis"]
        needs = []
        if d["inputs"].get("investor_terms") != "flat":
            needs.append("switch the funding to fixed-return terms")
        if not a.get("waterfall"):
            needs.append("fill the funding numbers so her side can be worked out")
        why = flip.blocked(d)
        if why:
            needs.append(why)
        item = {"id": d["id"], "address": d["inputs"]["address"],
                "source": d["inputs"].get("deal_source") or "jackson",
                "stage": d.get("stage"), "profit": a.get("profit"),
                "verdict": a.get("verdict"), "needs": needs}
        (out["not_yet"] if needs else out["ready"]).append(item)
    return out


def status(db, tenant_id) -> dict:
    """For Steady's console: is it connected (names only), what is shared, what is waiting."""
    shared = _shared(db, tenant_id)
    waiting = []
    for d in flip.deals(db, tenant_id):
        for x in landed(db, tenant_id, d["id"]):
            if x["status"] == "reported":
                waiting.append({"deal_id": d["id"], "address": d["inputs"]["address"], **x})
    on = configured() and tenant() == tenant_id
    return {"mode": "LIVE" if on else "MOCK", "connected": on,
            "vars": [TOKEN_ENV, TENANT_ENV], "note": None if on else MOCK,
            "shared": [{"id": d["id"], "address": d["inputs"]["address"]} for d in shared],
            "waiting": waiting,
            **ready(db, tenant_id),
            "preview": _her_view(db, tenant_id, shared[0]) if shared else None,
            "blocked": [{"id": d["id"], "address": d["inputs"]["address"],
                         "why": flip.blocked(d)} for d in flip.deals(db, tenant_id)
                        if d.get("portal_share") and flip.blocked(d)],
            "endpoints": ["GET /portal/v1/deals", "GET /portal/v1/deals/{id}",
                          "POST /portal/v1/deals/{id}/decision {decision: yes|no, note}",
                          "POST /portal/v1/deals/{id}/money-landed {amount, date, "
                          "reference}",
                          "POST /portal/v1/deals/{id}/capital-calls/{call_id} {decision: "
                          "approve|decline}"],
            "auth": "Authorization: Bearer <INVESTOR_PORTAL_TOKEN>"}

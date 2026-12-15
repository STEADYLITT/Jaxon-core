"""ADR-203: seller marketing. The seller form goes live, every lead is captured with its
consent record, follow-up starts at once, and marketing money moves only after a yes.

The form:
- Off until the owner turns it on. Then the landing page (ADR-191 wording) is served at
  /f/<tenant>/<key>, a long random key, and its form really posts.
- Every submission becomes a Lead Hub lead (list "Seller form") and a traced owner with
  the exact consent record: whether they ticked the text box, when, and how ("ticked the
  text-consent box on our seller form").
- Abuse guards: a hidden honeypot field, length limits, and at most 100 leads a day.

Instant follow-up, inside the rules:
- The first follow-up text (only if they ticked the box) and email (if they gave one) go
  into Preview at once, filled in with their name and address.
- If the owner allowed it, the text is also queued for sending: it still passes the gate
  (consent, A2P, quiet hours) and waits in Approvals like every other text (ADR-201).

The marketing plan (ADR-191) in small tests, money only through Approvals. No budget is
assumed (ADR-210): it is $0 until Steady types one or sets a % of Jackson sourcing service fees.
- Ask to spend: a test name, an amount and what it buys. Refused when the test's verdict
  is "kill", when it is over the test's round-1 budget (or 25% of the reserve for a test
  that earned "scale"), or over what is left of the marketing line.
- Each ask waits in Approvals as a spend. Nothing is bought by Jackson: after the yes,
  Steady pays the ad platform or printer himself, then records what he paid, which can't
  be more than the approved amount still open for that test.
"""

import html
import json
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from . import flip, flip_funnel, re_hub, re_skip
from .models import ContentItem, MemoryRecord

SETTINGS_KEY = "re:funnel"
LEAD_KEY = "re:formlead:"
SPEND_KEY = "re:spendok:"
MAX_PER_DAY = 100
TAG = "ADR-203"
CONSENT_HOW = "ticked the text-consent box on our seller form"


def _now() -> datetime:
    return datetime.now(UTC)


def _records(db, tenant_id, prefix: str):
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{prefix}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()


def _put(db, tenant_id, user_id, key: str, body: dict, old=None) -> None:
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact", key=key,
                        impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(body), supersedes_id=old.id if old else None))


def _clean(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


# --- settings (owner) ---

def _settings_row(db, tenant_id):
    return next((r for r in reversed(_records(db, tenant_id, SETTINGS_KEY))
                 if r.key == SETTINGS_KEY), None)


def settings(db, tenant_id) -> dict:
    r = _settings_row(db, tenant_id)
    base = {"form_on": False, "key": None, "auto_text": False, "your_name": "",
            "company": "", "phone": ""}
    return {**base, **(json.loads(r.content) if r is not None else {})}


def set_settings(db, tenant_id, user_id, raw: dict) -> dict:
    st = settings(db, tenant_id)
    for k in ("form_on", "auto_text"):
        if k in raw:
            st[k] = bool(raw[k])
    for k, n in (("your_name", 100), ("company", 100), ("phone", 40)):
        if k in raw:
            st[k] = _clean(raw[k], n)
    if st["form_on"] and not (st["company"] and st["phone"]):
        raise flip.Refused("type the company name and a phone number before the form goes "
                           "live: the page shows them")
    st["owner_user"] = str(user_id) if user_id else st.get("owner_user")
    if st["form_on"] and not st["key"] or raw.get("new_key"):
        st["key"] = secrets.token_urlsafe(18)
    _put(db, tenant_id, user_id, SETTINGS_KEY, st, _settings_row(db, tenant_id))
    db.flush()
    return st


def page_path(tenant_id, st: dict) -> str | None:
    return f"/f/{tenant_id}/{st['key']}" if st.get("form_on") and st.get("key") else None


# --- the public page and the capture ---

def live_page(tenant_id, st: dict) -> str:
    """The ADR-191 page with the company filled in and the form posting here."""
    page = flip_funnel.landing_html()
    for k, v in (("[COMPANY NAME]", st["company"]), ("[PHONE]", st["phone"])):
        if v:
            page = page.replace(k, html.escape(v))
    action = page_path(tenant_id, st)
    page = page.replace(
        "<form onsubmit=\"alert('Draft form: it sends nothing yet.');return false\">",
        f"<form method=\"post\" action=\"{action}\">"
        "<input type=\"text\" name=\"website\" value=\"\" tabindex=\"-1\" autocomplete=\"off\" "
        "aria-hidden=\"true\" style=\"position:absolute;left:-9999px\">")
    return page


def leads_today(db, tenant_id) -> int:
    day = _now().date().isoformat()
    return sum(1 for r in _records(db, tenant_id, LEAD_KEY)
               if json.loads(r.content)["date"] == day)


def capture(db, tenant_id, form: dict, *, where: str = "Seller form on our site",
            consent_how: str = CONSENT_HOW) -> dict:
    """One form submission. Returns what happened; raises Refused for bad input. `where`
    and `consent_how` say truthfully which form it came from (ADR-239: n8n sends leads
    from Facebook lead forms through here)."""
    if _clean(form.get("website"), 200):
        return {"ok": True, "spam": True}  # the honeypot: look fine, keep nothing
    name, phone = _clean(form.get("name"), 120), _clean(form.get("phone"), 40)
    address = _clean(form.get("address"), 200)
    email = _clean(form.get("email"), 200)
    if not (name and phone and address):
        raise flip.Refused("name, phone and the property address are needed")
    if leads_today(db, tenant_id) >= MAX_PER_DAY:
        raise flip.Refused("we've had a lot of requests today; please call us instead")
    consent = str(form.get("sms_consent") or "").lower() in ("on", "true", "1", "yes")
    now = _now()
    re_hub.import_rows(db, tenant_id, None, address, "seller_form")
    key = re_hub.norm_key(address)
    lead = next((re_hub._lead(r) for r in re_hub._rows(db, tenant_id)
                 if re_hub._lead(r).get("key") == key), None)
    if lead is None:
        raise flip.Refused("that address couldn't be read; please call us instead")
    if not any(r.key == f"{re_skip.TRACE_KEY}{lead['id']}" for r in re_skip._rows(db,
                                                                                  tenant_id)):
        re_skip.queue(db, tenant_id, None, lead["id"])
    contact = {"name": name, "phone": phone, "email": email,
               "source": f"{where} {now.date().isoformat()} (they asked us to contact them)",
               "kind": "consumer",
               "notes": _clean(" · ".join(x for x in (
                   _clean(form.get("condition"), 60), _clean(form.get("timeline"), 60),
                   _clean(form.get("notes"), 500)) if x), 600)}
    if consent:
        contact.update({"consent": "written", "consent_how": consent_how,
                        "consent_at": now.date().isoformat()})
    t = re_skip.update(db, tenant_id, None, lead["id"], {"contact": contact})
    c = t["contacts"][-1]
    rec = {"id": uuid.uuid4().hex[:12], "lead_id": lead["id"], "contact_id": c["id"],
           "address": lead["address"], "name": name, "text_consent": consent,
           "date": now.date().isoformat(), "at": now.isoformat(timespec="seconds")}
    _put(db, tenant_id, None, f"{LEAD_KEY}{rec['id']}", rec)
    rec["drafts"] = _followups(db, tenant_id, rec, email, consent)
    db.flush()
    return {"ok": True, "lead": rec}


def _followups(db, tenant_id, rec: dict, email: str, consent: bool) -> int:
    st = settings(db, tenant_id)
    first = rec["name"].split()[0].title()
    n = 0
    for kind, num, when, body in flip_funnel.FOLLOWUPS:
        if num != "1" or (kind == "text" and not consent) or (kind == "email" and not email):
            continue
        text = (body.replace("{first_name}", first).replace("{address}", rec["address"])
                .replace("{your_name}", st["your_name"] or "[YOUR NAME]")
                .replace("[COMPANY NAME]", st["company"] or "[COMPANY NAME]")
                .replace("[PHONE]", st["phone"] or "[PHONE]"))
        db.add(ContentItem(
            tenant_id=tenant_id, business_id=None, channel="email", kind=f"seller_{kind}",
            title=(f"Seller form follow-up {kind}: {rec['name']}, {rec['address']} "
                   f"({TAG})")[:300],
            body=text + f"\n\nTo: {rec['name']} "
                        f"({'consented to texts' if kind == 'text' else email})",
            hashtags=[], assets=[], status="in_review",
            review={"passed": True, "template": True, "lead_id": rec["lead_id"],
                    "note": f"Instant follow-up ({when}). Send it after your yes."}))
        n += 1
    return n


def queue_text(db, tenant_id, rec: dict) -> dict | None:
    """If the owner allowed it, queue the first text through ADR-201 (gate + Approvals)."""
    from . import re_calls

    st = settings(db, tenant_id)
    if not (st["auto_text"] and rec.get("text_consent")):
        return None
    body = next(b for k, n, _, b in flip_funnel.FOLLOWUPS if k == "text" and n == "1")
    body = (body.replace("{first_name}", rec["name"].split()[0].title())
            .replace("{address}", rec["address"])
            .replace("{your_name}", st["your_name"] or "Steady")
            .replace("[COMPANY NAME]", st["company"]))
    body = body.replace("it's", "this is", 1)

    class _Owner:  # the owner who put the form live asks; the yes is still theirs to give
        user_id = uuid.UUID(st["owner_user"]) if st.get("owner_user") else None

    if _Owner.user_id is None:
        return None

    try:
        return re_calls.request(db, tenant_id, _Owner(), {
            "channel": "text", "lead_id": rec["lead_id"], "contact_id": rec["contact_id"],
            "body": body})
    except (flip.Refused, KeyError) as e:
        return {"waiting": str(e)}


def form_leads(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in reversed(_records(db, tenant_id, LEAD_KEY))][:30]


# --- spend only through Approvals ---

def approved_spend(db, tenant_id) -> list[dict]:
    return [json.loads(r.content) for r in _records(db, tenant_id, SPEND_KEY)]


def open_for(db, tenant_id, test: str) -> float:
    ok = sum(x["amount"] for x in approved_spend(db, tenant_id) if x["test"] == test)
    paid = sum(x["amount"] for x in flip.marketing(db, tenant_id)["spend"]
               if (x.get("test") or "") == test)
    return round(ok - paid, 2)


def _limits(db, tenant_id, test: str, amount: float) -> None:
    p = flip_funnel.get_plan(db, tenant_id)
    mk = flip.marketing(db, tenant_id)
    if not any(x["key"] == test for x in p["tests"]):
        raise flip.Refused("test: " + ", ".join(x["key"] for x in p["tests"]))
    if not mk["entered"] and not mk.get("from_fees"):
        raise flip.Refused("marketing is $0: enter a budget or a % of Jackson sourcing "
                           "service fees first (Flip Deal Desk, marketing line)")
    if not p["budget"] and mk.get("total"):  # ADR-210: sized to the money there is
        p = {**p, **flip_funnel.plan(mk["total"], p["profit_per_deal"])}
    t = next(x for x in p["tests"] if x["key"] == test)  # limits from the sized plan
    v = next(x for x in flip_funnel.verdicts(p, mk["spend"]) if x["key"] == test)
    if v["verdict"] == "kill":
        raise flip.Refused(f"the {test} test hit its kill rule: {v['why']}")
    asked = sum(x["amount"] for x in approved_spend(db, tenant_id) if x["test"] == test)
    cap = t["budget"] if v["verdict"] != "scale" else t["budget"] + 0.25 * p["reserve"]
    if asked + amount > cap:
        raise flip.Refused(f"over the {test} test's limit: ${cap:,.0f} in all, ${asked:,.0f} "
                           "already approved")
    pending = sum(x["amount"] for x in approved_spend(db, tenant_id)) - mk["spent"]
    if amount > mk["remaining"] - max(pending, 0):
        raise flip.Refused(f"over what's left of the marketing line (${mk['remaining']:,.0f})")


def request_spend(db, tenant_id, writer, raw: dict) -> dict:
    from .runs import CommandError, create_run

    test = _clean(raw.get("test"), 20)
    what = _clean(raw.get("what"), 200)
    try:
        amount = round(float(str(raw.get("amount") or "").replace("$", "").replace(",", "")),
                       2)
    except ValueError:
        raise flip.Refused("amount in dollars") from None
    if not (1 <= amount <= 50_000) or not what:
        raise flip.Refused("an amount ($1 to $50,000) and what it buys")
    _limits(db, tenant_id, test, amount)
    title = f"Marketing test '{test}': ${amount:,.2f} for {what}"
    try:
        run, _ = create_run(db, tenant_id, writer.user_id, {
            "type": "BUILD", "objective": title[:300],
            "idempotency_key": f"re-spend-{uuid.uuid4().hex}", "business_id": None},
            first_task={"kind": "re_spend", "title": title[:200], "tool_scope": [],
                        "input": {"test": test, "amount": amount, "what": what}})
    except CommandError as e:
        db.rollback()
        raise flip.Refused(e.message) from None
    return {"run_id": str(run.id), "how": "Waiting for your yes in Approvals. Nothing is "
            "bought by Jackson: after the yes you pay for it yourself and record it here."}


def spend_handler(ctx):
    """Worker: ask for the spend yes, then record the approval (insert-only)."""
    from .policy import Action, Category
    from .worker import TaskResult
    from .worker_errors import NonRetryableError

    inp = ctx.input or {}
    with ctx.db_session() as db:
        try:
            _limits(db, ctx.tenant_id, inp["test"], inp["amount"])
        except flip.Refused as e:
            raise NonRetryableError(str(e)) from None
        db.rollback()
    cents = round(inp["amount"] * 100)
    desc = (f"Marketing test '{inp['test']}': up to ${inp['amount']:,.2f} for {inp['what']}. "
            "You pay for it yourself after this yes; Jackson buys nothing.")
    ctx.authorize(Action(Category.SPEND, desc[:900], cents, channel="marketing",
                         always_ask=True))
    with ctx.db_session() as db:
        rec = {"id": uuid.uuid4().hex[:12], "test": inp["test"], "amount": inp["amount"],
               "what": inp["what"], "run_id": str(ctx.run_id),
               "approved_at": _now().isoformat(timespec="seconds")}
        _put(db, ctx.tenant_id, None, f"{SPEND_KEY}{ctx.run_id}", rec)
        db.commit()
    return TaskResult({"approved": True, "test": inp["test"], "amount": inp["amount"]})


def record_paid(db, tenant_id, user_id, raw: dict) -> dict:
    """What Steady really paid for an approved test. Never more than is approved and open."""
    test = _clean(raw.get("test"), 20)
    try:
        amount = round(float(str(raw.get("amount") or "").replace("$", "").replace(",", "")),
                       2)
    except ValueError:
        raise flip.Refused("amount in dollars") from None
    left = open_for(db, tenant_id, test)
    if amount <= 0 or amount > left:
        raise flip.Refused(f"${amount:,.2f} is more than the ${left:,.2f} approved and not yet "
                           f"recorded for the {test} test; ask for a yes first")
    flip.add_spend(db, tenant_id, user_id, {"amount": amount, "test": test,
                                            "what": _clean(raw.get("what"), 200) or test})
    db.flush()
    return {"recorded": amount, "open": open_for(db, tenant_id, test)}


def overview(db, tenant_id) -> dict:
    st = settings(db, tenant_id)
    p = flip_funnel.get_plan(db, tenant_id)
    mk = flip.marketing(db, tenant_id)
    verdicts = {v["key"]: v for v in flip_funnel.verdicts(p, mk["spend"])}
    tests = [{**t, "verdict": verdicts[t["key"]]["verdict"], "why": verdicts[t["key"]]["why"],
              "spent": verdicts[t["key"]]["spent"],
              "approved": round(sum(x["amount"] for x in approved_spend(db, tenant_id)
                                    if x["test"] == t["key"]), 2),
              "open": open_for(db, tenant_id, t["key"])} for t in p["tests"]]
    return {"settings": {k: v for k, v in st.items() if k not in ("key", "owner_user")},
            "page": page_path(tenant_id, st), "leads": form_leads(db, tenant_id),
            "leads_today": leads_today(db, tenant_id), "max_per_day": MAX_PER_DAY,
            "marketing": mk["line"], "budget_entered": mk["entered"], "tests": tests,
            "rules": p["rules"][:2] + [
                "Every dollar needs a yes in Approvals first; Jackson never buys anything. "
                "You record what you paid, up to the approved amount.",
                "A test that hits its kill rule can't get more money."]}

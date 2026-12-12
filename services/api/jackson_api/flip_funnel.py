"""ADR-191: the seller-lead funnel for the Flip Deal Desk, as drafts only.

What it holds:
- a "we buy houses" landing page draft, with Pennsylvania-careful wording and no false
  claims (noindex, with a DRAFT banner; the form posts nowhere);
- the lead form fields, with a separate, unchecked text-message consent box;
- follow-up texts and emails that wait in Preview;
- a marketing plan (budget you enter, $0 default: ADR-210) split into small tests
  with kill and scale rules.

Nothing is published, sent, spent or launched. Jackson refuses to send texts and emails
(`email_is_yours`); Steady sends them himself after his yes. The plan's thresholds come
from Steady's own deal numbers, not from invented industry benchmarks. Every bracketed
[PLACEHOLDER] is something only Steady, Akeem or their broker can fill in truthfully.
"""

import html
import json

from sqlalchemy import select

from .flip import Refused, _num, _r
from .models import ContentItem, MemoryRecord

TAG = "ADR-191"
DRAFT = "DRAFT: not published. Fill every [BRACKET], have Akeem's broker check it, then decide."
COMPANY = "[COMPANY NAME]"
PHONE = "[PHONE]"
EMAIL = "[EMAIL]"
AREA = "[CITY / COUNTY], Pennsylvania"
LICENSE = ("[LICENSE DISCLOSURE: if Akeem or anyone in the company holds a Pennsylvania "
           "real estate license, say so here in the words his broker approves]")

# what the page never says, because they are promises nobody can check or keep
NO_CLAIMS = ("highest price", "best price", "top dollar", "guaranteed offer",
             "guarantee", "close in 7 days", "no risk", "we pay more", "fair market value",
             "any condition, any price")

FORM = [
    {"name": "name", "label": "Your name", "type": "text", "required": True},
    {"name": "phone", "label": "Phone", "type": "tel", "required": True},
    {"name": "email", "label": "Email (optional)", "type": "email", "required": False},
    {"name": "address", "label": "Property address", "type": "text", "required": True},
    {"name": "condition", "label": "Condition", "type": "select", "required": False,
     "options": ["Move-in ready", "Needs some work", "Needs a lot of work", "Not sure"]},
    {"name": "timeline", "label": "When would you like to sell?", "type": "select",
     "required": False, "options": ["As soon as possible", "1 to 3 months", "3+ months",
                                    "Just exploring"]},
    {"name": "notes", "label": "Anything we should know? (optional)", "type": "textarea",
     "required": False},
    {"name": "sms_consent", "label": (
        f"Yes, {COMPANY} may text me about my property at the number above. Consent is "
        "not required to get an offer. Message and data rates may apply. Reply STOP to "
        "stop."), "type": "checkbox", "required": False, "checked": False},
]

SECTIONS = [
    ("Sell your {area} house as-is, on your timeline", [
        f"{COMPANY} buys houses in {AREA} for our own account. We pay cash or use our own "
        "private funding, so there's no buyer loan to fall through.",
        "Tell us about the house. We'll look at it, run the numbers, and give you a written "
        "offer. There's no obligation to accept it.",
    ]),
    ("How it works", [
        "1. Send the form or call us at " + PHONE + ".",
        "2. We visit the house at a time that suits you.",
        "3. You get a written cash offer, and we explain how we got to it.",
        "4. If you accept, you pick the closing date with a Pennsylvania title company.",
    ]),
    ("Is a cash offer right for you?", [
        "Straight answer: a cash offer for a house that needs work is usually below what the "
        "same house would sell for after it's fixed up and listed. If you have the time and "
        "money to repair and list it, listing may get you more, and we'll tell you so.",
        "A cash sale can make sense when you'd rather not repair, show the house or wait: an "
        "inherited house, a rental with problems, a move, or a house that needs more work "
        "than you want to take on.",
    ]),
    ("What we pay for, and what we don't", [
        "[CONFIRM BEFORE PUBLISHING: which closing costs you pay, for example \"We pay our "
        "own closing costs and the buyer's share of transfer tax.\" Pennsylvania realty "
        "transfer tax is normally split between buyer and seller; say exactly what you "
        "cover.]",
        "We don't charge you a commission, because we're the buyer, not your agent.",
    ]),
    ("Who we are", [
        f"{COMPANY} is a Pennsylvania company that buys, repairs and resells houses. "
        "We are the buyer, not your real estate agent, and we don't represent you. You're "
        "welcome to have your own agent or attorney review any offer.",
        LICENSE,
        "We sign a purchase agreement with the right to assign it: we either close "
        "ourselves or assign the agreement to another buyer, who may pay us a fee. We tell "
        "you this in writing before you sign. (Pennsylvania's Act 52 of 2024 sets license "
        "and disclosure rules for this; our licensee is named on every agreement.) "
        "[RIGHT-TO-ASSIGN DISCLOSURE: HAVE A LAWYER VERIFY]",
    ]),
]


def landing_html() -> str:
    """The page as one self-contained HTML file: noindex, DRAFT banner, form posts nowhere."""
    e = html.escape
    parts = ["<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
             "<meta name=\"robots\" content=\"noindex, nofollow\">",
             f"<title>{e(COMPANY)}: sell your house as-is (DRAFT)</title>",
             "<style>body{font:16px/1.55 system-ui,sans-serif;margin:0;color:#1d2433;"
             "background:#fff}main{max-width:720px;margin:0 auto;padding:16px}"
             ".draft{background:#fff3c4;border:2px dashed #b88600;padding:10px 16px;"
             "font-weight:700}h1{font-size:1.7rem;line-height:1.2}h2{font-size:1.2rem;"
             "margin-top:1.6rem}form{display:grid;gap:10px;margin:1rem 0;padding:16px;"
             "border:1px solid #d5dbe5;border-radius:12px}label{display:grid;gap:4px}"
             "input,select,textarea{font:inherit;padding:8px;border:1px solid #b7c0cf;"
             "border-radius:8px}.ck{display:flex;gap:8px;align-items:flex-start;"
             "font-size:.9rem}button{font:inherit;padding:10px;border:0;border-radius:8px;"
             "background:#1d4ed8;color:#fff}footer{font-size:.85rem;color:#4b5565;"
             "margin:2rem 0}</style></head><body>",
             f"<div class=\"draft\">{e(DRAFT)}</div><main>"]
    for i, (h, ps) in enumerate(SECTIONS):
        tag = "h1" if i == 0 else "h2"
        parts.append(f"<{tag}>{e(h.format(area=AREA))}</{tag}>")
        parts += [f"<p>{e(p)}</p>" for p in ps]
        if i == 0:
            parts.append(form_html())
    parts.append(f"<footer><p>{e(COMPANY)} · {e(PHONE)} · {e(EMAIL)}</p>"
                 "<p>Equal Housing Opportunity. We don't discriminate on any basis protected "
                 "by federal, Pennsylvania or local fair housing law.</p>"
                 "<p>[PRIVACY: say what you do with the details people send, for example "
                 "\"We use your details only to contact you about your property. We don't "
                 "sell them.\"]</p></footer></main></body></html>")
    return "".join(parts)


def form_html() -> str:
    """The lead form. It posts nowhere until Steady chooses where leads go."""
    e = html.escape
    out = ["<form onsubmit=\"alert('Draft form: it sends nothing yet.');return false\">"]
    for f in FORM:
        req = " required" if f["required"] else ""
        if f["type"] == "checkbox":
            out.append(f"<label class=\"ck\"><input type=\"checkbox\" name=\"{f['name']}\">"
                       f"<span>{e(f['label'])}</span></label>")
        elif f["type"] == "select":
            opts = "".join(f"<option>{e(o)}</option>" for o in f["options"])
            out.append(f"<label>{e(f['label'])}<select name=\"{f['name']}\"><option value=\"\">"
                       f"Choose…</option>{opts}</select></label>")
        elif f["type"] == "textarea":
            out.append(f"<label>{e(f['label'])}<textarea name=\"{f['name']}\" rows=\"3\">"
                       "</textarea></label>")
        else:
            out.append(f"<label>{e(f['label'])}<input type=\"{f['type']}\" name=\"{f['name']}\""
                       f"{req}></label>")
    out.append("<button type=\"submit\">Get my no-obligation offer</button></form>")
    return "".join(out)


def page_text() -> str:
    return " ".join([h for h, _ in SECTIONS] + [p for _, ps in SECTIONS for p in ps]
                    + [f["label"] for f in FORM])


# --- follow-ups: drafts in Preview, never sent by Jackson ---

FOLLOWUPS = [
    ("text", "1", "within 5 minutes of the form",
     f"Hi {{first_name}}, it's {{your_name}} with {COMPANY}. Thanks for sending the details "
     "on {address}. When's a good time this week to see the house? Reply STOP to stop."),
    ("text", "2", "next day, if no reply",
     f"Hi {{first_name}}, {{your_name}} from {COMPANY} again about {{address}}. Happy to "
     "answer questions first, no pressure. Reply STOP to stop."),
    ("text", "3", "day 7, if no reply",
     f"Hi {{first_name}}, last check-in from {COMPANY} about {{address}}. If now isn't the "
     "time, no problem. Reply STOP to stop."),
    ("email", "1", "same day as the form",
     "Subject: Your house at {address}\n\nHi {first_name},\n\nThanks for reaching out about "
     "{address}. I'm {your_name} with " + COMPANY + ". We buy houses in " + AREA + " as-is, "
     "under a purchase agreement with the right to assign it.\n\nThe next step is a "
     "short visit so we can see the house and give "
     "you a written offer. There's no obligation to accept it. What day works for you?\n\n"
     "{your_name}\n" + COMPANY + " · " + PHONE + "\n\n[Unsubscribe line and your mailing "
     "address go here]"),
    ("email", "2", "day 3, if no reply",
     "Subject: Questions about selling {address}?\n\nHi {first_name},\n\nPeople usually ask "
     "us three things: how we work out an offer (the after-repair value, minus the repairs "
     "and our costs), who pays closing costs, and how fast it can close. I'm happy to walk "
     "you through any of it before a visit.\n\nIf listing the house with an agent would "
     "work better for you, I'll tell you that too.\n\n{your_name}\n" + COMPANY + " · "
     + PHONE + "\n\n[Unsubscribe line and your mailing address go here]"),
    ("email", "3", "day 14, if no reply",
     "Subject: Should I close your file?\n\nHi {first_name},\n\nI haven't heard back about "
     "{address}, so I'll stop following up after this. If your plans change, just reply "
     "and we'll pick it up.\n\n{your_name}\n" + COMPANY + " · " + PHONE + "\n\n[Unsubscribe "
     "line and your mailing address go here]"),
]
RULES_NOTE = ("Text only people who ticked the consent box. Honor STOP right away. Scrub "
              "phone numbers against the Do Not Call registry before any cold outreach. "
              "Jackson never sends these: you send them yourself.")


def prepare_followups(db, tenant_id) -> dict:
    """Put the six follow-ups in Preview once (email channel: Jackson refuses to send)."""
    added = 0
    for kind, n, when, body in FOLLOWUPS:
        title = f"Seller follow-up {kind} {n}: {when} ({TAG})"
        have = db.scalar(select(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.title == title,
            ContentItem.status.in_(("draft", "in_review", "approved"))))
        if have is not None:
            continue
        db.add(ContentItem(
            tenant_id=tenant_id, business_id=None, channel="email",
            kind=f"seller_{kind}", title=title, body=body, hashtags=[], assets=[],
            status="in_review",
            review={"passed": True, "template": True,
                    "note": f"A {kind} draft for you to send yourself after your yes. "
                            + RULES_NOTE}))
        added += 1
    db.flush()
    return {"added": added, "total": len(FOLLOWUPS), "note": RULES_NOTE}


# --- the marketing plan: small tests first, kill and scale rules from his own numbers ---

PLAN_KEY = "flip:marketing_plan"
TESTS = [  # share of the first-round budget; channels with no paid key or contract needed
    ("mail", "Direct mail: postcards or letters to one public list (tax-delinquent, "
             "probate or code-violation owners from the lead sources)", 0.30),
    ("ppc", "Google search ads on seller searches in one county (\"sell my house\" "
            "phrases), sent to the landing page", 0.25),
    ("social", "Facebook / Instagram ads to homeowners in one or two ZIP codes, sent to "
               "the landing page", 0.20),
    ("d4d", "Driving for dollars, then mail to the owners of the houses Akeem logs", 0.15),
    ("calls", "Calling or texting only people who opted in or replied (no cold texting; "
              "DNC-scrub any cold calling list first)", 0.10),
]
ROUND1_SHARE = 0.20  # 20% of the budget tests; the rest waits for a winner
CPC_SHARE = 0.10     # most you'll pay to get one deal under contract: 10% of its profit


def plan(budget: float, profit_per_deal: float) -> dict:
    round1 = budget * ROUND1_SHARE
    max_cpc = profit_per_deal * CPC_SHARE
    tests = [{"key": k, "what": w, "budget": _r(round1 * s),
              "kill": f"Stop when ${_r(round1 * s):,} is spent with no contract and fewer "
                      "than 2 appointments.",
              "scale": f"When it gets a deal under contract for ${_r(max_cpc):,} or less "
                       "(spend ÷ contracts), double its budget next month, up to 25% of "
                       "what's left in the reserve."} for k, w, s in TESTS]
    free = ([] if budget else [
        "No marketing money is assumed. Start with the free sources: the Lead Hub lists "
        "(sheriff, tax, probate, code), driving for dollars and the funnel page. Size a "
        "small mail test to whatever budget you enter."])
    return {"budget": _r(budget), "profit_per_deal": _r(profit_per_deal),
            "round1": _r(round1), "reserve": _r(budget - round1),
            "max_cost_per_contract": _r(max_cpc), "tests": tests,
            "rules": free + [
                f"Round 1 tests five channels with ${_r(round1):,} ({ROUND1_SHARE:.0%} of the "
                f"budget). The other ${_r(budget - round1):,} stays in reserve until a test "
                "wins.",
                f"Most you'll pay for one deal under contract: ${_r(max_cpc):,}, which is "
                f"{CPC_SHARE:.0%} of your ${_r(profit_per_deal):,} profit per deal. Change it "
                "if you want.",
                "Record each spend after you pay it, with the test name, on the marketing "
                "budget line. Jackson works out each test's verdict from those numbers.",
                "Nothing is bought, launched or sent by Jackson. Every test starts only "
                "when you start it yourself.",
            ],
            "profit_is": "your estimate"}


def get_plan(db, tenant_id) -> dict:
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == PLAN_KEY,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))
    v = json.loads(r.content) if r is not None else {}
    out = plan(v.get("budget", 0), v.get("profit_per_deal", 30_000))  # ADR-210: $0 default
    out["saved"] = r is not None
    out["results"] = v.get("results") or {}
    return out


def set_plan(db, tenant_id, user_id, raw: dict) -> dict:
    cur = get_plan(db, tenant_id)
    budget = _num(raw.get("budget"), "budget", 0, 10_000_000)
    profit = _num(raw.get("profit_per_deal"), "profit_per_deal", 1_000, 10_000_000)
    results = dict(cur["results"])
    for k, v in (raw.get("results") or {}).items():
        if k not in {t[0] for t in TESTS}:
            raise Refused(f"results: unknown test {k}")
        results[k] = {f: int(_num(v.get(f), f, 0, 100_000) or 0)
                      for f in ("leads", "appointments", "contracts")}
    value = {"budget": budget if budget is not None else cur["budget"],
             "profit_per_deal": profit if profit is not None else cur["profit_per_deal"],
             "results": results}
    for r in db.scalars(select(MemoryRecord).where(
            MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == PLAN_KEY,
            MemoryRecord.status == "active")).all():
        r.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, business_id=None, kind="project_state",
                        epistemic="hypothesis", key=PLAN_KEY, content=json.dumps(value),
                        impact="low", source_type="owner", created_by_user=user_id))
    db.flush()
    return get_plan(db, tenant_id)


def verdicts(p: dict, spend: list[dict]) -> list[dict]:
    """Each test's verdict from what Steady recorded: spend (by test name) and results."""
    out = []
    for t in p["tests"]:
        spent = sum(x["amount"] for x in spend if (x.get("test") or "").lower() == t["key"])
        res = p["results"].get(t["key"]) or {}
        c, a = res.get("contracts", 0), res.get("appointments", 0)
        cpc = spent / c if c else None
        if not spent:
            v, why = "not started", "No spend recorded for this test yet."
        elif c and cpc <= p["max_cost_per_contract"]:
            v, why = "scale", (f"${_r(cpc):,} per contract, within your "
                               f"${p['max_cost_per_contract']:,} limit.")
        elif spent >= t["budget"] and not c and a < 2:
            v, why = "kill", f"${_r(spent):,} spent, no contract, {a} appointment(s)."
        elif c:
            v, why = "watch", (f"${_r(cpc):,} per contract, above your "
                               f"${p['max_cost_per_contract']:,} limit.")
        else:
            v, why = "keep testing", f"${_r(spent):,} of ${t['budget']:,} spent so far."
        out.append({"key": t["key"], "spent": _r(spent), "leads": res.get("leads", 0),
                    "appointments": a, "contracts": c,
                    "cost_per_contract": _r(cpc) if cpc is not None else None,
                    "verdict": v, "why": why})
    return out

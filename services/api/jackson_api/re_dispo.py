"""ADR-235: the wholesaling machine. Two loops that run every day, drafts only.

Seller follow-up. Most deals come on the fifth to twelfth touch, so every lead with a first
"sent" outcome gets a cadence: letter day 0, call day 3, text day 7, letter day 14, call
day 30, letter day 60, letter day 90. Each due touch is drafted into Preview on the channel
the trace record allows (a text needs written consent and a fresh Do-Not-Call check, a call
needs the DNC check; otherwise it falls back to a letter). The cadence stops at a reply,
appointment, offer, contract or dead outcome. Warm leads (replied, appointment, offer)
get a reminder every 7 days since their last logged step: a person calls those.

Buyer blasts. For a BUY, the wholesale price is the most to pay for a wholesale exit
(ADR-234: 70% of ARV less rehab less the fee); the end buyer's price is that plus the fee.
Every buyer on the list who agreed to get deals, fits the buy box and has an email gets
one email draft in Preview. The daily run drafts blasts for new BUYs (ADR-234 alerts).
Without a recorded licensee the drafts say INTERNAL ONLY (Act 52).

Nothing is sent, called, texted or mailed. Every draft waits in Preview for Steady's yes,
and each send still passes the compliance gate (ADR-199). ARV and rehab are estimates.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from . import flip, re_deal, re_hub, re_outreach, re_pipeline, re_skip, re_verdict, re_wholesale
from .models import ContentItem

TAG = "ADR-235"
CADENCE = [(0, "letter"), (3, "call"), (7, "text"), (14, "letter"), (30, "call"),
           (60, "letter"), (90, "letter")]
STOP = ("replied", "appointment", "offer", "contract", "assigned", "dead")
WARM = ("replied", "appointment", "offer")
WARM_DAYS = 7
FOLLOWUPS_PER_DAY = 15
BLASTS_PER_DAY = 25
CADENCE_RULE = ("Touches after the first send: " + ", ".join(
    f"day {d} {c}" for d, c in CADENCE) + ". Stops at a reply, appointment, offer, contract "
    "or dead. A text needs written consent and a DNC check in 31 days; a call needs the DNC "
    "check; otherwise a letter.")


def _today(today: date | None) -> date:
    return today or datetime.now(UTC).date()


def _usd(x) -> str:
    return f"${x:,.0f}"


# --- seller follow-up ---

def _by_lead(events: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for e in sorted(events, key=lambda e: (e["date"], e.get("logged") or "")):
        out.setdefault(e["lead_id"], []).append(e)
    return out


def _contacts(db, tenant_id) -> dict[str, list[dict]]:
    out = {}
    for r in re_skip._rows(db, tenant_id):
        t = json.loads(r.content)
        out[t["lead_id"]] = t.get("contacts") or []
    return out


def channel_for(want: str, contacts: list[dict], today: date) -> tuple[str | None, dict | None,
                                                                       str]:
    """The channel the record allows for this touch, the contact, and why if it changed."""
    ok = [(c, re_skip.contactable(c, today)) for c in contacts]
    pick = next((c for c, a in ok if a[{"letter": "mail"}.get(want, want)]), None)
    if pick is not None:
        return want, pick, ""
    mail = next((c for c, a in ok if a["mail"]), None)
    if mail is not None:
        why = {"text": "no written consent or no fresh DNC check, so a letter",
               "call": "no fresh DNC check, so a letter"}.get(want, "")
        return "letter", mail, why
    return None, None, "no traced contact with a mailing address yet"


def plan(events: list[dict], today: date) -> dict | None:
    """Where one lead stands in the cadence, from its logged outcomes only."""
    sent = [e for e in events if e["kind"] == "sent"]
    last_stop = next((e for e in reversed(events) if e["kind"] in STOP), None)
    if last_stop is not None:
        if last_stop["kind"] not in WARM:
            return None
        due = date.fromisoformat(last_stop["date"]) + timedelta(days=WARM_DAYS)
        later = [e for e in events if e["date"] > last_stop["date"]]
        if later:
            due = date.fromisoformat(later[-1]["date"]) + timedelta(days=WARM_DAYS)
        return {"stage": "warm", "after": last_stop["kind"], "due": due.isoformat(),
                "overdue": (today - due).days, "channel": "call", "touch": None}
    if not sent:
        return None
    first = date.fromisoformat(sent[0]["date"])
    n = len(sent)
    if n >= len(CADENCE):
        return {"stage": "done", "touches": n}
    days, want = CADENCE[n]
    due = first + timedelta(days=days)
    return {"stage": "cold", "touch": n + 1, "touches": n, "due": due.isoformat(),
            "overdue": (today - due).days, "channel": want}


def followups(db, tenant_id, today: date | None = None) -> dict:
    today = _today(today)
    leads = {ld["id"]: ld for ld in re_hub.hub(db, tenant_id, today)["leads"]}
    contacts = _contacts(db, tenant_id)
    due, warm, upcoming, finished = [], [], 0, 0
    for lead_id, evs in _by_lead(re_pipeline.outcomes(db, tenant_id)).items():
        p = plan(evs, today)
        if p is None:
            continue
        if p["stage"] == "done":
            finished += 1
            continue
        ld = leads.get(lead_id) or {"address": evs[-1].get("address")}
        row = {"lead_id": lead_id, "address": ld.get("address"), **p}
        if p["stage"] == "warm":
            if p["overdue"] >= 0:
                warm.append(row | {"line": f"Call back: {row['address']} ({p['after']} on "
                                   f"{evs[-1]['date']})"})
            continue
        if p["overdue"] < 0:
            upcoming += 1
            continue
        ch, c, why = channel_for(p["channel"], contacts.get(lead_id, []), today)
        row |= {"use": ch, "contact_id": c["id"] if c else None, "why": why,
                "line": f"Touch {p['touch']} ({ch or 'needs a contact'}): {row['address']}"}
        due.append(row)
    due.sort(key=lambda r: (-r["overdue"], r["address"] or ""))
    warm.sort(key=lambda r: -r["overdue"])
    return {"due": due, "warm": warm, "upcoming": upcoming, "finished": finished,
            "rule": CADENCE_RULE}


def draft_due(db, tenant_id, today: date | None = None, limit: int = FOLLOWUPS_PER_DAY) -> dict:
    """Each due cold touch into Preview, up to `limit`. Drafts only."""
    f = followups(db, tenant_id, today)
    added, skipped = [], []
    for r in f["due"]:
        if len(added) >= limit:
            break
        if not r.get("use"):
            skipped.append({"address": r["address"], "why": r["why"]})
            continue
        try:
            out = re_outreach.draft(db, tenant_id, r["lead_id"], r["use"], r["contact_id"],
                                    touch=r["touch"])
        except (KeyError, flip.Refused) as e:
            skipped.append({"address": r["address"], "why": str(e)})
            continue
        if out["added"]:
            added.append({"address": r["address"], "touch": r["touch"], "channel": r["use"],
                          "title": out["title"]})
    return {"drafted": added, "skipped": skipped, "due": len(f["due"]),
            "warm": len(f["warm"]), "rule": f["rule"]}


# --- buyer blasts ---

def wholesale_terms(v: dict, lead: dict, fee: float | None = None) -> dict | None:
    """Our contract price and the buyer's price for a verdict, or None if it doesn't work."""
    fee = re_deal.WHOLESALE_FEE if fee is None else fee
    arv, rehab = (v.get("numbers") or {}).get("arv", {}).get("value"), lead.get("rehab")
    if not arv or rehab is None:
        return None
    mao70 = 0.7 * arv - rehab
    most = mao70 - fee
    if most < re_deal.MIN_PROFIT / 4:  # under $5,000: nothing to contract
        return None
    price = lead.get("price")
    contract = min(price, most) if price else most
    return {"contract": round(contract, -2), "fee": round(fee),
            "buyer_price": round(contract + fee, -2), "buyer_mao_70": round(mao70),
            "arv": round(arv), "rehab": round(rehab)}


def blast_body(lead: dict, v: dict, t: dict, buyer: dict, licensed: bool) -> str:
    first = (buyer.get("name") or "").split()[0] if buyer.get("name") else "there"
    sale = (f"Sheriff sale {lead['sale_date']}; we need to know before then.\n"
            if lead.get("sale_date") else "")
    lines = [
        f"To: {buyer['email']}",
        f"Subject: Off-market: {lead['address']} at {_usd(t['buyer_price'])}",
        "",
        f"Hi {first},",
        "",
        f"New deal that fits your buy box: {lead['address']}.",
        f"- Your price: {_usd(t['buyer_price'])}",
        f"- ARV: {_usd(t['arv'])} (ESTIMATE from public sold comps; check them yourself)",
        f"- Rehab: {_usd(t['rehab'])} (ESTIMATE; walk it with your contractor)",
        f"- 70% rule max for a flipper: {_usd(t['buyer_mao_70'])}",
        f"{sale}",
        "Reply if you want it, with your proof of funds. First signed contract gets it.",
        "",
        re_wholesale.BUYER_DISCLOSURE,
        "[YOUR NAME, COMPANY AND PHONE]",
    ]
    if not licensed:
        lines.insert(0, "INTERNAL ONLY: no PA licensee recorded yet (Act 52). Don't send.")
    return "\n".join(x for x in lines if x is not None)


def blast(db, tenant_id, lead_id: str, raw: dict | None = None,
          today: date | None = None) -> dict:
    """One email draft in Preview per fitting, opted-in buyer with an email."""
    raw = raw or {}
    lead = re_wholesale.lead_for(db, tenant_id, lead_id)
    v = re_verdict.for_lead(lead, _today(today))
    t = wholesale_terms(v, lead, flip._num(raw.get("fee"), "fee", 0, 500_000))
    if t is None:
        raise flip.Refused("no wholesale price works: it needs an ARV and a rehab, and room "
                           "under the 70% rule after the fee")
    lic = re_wholesale.license_info(db, tenant_id)
    licensed = bool(lic.get("licensed"))
    bs = {b["id"]: b for b in re_wholesale.buyers(db, tenant_id)}
    deal = {"address": lead["address"], "county": lead.get("county"),
            "buyer_price": t["buyer_price"], "rehab": t["rehab"], "beds": lead.get("beds")}
    drafted, skipped = [], []
    for m in re_wholesale.match(deal, list(bs.values())):
        b = bs[m["buyer_id"]]
        if not m["fits"]:
            skipped.append({"buyer": b["name"], "why": "; ".join(m["miss"])})
            continue
        if not b.get("email"):
            skipped.append({"buyer": b["name"], "why": "no email on file"})
            continue
        title = (f"Deal blast: {lead['address']} to {b['name']} at "
                 f"{_usd(t['buyer_price'])} ({TAG})")[:300]
        have = db.scalar(select(ContentItem).where(
            ContentItem.tenant_id == tenant_id, ContentItem.title == title,
            ContentItem.status.in_(("draft", "in_review", "approved"))))
        if have is None:
            db.add(ContentItem(
                tenant_id=tenant_id, business_id=None, channel="email", kind="deal_blast",
                title=title, body=blast_body(lead, v, t, b, licensed), hashtags=[],
                assets=[], status="in_review",
                review={"passed": True, "template": True,
                        "note": "A buyer email draft. Fill the [BRACKETS]; the disclosure is "
                                f"{re_wholesale.LAWYER}. Jackson never sends it."
                                + ("" if licensed else " INTERNAL ONLY until a licensee is "
                                   "recorded (Act 52).")}))
            db.flush()
        drafted.append({"buyer": b["name"], "title": title, "new": have is None})
    return {"address": lead["address"], "terms": t, "drafted": drafted, "skipped": skipped,
            "internal_only": not licensed,
            "line": (f"{sum(1 for d in drafted if d['new'])} buyer email draft(s) for "
                     f"{lead['address']} at {_usd(t['buyer_price'])} (your contract "
                     f"{_usd(t['contract'])}, fee {_usd(t['fee'])})")}


def blast_new(db, tenant_id, alerts: dict | None, today: date | None = None,
              limit: int = BLASTS_PER_DAY) -> dict:
    """The daily run: blast drafts for the BUYs that are new today."""
    made, lines = 0, []
    for n in (alerts or {}).get("new") or []:
        if made >= limit:
            break
        try:
            out = blast(db, tenant_id, n["lead_id"], today=today)
        except (KeyError, flip.Refused):
            continue
        k = sum(1 for d in out["drafted"] if d["new"])
        made += k
        if k:
            lines.append(out["line"])
    return {"drafted": made, "lines": lines}


def board(db, tenant_id, today: date | None = None) -> dict:
    """Every BUY with its wholesale terms and how many buyers fit, best first."""
    today = _today(today)
    bs = re_wholesale.buyers(db, tenant_id)
    rows = []
    for ld in re_hub.hub(db, tenant_id, today)["leads"]:
        if ld.get("status") == "dismissed":
            continue
        v = re_verdict.for_lead(ld, today)
        if v["call"] != "BUY":
            continue
        t = wholesale_terms(v, ld)
        fit = mail = 0
        if t:
            deal = {"address": ld["address"], "county": ld.get("county"),
                    "buyer_price": t["buyer_price"], "rehab": t["rehab"],
                    "beds": ld.get("beds")}
            fits = [m for m in re_wholesale.match(deal, bs) if m["fits"]]
            fit = len(fits)  # every buyer whose box the deal fits
            emails = {b["id"]: b.get("email") for b in bs}
            mail = sum(1 for m in fits if emails.get(m["buyer_id"]))  # can be emailed
        rows.append({"lead_id": ld["id"], "address": ld["address"],
                     "score": v.get("deal_score"), "grade": v.get("grade"),
                     "outbid": bool(v.get("outbid")), "terms": t, "buyers_fit": fit,
                     "buyers_email": mail})
    rows.sort(key=lambda r: (r["outbid"], -(r["score"] or 0)))
    return {"deals": rows, "buyers": len(bs),
            "licensed": bool(re_wholesale.license_info(db, tenant_id).get("licensed")),
            "followups": followups(db, tenant_id, today)}


# --- buyer list import ---

YES = ("yes", "y", "true", "1", "x", "agreed", "opted in")
COLS = {"name": ("name", "buyer", "full name", "contact"), "company": ("company", "llc"),
        "email": ("email", "e-mail", "email address"), "phone": ("phone", "cell", "mobile"),
        "counties": ("counties", "county", "areas"), "zips": ("zips", "zip", "zip codes"),
        "max_price": ("max_price", "max price", "max purchase", "budget"),
        "max_rehab": ("max_rehab", "max rehab"), "min_beds": ("min_beds", "min beds", "beds"),
        "strategy": ("strategy", "exit"),
        "opted_in": ("opted_in", "opted in", "agreed", "ok to send", "consent")}


def import_buyers(db, tenant_id, user_id, text: str) -> dict:
    """Buyers from a spreadsheet (CSV). Only rows marked as agreeing to get deals are added;
    a row with an email already on the list updates that buyer."""
    rows = list(csv.DictReader(io.StringIO((text or "").strip())))
    if not rows:
        raise flip.Refused("paste a CSV with a header row: name, email, counties, max price, "
                           "agreed")
    if len(rows) > 500:
        raise flip.Refused("500 buyers at a time")
    have = {(b.get("email") or "").lower(): b["id"]
            for b in re_wholesale.buyers(db, tenant_id) if b.get("email")}
    added, updated, skipped = 0, 0, []
    for n, r in enumerate(rows, start=2):
        low = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        raw = {k: next((low[a] for a in names if low.get(a)), "") for k, names in COLS.items()}
        raw["opted_in"] = raw["opted_in"].lower() in YES
        raw["strategy"] = raw["strategy"].lower() or "any"
        bid = have.get(raw["email"].lower()) if raw["email"] else None
        if bid:
            raw["id"] = bid
        try:
            b = re_wholesale.save_buyer(db, tenant_id, user_id, raw)
        except flip.Refused as e:
            skipped.append({"row": n, "name": raw["name"] or "?", "why": str(e)})
            continue
        if bid:
            updated += 1
        else:
            added += 1
            if b.get("email"):
                have[b["email"].lower()] = b["id"]
    return {"added": added, "updated": updated, "skipped": skipped,
            "line": f"{added} buyer(s) added, {updated} updated, {len(skipped)} skipped"}

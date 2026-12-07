"""ADR-195: the wholesale side: buyers list, matching, assignment fee calculator, deal packet.

Act 52 of 2024 (effective January 4, 2025): marketing or assigning an equitable interest in
a Pennsylvania property for a fee needs a PA real estate license, with written disclosures
to the seller and the buyer. So:
- the licensee is recorded (Akeem, or whoever holds the license) before a packet is marked
  for buyers; without one, the packet is INTERNAL ONLY and points to a double close or a
  licensee;
- the disclosures are bracketed placeholders marked [HAVE A LAWYER VERIFY].

Buyers are added by Steady or Akeem, people they know, with the buyer's own criteria and
their OK to receive deals. There is no public sign-up page here: that would be publishing.

Rule Zero: every number is the lead's (the list, Steady's estimate, or public comps with
links). Nothing is sent: the packet is a download and a Preview draft.
"""

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from . import flip, re_hub
from . import flip_research as fr
from .models import ContentItem, MemoryRecord

BUYER_KEY = "re:buyer:"
LICENSE_KEY = "re:license"
TAG = "ADR-195"
LAWYER = "[HAVE A LAWYER VERIFY]"
ACT52 = ("Act 52 of 2024 (effective January 4, 2025): marketing or assigning a contract "
         "for a fee needs a PA real estate license and written disclosures to the seller "
         "and the buyer.")
SELLER_DISCLOSURE = (f"[ACT 52 SELLER DISCLOSURE: that we may market our interest in the "
                     f"agreement rather than the property, and that the seller may not get "
                     f"market value; signed before the agreement {LAWYER}]")
BUYER_DISCLOSURE = (f"[ACT 52 BUYER DISCLOSURE: that we hold an equitable interest under an "
                    f"agreement of sale, not title {LAWYER}]")
STRATEGIES = ("flip", "rental", "brrrr", "any")
TYPES = ("sfh", "multi", "condo", "land", "any")
DEFAULT_MONTHS = 6


def _txt(raw, k, n=200):
    return " ".join(str(raw.get(k) or "").split())[:n]


def _list(raw, k):
    v = raw.get(k) or []
    if isinstance(v, str):
        v = v.replace(";", ",").split(",")
    return [" ".join(str(x).split())[:40] for x in v if str(x).strip()][:30]


# --- license gate ---

def license_info(db, tenant_id) -> dict:
    r = _one(db, tenant_id, LICENSE_KEY)
    d = json.loads(r.content) if r else {}
    return {"licensed": bool(d.get("licensed")), "name": d.get("name") or "",
            "license_no": d.get("license_no") or "", "broker": d.get("broker") or "",
            "rule": ACT52}


def set_license(db, tenant_id, user_id, raw: dict) -> dict:
    d = {"licensed": bool(raw.get("licensed")), "name": _txt(raw, "name", 120),
         "license_no": _txt(raw, "license_no", 40), "broker": _txt(raw, "broker", 120)}
    if d["licensed"] and not (d["name"] and d["license_no"]):
        raise flip.Refused("licensed: type the licensee's name and PA license number")
    _put(db, tenant_id, user_id, LICENSE_KEY, d)
    return license_info(db, tenant_id)


# --- storage helpers ---

def _one(db, tenant_id, key):
    return db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))


def _put(db, tenant_id, user_id, key, value, old="find"):
    if old == "find":
        old = _one(db, tenant_id, key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=key, impact="low", source_type="owner", created_by_user=user_id,
                        content=json.dumps(value),
                        supersedes_id=old.id if old is not None else None))
    db.flush()


# --- buyers ---

def buyers(db, tenant_id) -> list[dict]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{BUYER_KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at)).all()
    return [{"id": r.key.removeprefix(BUYER_KEY), **json.loads(r.content)} for r in rows]


def save_buyer(db, tenant_id, user_id, raw: dict) -> dict:
    b = {"name": _txt(raw, "name", 120), "company": _txt(raw, "company", 120),
         "email": _txt(raw, "email", 120), "phone": _txt(raw, "phone", 30),
         "counties": [c.title().removesuffix(" County") for c in _list(raw, "counties")],
         "zips": [z for z in _list(raw, "zips") if z.isdigit() and len(z) == 5],
         "strategy": raw.get("strategy") if raw.get("strategy") in STRATEGIES else "any",
         "type": raw.get("type") if raw.get("type") in TYPES else "any",
         "max_price": flip._num(raw.get("max_price"), "max_price", 0, 50_000_000),
         "max_rehab": flip._num(raw.get("max_rehab"), "max_rehab", 0, 10_000_000),
         "min_beds": flip._num(raw.get("min_beds"), "min_beds", 0, 20),
         "proof_of_funds": _txt(raw, "proof_of_funds", 120),
         "opted_in": bool(raw.get("opted_in")), "notes": _txt(raw, "notes", 300)}
    if not b["name"]:
        raise flip.Refused("a buyer needs a name")
    if not b["opted_in"]:
        raise flip.Refused("only add buyers who said yes to getting deals from you "
                           "(tick 'agreed to get deals')")
    bid = str(raw.get("id") or uuid.uuid4().hex[:10])[:20]
    _put(db, tenant_id, user_id, f"{BUYER_KEY}{bid}", b)
    return {"id": bid, **b}


def drop_buyer(db, tenant_id, buyer_id: str) -> None:
    r = _one(db, tenant_id, f"{BUYER_KEY}{buyer_id}")
    if r is None:
        raise KeyError(buyer_id)
    r.status = "superseded"
    db.flush()


def _zip(address: str) -> str | None:
    k = re_hub.norm_key(address)
    return k.partition("|")[2] or None


def match(deal: dict, bs: list[dict]) -> list[dict]:
    """Each buyer against the deal: what fits, what doesn't, and unknowns. The buyer's
    price is the contract price plus the fee."""
    out = []
    price = deal.get("buyer_price")
    county = _county(deal["address"], deal.get("county"))
    z = _zip(deal["address"])
    for b in bs:
        fit, miss, unknown = [], [], []
        if b["counties"]:
            (fit if county in b["counties"] else miss).append(
                f"county {county or '?'} {'in' if county in b['counties'] else 'not in'} "
                f"{', '.join(b['counties'])}")
        if b["zips"]:
            if not z:
                unknown.append("no ZIP on the lead")
            else:
                (fit if z in b["zips"] else miss).append(f"ZIP {z}")
        for k, v, lab in (("max_price", price, "price"), ("max_rehab", deal.get("rehab"),
                                                          "rehab")):
            if b[k] is None:
                continue
            if v is None:
                unknown.append(f"{lab} not known")
            elif v <= b[k]:
                fit.append(f"{lab} ${v:,.0f} within ${b[k]:,.0f}")
            else:
                miss.append(f"{lab} ${v:,.0f} over ${b[k]:,.0f}")
        if b["min_beds"] is not None:
            if deal.get("beds") is None:
                unknown.append("beds not known")
            elif deal["beds"] >= b["min_beds"]:
                fit.append(f"{deal['beds']:g} beds")
            else:
                miss.append(f"{deal['beds']:g} beds under {b['min_beds']:g}")
        out.append({"buyer_id": b["id"], "name": b["name"], "company": b["company"],
                    "strategy": b["strategy"], "fits": not miss, "fit": fit, "miss": miss,
                    "unknown": unknown, "score": len(fit) - 2 * len(miss)})
    out.sort(key=lambda m: (not m["fits"], -m["score"], m["name"]))
    return out


# --- the fee calculator ---

def _county(address: str, picked) -> str | None:
    try:
        return fr.county_for(address, (str(picked).strip().removesuffix(" County").title()
                                       if picked else None))
    except ValueError:
        return fr.county_for(address, None)


def calc(raw: dict) -> dict:
    """Contract price (what the seller signs for), the fee, and the end buyer's numbers by
    the 70% rule and the analyzer with PA defaults."""
    address = _txt(raw, "address", 200) or "the property"
    arv = flip._num(raw.get("arv"), "arv", 1000, 50_000_000)
    rehab = flip._num(raw.get("rehab"), "rehab", 0, 10_000_000)
    contract = flip._num(raw.get("contract"), "contract", 1000, 50_000_000)
    fee = flip._num(raw.get("fee"), "fee", 0, 5_000_000)
    if arv is None or rehab is None or contract is None:
        raise flip.Refused("type the ARV, the rehab and your contract price")
    county = _county(address, raw.get("county"))
    mao70 = arv * 0.7 - rehab
    room = mao70 - contract
    fee = fee if fee is not None else max(0.0, round(room / 2, -2))
    buyer_price = contract + fee
    pa = fr.pa_defaults(address, county, buyer_price, None, None)
    a = flip.analyze(flip.clean({
        "address": address, "asking_price": buyer_price, "arv": arv, "rehab": rehab,
        "closing_buy": pa["closing_buy"], "holding_monthly": pa["holding_monthly"],
        "selling_pct": pa["selling_pct"], "months": DEFAULT_MONTHS,
        "investor_split_pct": 0}))  # the end buyer's own money: no investor split
    pa2 = fr.pa_defaults(address, county, contract, None, None)
    flags = []
    if room <= 0:
        flags.append(f"No room: your contract ${contract:,.0f} is at or over the buyer's "
                     f"70% max ${mao70:,.0f}. Renegotiate or pass.")
    elif fee > room:
        flags.append(f"The fee is over the room under the buyer's 70% max "
                     f"(${room:,.0f}): most buyers will pass.")
    if a["verdict"] in ("thin", "loses money"):
        flags.append(f"The end buyer's deal is {a['verdict']} at ${buyer_price:,.0f}.")
    return {
        "address": address, "county": county, "arv": round(arv), "rehab": round(rehab),
        "contract": round(contract), "fee": round(fee), "buyer_price": round(buyer_price),
        "buyer_mao_70": round(mao70), "room_under_70": round(room),
        "buyer": {"profit": a["profit"], "margin_pct": a["margin_pct"],
                  "roi_pct": a["roi_pct"], "verdict": a["verdict"],
                  "assumed": f"PA defaults ({pa['transfer_tax_pct']:g}% transfer tax split, "
                             f"selling {pa['selling_pct']:g}%, ${pa['holding_monthly']:,}/mo "
                             f"holding, {DEFAULT_MONTHS} months)"},
        "assignment": {"you_get": round(fee),
                       "note": "Assignment: you sell your contract for the fee; one closing. "
                               "Needs the Act 52 license and disclosures."},
        "double_close": {"you_get": round(fee - pa2["closing_buy"]),
                         "extra_cost": pa2["closing_buy"],
                         "note": "Double close: you buy, then sell the same day; you pay a "
                                 "second set of buying costs (title and your half of the "
                                 "transfer tax) and need the funds or transactional funding "
                                 "for the first closing. Ask your title company first."},
        "flags": flags, "label": "ESTIMATE: verify with Akeem's comps and a contractor bid",
        "act52": ACT52}


# --- the deal packet ---

def packet_md(lead: dict, c: dict, lic: dict) -> str:
    gate = (f"Marketed by {lic['name']}, PA license {lic['license_no']}"
            f"{', ' + lic['broker'] if lic['broker'] else ''}." if lic["licensed"] else
            "INTERNAL ONLY: not for buyers yet. Under Act 52, marketing this contract needs a "
            "PA real estate license. Record the licensee (e.g. Akeem) in the hub, or plan a "
            "double close instead. " + LAWYER)
    comps = lead.get("comps") or []
    arv_from = lead.get("arv_is") or "your estimate"
    lines = [
        f"# Deal packet (DRAFT): {c['address']}", "",
        f"**{gate}**", "",
        f"- Price to you: **${c['buyer_price']:,}** (as-is)",
        f"- ARV: ${c['arv']:,} ({arv_from})",
        f"- Rehab estimate: ${c['rehab']:,}"
        f"{' (' + lead['rehab_is'] + ')' if lead.get('rehab_is') else ''}",
        f"- 70% rule max for you: ${c['buyer_mao_70']:,}",
        f"- Your projected profit on these estimates: ${c['buyer']['profit']:,} "
        f"({c['buyer']['margin_pct']}% of ARV); {c['buyer']['assumed']}",
    ]
    for k, lab in (("sqft", "Size"), ("beds", "Beds"), ("baths", "Baths"),
                   ("year_built", "Year built")):
        if lead.get(k):
            lines.append(f"- {lab}: {lead[k]:g}" if isinstance(lead[k], float)
                         else f"- {lab}: {lead[k]}")
    if comps:
        lines += ["", "## Sold comps (public records)"]
        lines += [f"- {x.get('address')}: ${x.get('sale_price') or 0:,.0f} on "
                  f"{x.get('sale_date')} ({x.get('link')})" for x in comps[:6]]
    lines += ["", "## Terms",
              "- [EARNEST MONEY: amount and who holds it]",
              "- [CLOSING DATE and title company]",
              "- [ACCESS: showing times; photos attached]",
              "- Sold as-is. Buyer does their own inspection and due diligence; every "
              "number here is an estimate, not a promise.",
              "", "## Disclosures", BUYER_DISCLOSURE, "",
              f"[COMPANY NAME], [PHONE]. {LAWYER} for every disclosure before this goes to "
              "anyone.", "", "Equal Housing Opportunity."]
    return "\n".join(lines) + "\n"


def lead_for(db, tenant_id, lead_id: str) -> dict:
    lead = next((re_hub._lead(r) for r in re_hub._rows(db, tenant_id)
                 if r.key == f"{re_hub.LEAD_KEY}{lead_id}"), None)
    if lead is None:
        raise KeyError(lead_id)
    return lead


def deal_view(db, tenant_id, lead_id: str, raw: dict) -> dict:
    lead = lead_for(db, tenant_id, lead_id)
    c = calc({"address": lead["address"], "county": lead.get("county"),
              "arv": raw.get("arv", lead.get("arv")),
              "rehab": raw.get("rehab", lead.get("rehab")),
              "contract": raw.get("contract", lead.get("price")), "fee": raw.get("fee")})
    deal = {"address": lead["address"], "county": lead.get("county"),
            "buyer_price": c["buyer_price"], "rehab": c["rehab"], "beds": lead.get("beds")}
    lic = license_info(db, tenant_id)
    return {"calc": c, "matches": match(deal, buyers(db, tenant_id)), "license": lic,
            "packet": packet_md(lead, c, lic)}


def packet_to_preview(db, tenant_id, view: dict) -> dict:
    c = view["calc"]
    title = f"Deal packet: {c['address']} at ${c['buyer_price']:,} ({TAG})"[:300]
    have = db.scalar(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, ContentItem.title == title,
        ContentItem.status.in_(("draft", "in_review", "approved"))))
    if have is None:
        db.add(ContentItem(
            tenant_id=tenant_id, business_id=None, channel="email", kind="deal_packet",
            title=title, body=view["packet"], hashtags=[], assets=[], status="in_review",
            review={"passed": True, "template": True,
                    "note": "A deal packet draft. Fill the [BRACKETS], have the disclosures "
                            f"checked {LAWYER}, and send it yourself. "
                            + ("" if view["license"]["licensed"] else
                               "INTERNAL ONLY until a licensee is recorded (Act 52).")}))
        db.flush()
    return {"added": have is None, "title": title,
            "internal_only": not view["license"]["licensed"]}


def overview(db, tenant_id) -> dict:
    return {"buyers": buyers(db, tenant_id), "license": license_info(db, tenant_id),
            "strategies": STRATEGIES, "types": TYPES, "act52": ACT52,
            "seller_disclosure": SELLER_DISCLOSURE, "buyer_disclosure": BUYER_DISCLOSURE,
            "rules": ["Add only buyers who agreed to get deals from you; no public sign-up "
                      "page is published from here.",
                      ACT52 + " Without a recorded licensee, packets are INTERNAL ONLY.",
                      "Packets are drafts: download or Preview. Jackson never sends them.",
                      f"Every disclosure is a [BRACKET] {LAWYER}."],
            "updated": datetime.now(UTC).date().isoformat()}

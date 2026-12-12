"""ADR-224: the real estate desk. One screen for one job: the best deals Jackson found, and
any address checked in one step: what they want, the rehab, the comps, the ARV, the max
offer and the profit.

Nothing new is looked up here. It joins what Jackson already has: the lead (sheriff sale
list or a pasted list: asking price or amount owed, sale date, sqft, ARV, rehab), the free
comps (Philadelphia public records, flip_research), the rehab by scope and size, and the
Deal Desk math (flip.analyze). Every number says where it came from; what's missing says
what fills it. Saves nothing.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from . import flip, flip_research, re_data, re_hub, simple

BEST_N = 10


def _now() -> datetime:
    return datetime.now(UTC)


def _match(leads: list[dict], address: str) -> dict | None:
    k = re_hub.norm_key(address)
    return next((ld for ld in leads if re_hub._same(
        ld.get("key") or re_hub.norm_key(ld["address"]), k)), None)


def board(db, tenant_id, today: date | None = None) -> dict:
    """The best live deals, best first, and the counts. No investor, money or settings."""
    today = today or _now().date()
    h = re_hub.hub(db, tenant_id, today)
    live = [ld for ld in h["leads"]
            if not (ld.get("sale_date") and ld["sale_date"] < today.isoformat())]
    return {"best": [simple._card(ld, today) for ld in live[:BEST_N]],
            "counts": {"leads": len(live), "new_today": h["new_today"],
                       "sales_this_week": len(h["sales_this_week"])},
            "comps_source": _comps_source(db, tenant_id)}


def _comps_source(db, tenant_id) -> dict:
    """Where comps come from outside Philadelphia: plain words for the screen."""
    mode = re_data.status(db, tenant_id)["mode"]
    live = mode == "ready"
    from . import county_comps, rentcast_comps

    free = ("Philadelphia",) + county_comps.free_counties()
    rc = rentcast_comps.status(db, tenant_id)
    return {"free": "Public sale records: " + ", ".join(free),
            "free_counties": list(free),
            "paid": "BatchData (any county)", "paid_on": live, "paid_mode": mode,
            "rentcast": rc,
            "note": ("Jackson finds comps and the ARV by itself in York, Adams and "
                     "Philadelphia (free county records). " + (
                         "Everywhere else it uses RentCast (paid, listings not closed "
                         "sales), up to the monthly limit." if rc["mode"] == "ready" else
                         "Cumberland, Dauphin, Franklin, Lancaster, Lebanon and Perry don't "
                         "publish sale prices for free: those leads say MAYBE until RentCast "
                         "(paid) is connected, then Jackson fills the ARV in. You can "
                         "still type a number you trust."))}


def _src(typed, from_lead, lead_label: str):
    if typed is not None:
        return typed, "you typed it"
    if from_lead is not None:
        return from_lead, lead_label
    return None, None


def check(db, tenant_id, raw: dict, today: date | None = None, client=None) -> dict:
    """Everything about one address. Typed numbers win over the lead's, which win over
    Jackson's estimates."""
    today = today or _now().date()
    address = " ".join(str(raw.get("address") or "").split())[:200]
    if len(address) < 5:
        raise flip.Refused("address: the property's street address")
    leads = re_hub.hub(db, tenant_id, today)["leads"]
    ld = _match(leads, address)
    num = {k: flip._num(raw.get(k), k) if raw.get(k) not in (None, "") else None
           for k in ("asking_price", "arv", "rehab")}
    sqft = flip._num(raw.get("sqft"), "sqft", 0, 20_000) if raw.get("sqft") not in (
        None, "") else None
    L = ld or {}
    asking, asking_src = _src(num["asking_price"], L.get("price"), "the lead list")
    # ADR-227: what's owed on a sheriff sale judgment is a lien, never the price
    lien = ({"amount": round(L["judgment"]),
             "line": f"Owes ${round(L['judgment']):,} on the judgment (a lien, not a price; "
                     "the bidding can open lower or higher, and other liens may sit "
                     "behind it: get a title search before bidding).",
             "source": "the sheriff sale list"} if L.get("judgment") else None)
    county = raw.get("county") or L.get("county")
    if not ld:  # ADR-227: any address; the Census Bureau fills in town, county and ZIP
        from . import re_intake

        address, county = re_intake._full(address, county, client)
    arv_typed, arv_src = _src(num["arv"], L.get("arv"), "the lead (saved comps)")
    rehab_typed, rehab_src = _src(num["rehab"], L.get("rehab"), "the lead")
    form = {"address": ld["address"] if ld else address, "scope": raw.get("scope") or "mid",
            "sqft": sqft or L.get("sqft"), "county": county,
            "asking_price": asking, "arv": arv_typed, "rehab": rehab_typed}
    form = {k: v for k, v in form.items() if v not in (None, "")}
    from . import rentcast_comps

    r = flip_research.research(form, client,
                               paid=lambda: rentcast_comps.take(db, tenant_id))
    if r["comps"].get("paid"):
        rentcast_comps.note_result(db, tenant_id, r["comps"].get("error"))
    cases = {k: v for k, v in r["cases"].items() if "error" not in v}
    arv = ({"low": arv_typed, "base": arv_typed, "high": arv_typed, "source": arv_src}
           if arv_typed is not None else
           ({**r["arv"], "source": f"{len(r['comps']['comps'])} nearby sales "
                                    f"({r['comps'].get('source') or 'public records'})"
                                    + (f", {r['arv']['basis']}" if r["arv"].get("basis")
                                       else "")}
            if r["arv"] else None))
    rehab = ({"low": rehab_typed, "base": rehab_typed, "high": rehab_typed,
              "source": rehab_src} if rehab_typed is not None else
             ({"low": r["rehab"]["low"], "base": r["rehab"]["base"],
               "high": r["rehab"]["high"],
               "source": f"{r['rehab']['label']} at {round(r['sqft'] or 0):,} sqft "
                         "(Jackson's estimate)"} if r["rehab"] else None))
    base = cases.get("base")
    missing = []
    if asking is None:
        missing.append("What they want: type the asking price (no list Jackson reads has "
                       "this address).")
    if arv is None:
        missing.append(r["comps"].get("note") or "ARV: type it.")
    if rehab is None:
        missing.append(r.get("rehab_note") or "Rehab: type it.")
    profit = ({k: cases[k]["profit"] for k in ("low", "base", "high") if k in cases}
              if cases else None)
    if base:
        headline = (f"About ${base['profit']:,} profit at ${round(asking):,} "
                    f"({base['verdict']})")
    elif r["mao_70"].get("base"):
        headline = (f"Pay no more than ${r['mao_70']['base']['mao_70']:,} "
                    "(70% rule). Type what they want to see the profit.")
    else:
        headline = "Not enough numbers yet: fill what's missing below."
    out = {
        "address": form["address"], "county": r["pa"]["county"],
        "headline": headline,
        "lead": simple._card(ld, today) if ld else None,
        "asking": {"amount": round(asking), "source": asking_src} if asking else None,
        "lien": lien,
        "rehab": rehab, "arv": arv,
        "comps": r["comps"]["comps"][:8], "comps_note": r["comps"].get("note"),
        "max_offer": r["mao_70"].get("base", {}).get("mao_70"),
        "profit": profit, "verdict": base["verdict"] if base else None,
        "costs": base["costs"] if base else None,
        "missing": missing, "sqft": r["sqft"],
        "label": "Estimates from the sources named, not an appraisal. Check before you bid.",
        "scope": form.get("scope"),
    }
    from . import re_verdict  # ADR-228: the one-line BUY / PASS / MAYBE

    out["call"] = re_verdict.for_check(out, r)
    return out

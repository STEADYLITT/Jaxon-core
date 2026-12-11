"""ADR-222: "deals within $X all-in": the deals on the Deal Desk whose price plus rehab fit
a cap, best profit first. Profit is the desk's own estimate (ARV minus price, rehab,
buying, holding and selling costs) from the numbers Steady entered; nothing is fetched."""

from __future__ import annotations

from . import flip
from .flip import Refused

DEFAULT_CAP = 150_000


def under(db, tenant_id, cap: float | None = None) -> dict:
    cap = DEFAULT_CAP if cap is None else cap
    if not isinstance(cap, (int, float)) or cap <= 0 or cap > 10_000_000:
        raise Refused("cap: a dollar amount above 0")
    fits, over = [], []
    for d in flip.deals(db, tenant_id):
        if d.get("stage") in ("sold", "dead"):
            continue
        i, a = d["inputs"], d["analysis"]
        price = i.get("offer_price") if i.get("offer_price") is not None else i.get(
            "asking_price")
        if price is None or i.get("rehab") is None:
            continue
        all_in = price + i["rehab"]
        row = {"id": d["id"], "address": i["address"], "price": price, "rehab": i["rehab"],
               "price_plus_rehab": round(all_in, 2), "arv": i.get("arv"),
               "profit": a.get("profit"), "total_cost": a.get("total_cost"),
               "mao_70": a.get("mao_70"), "verdict": a.get("verdict"),
               "stage": d.get("stage"), "label": "estimate from your numbers"}
        (fits if all_in <= cap else over).append(row)
    fits.sort(key=lambda r: -(r["profit"] if r["profit"] is not None else float("-inf")))
    return {"cap": cap, "fits": fits, "over_cap": len(over),
            "rule": "price (your offer, else asking) + rehab at or under the cap; "
                    "best estimated profit first"}

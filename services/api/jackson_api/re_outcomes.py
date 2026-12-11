"""ADR-204: the Real Estate outcomes dashboard.

One page that answers "is this working?": leads, contacted, replied, appointments, offers,
contracts and deals closed; what it cost per lead, per contact, per appointment, per
contract and per closed deal; which channels and which lists pay off; and her $250k fund.

Every number is a count of real rows (leads in the Lead Hub, outcomes someone logged or a
send recorded, deals on the Flip Deal Desk) or money actually recorded (pipeline costs from
paid steps, marketing spend Steady typed after paying). Nothing is estimated or projected.
A cost per X is blank (None) until X is at least 1, never a made-up number.
"""

from datetime import UTC, date, datetime, timedelta

from . import flip, re_hub, re_pipeline

FUNNEL = [  # key, label, where it comes from
    ("leads", "Leads", "unique addresses in the Lead Hub (duplicates merged, dismissed left out)"),
    ("contacted", "Contacted", "leads with at least one send: mailed, emailed, texted or called"),
    ("replied", "Replied", "leads where the seller answered"),
    ("appointment", "Appointments", "leads with an appointment logged"),
    ("offer", "Offers", "leads with an offer logged"),
    ("contract", "Contracts", "leads logged as under contract"),
    ("closed", "Deals closed", "deals marked sold on the Flip Deal Desk"),
]
PER = [("leads", "lead"), ("contacted", "contact"), ("appointment", "appointment"),
       ("contract", "contract"), ("closed", "closed deal")]
WEEKS = 8


def _now() -> datetime:
    return datetime.now(UTC)


def _pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 1) if b else None


def _per(cents: int, n: int) -> int | None:
    return round(cents / n) if cents and n else None


def _week(day: str, today: date) -> int | None:
    """0 for this week (Mon-Sun), 1 for last week ... None when older than WEEKS or bad."""
    try:
        d = date.fromisoformat(day[:10])
    except (TypeError, ValueError):
        return None
    monday = today - timedelta(days=today.weekday())
    if d > today:
        return None
    w = (monday - (d - timedelta(days=d.weekday()))).days // 7
    return w if 0 <= w < WEEKS else None


def dashboard(db, tenant_id, today: date | None = None) -> dict:
    today = today or _now().date()
    leads = [re_hub._lead(r) for r in re_hub._rows(db, tenant_id)]
    live = [ld for ld in leads if ld["status"] != "dismissed"]
    by_id = {ld["id"]: ld for ld in leads}
    ev = re_pipeline.outcomes(db, tenant_id)
    deals = flip.board(db, tenant_id)
    sold = next(c["deals"] for c in deals["columns"] if c["key"] == "sold")

    def leads_with(kind, events=ev):
        return {e["lead_id"] for e in events if e["kind"] == kind}

    hit = {"contacted": leads_with("sent")}
    for k in ("replied", "appointment", "offer", "contract", "dead"):
        hit[k] = leads_with(k)
    n = {"leads": len(live), "closed": len(sold),
         **{k: len(v) for k, v in hit.items()}}
    funnel = []
    prev = None
    for k, label, src in FUNNEL:
        funnel.append({"key": k, "label": label, "from": src, "n": n[k],
                       "of_prev_pct": _pct(n[k], n[prev]) if prev else None})
        prev = k

    # money: only what was really spent
    pipe_cents = sum(c["cents"] for c in re_pipeline.costs(db, tenant_id))
    mk = deals["marketing"]
    mk_cents = round(mk["spent"] * 100)
    total = pipe_cents + mk_cents
    by_stage = {}
    for c in re_pipeline.costs(db, tenant_id):
        by_stage[c["stage"]] = by_stage.get(c["stage"], 0) + c["cents"]
    profit = [d["sale_minus_buy_and_rehab"] for d in sold if "sale_minus_buy_and_rehab" in d]
    money = {
        "spent_cents": total, "pipeline_cents": pipe_cents, "marketing_cents": mk_cents,
        "by_stage": [{"stage": k, "cents": v} for k, v in sorted(by_stage.items())],
        "per": [{"key": k, "label": f"per {w}", "cents": _per(total, n[k])} for k, w in PER],
        "closed_profit": round(sum(profit)) if profit else None,
        "closed_with_actuals": len(profit),
        "marketing_line": mk["line"],
    }

    # channels: each lead counts once per channel
    chans = []
    for ch in re_pipeline.CHANNELS:
        sent = {e["lead_id"] for e in ev if e["kind"] == "sent" and e["channel"] == ch}
        rep = {e["lead_id"] for e in ev if e["kind"] == "replied" and e["channel"] == ch}
        appt = {e["lead_id"] for e in ev if e["kind"] == "appointment" and e["channel"] == ch}
        if sent or rep or appt:
            chans.append({"channel": ch, "contacted": len(sent), "replied": len(rep),
                          "appointment": len(appt), "reply_pct": _pct(len(rep), len(sent))})

    # lists: which sources the leads, replies and contracts came from (a stacked lead
    # counts for each list it is on)
    srcs = []
    for key, (label, _) in re_hub.LIST_TYPES.items():
        ids = {ld["id"] for ld in live if key in (ld.get("sources") or [])}
        if not ids:
            continue
        srcs.append({"key": key, "label": label, "leads": len(ids),
                     "contacted": len(ids & hit["contacted"]),
                     "replied": len(ids & hit["replied"]),
                     "appointment": len(ids & hit["appointment"]),
                     "contract": len(ids & hit["contract"])})
    srcs.sort(key=lambda s: (-s["contract"], -s["appointment"], -s["replied"], -s["leads"]))

    # the last WEEKS weeks, oldest first
    weeks = [{"start": (today - timedelta(days=today.weekday(), weeks=i)).isoformat(),
              "leads": 0, "contacted": 0, "replied": 0, "appointment": 0, "contract": 0}
             for i in range(WEEKS)]
    for ld in live:
        w = _week(str(ld.get("added") or ""), today)
        if w is not None:
            weeks[w]["leads"] += 1
    first = {}  # (lead, kind) -> the first day it happened, so a lead counts once
    for e in ev:
        k = "contacted" if e["kind"] == "sent" else e["kind"]
        if k in ("contacted", "replied", "appointment", "contract"):
            key = (e["lead_id"], k)
            if key not in first or e["date"] < first[key]:
                first[key] = e["date"]
    for (_, k), day in first.items():
        w = _week(day, today)
        if w is not None:
            weeks[w][k] += 1
    weeks.reverse()

    f = deals["fund"]
    fund = {k: f[k] for k in ("total", "entered", "committed", "deployed", "available",
                              "returned", "over", "line")}
    fund["open_deals"] = len(f["deals"])
    recent = sorted(ev, key=lambda e: e["logged"], reverse=True)[:10]
    return {
        "date": today.isoformat(), "funnel": funnel, "n": n, "money": money,
        "channels": chans, "sources": srcs, "weeks": weeks, "fund": fund,
        "dead": n["dead"],
        "recent": [{"date": e["date"], "kind": e["kind"], "channel": e["channel"],
                    "address": by_id.get(e["lead_id"], {}).get("address", e["address"])}
                   for e in recent],
        "empty": not live and not ev and not sold,
        "rules": [
            "Real rows only: a lead in the Lead Hub, an outcome logged or a send recorded, "
            "a deal on the Flip Deal Desk. Nothing is estimated or projected.",
            "Spent is pipeline costs from paid steps plus marketing you recorded after "
            "paying. A cost per X stays blank until X is at least 1.",
            "Each lead counts once per stage, however many letters, texts or calls it got.",
            "Her fund is only what you entered on the Deal Desk.",
        ],
    }

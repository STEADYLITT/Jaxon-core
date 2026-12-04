"""Jackson's top pick today, and the best idea per business line (ADR-146).

The daily scan proposes sourced ideas for every line, each with a Track B-style test (an
offer, the first three drafts to make, 1 real sale in 14 days, under $20, no ad spend, and
the stop rule). This module ranks today's ideas the Track B way (reality.score_idea) and
picks one for Home. Real rows only: no idea from today's scan means Home says so, and the
last pick is shown with its date instead of pretending it's new.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

TODAY_HOURS = 36  # a morning scan still counts as "today" until the next one lands


def _line_name(key: str | None) -> str:
    from .lines import BY_KEY

    ln = BY_KEY.get(key or "")
    return ln.name if ln else (key or "no line")


def _test(o) -> dict:
    """The idea's test: its own offer and first steps when the scan gave them; the fixed
    Track B goal, cap and stop rule either way (they are rules, not guesses)."""
    from .reality import CAP_CENTS, GOAL, STOP

    t = (o.scores or {}).get("test") or {}
    return {"offer": t.get("offer"), "first_steps": list(t.get("first_steps") or [])[:3],
            "goal": GOAL, "cap_usd": CAP_CENTS / 100, "ads": "none", "stop": STOP}


def today(db, tenant_id, now: datetime | None = None) -> dict:
    """{pick, as_of, fresh, by_line, covered, lines, how}. `fresh` is False when the pick
    comes from an older scan (then `as_of` says when)."""
    from .ideas import LINE_QUERIES
    from .lines import LINE_KEYS
    from .models import Opportunity
    from .reality import EXTRA_HANDS, HANDS, HOW, _live, ordered, score_idea

    now = now or datetime.now(UTC)
    live = _live([*HANDS, *EXTRA_HANDS])
    rows = db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.dedupe_key.like("idea:%"),
        Opportunity.status.not_in(("rejected",)))
        .order_by(Opportunity.updated_at.desc()).limit(120)).all()
    since = now - timedelta(hours=TODAY_HOURS)
    fresh = [o for o in rows if o.updated_at and o.updated_at >= since]
    pool = fresh or rows[:40]
    scored = []
    for o in pool:
        s = score_idea(o, live)
        if s:
            scored.append({**s, "line_name": _line_name(o.category), "test": _test(o),
                           "as_of": o.updated_at.isoformat() if o.updated_at else None})
    best = ordered(scored)
    pick = best[0] if best else None
    lines = [k for k in LINE_KEYS if k in LINE_QUERIES]
    by_line = []
    for k in lines:
        mine = [x for x in best if x["line"] == k]
        n_today = sum(1 for o in fresh if o.category == k)
        by_line.append({"line": k, "name": _line_name(k), "ideas_today": n_today,
                        "best": ({"id": mine[0]["id"], "title": mine[0]["title"],
                                  "fit": mine[0]["fit"], "blockers": len(mine[0]["blockers"])}
                                 if mine else None),
                        "note": ("research only: never sold in a test" if k == "realestate"
                                 else None if n_today else "no sourced idea in today's scan")})
    return {"pick": pick, "fresh": bool(fresh) and pick is not None,
            "as_of": pick["as_of"] if pick else None, "by_line": by_line,
            "covered": sum(1 for b in by_line if b["ideas_today"]), "lines": len(by_line),
            "ideas_today": len(fresh), "how": HOW}


def brief_lines(t: dict) -> list[str]:
    """The morning email's "top pick" block, from today()."""
    p = t.get("pick")
    out = ["JACKSON'S TOP PICK TODAY"]
    if not p:
        return out + ["No sourced idea to pick yet (Rule Zero: no source, no idea).", ""]
    when = "" if t.get("fresh") else f" (from an older scan, {str(t.get('as_of'))[:10]})"
    test = p["test"]
    out += [f"{p['title']} ({p['line_name']}){when}",
            f"   Why: {'; '.join(p['why'][:3])}"]
    if p["blockers"]:
        out.append(f"   Before it can start: {'; '.join(p['blockers'])}")
    if test.get("offer"):
        out.append(f"   The offer: {test['offer']}")
    out += [f"   The test: {test['goal']}, under ${test['cap_usd']:.0f}, no ad spend.",
            "   Sources: " + ", ".join(s["url"] for s in p["sources"][:3]),
            f"   Lines with a sourced idea today: {t['covered']} of {t['lines']}.", ""]
    return out

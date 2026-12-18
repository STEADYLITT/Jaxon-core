"""ADR-249: the Research team (the Research leg), every piece switched off.

Jackson's Research leg as five named agents over the research Jackson already keeps:
opportunities with their cited signals (ADR-023), the daily idea scans (ADR-061), web
research via Apify (ADR-043: Google search, Trends), clip scouting (ADR-052), marketplace
research (ADR-053) and support tickets with their mood read by plain rules (ADR-068).

What it does:
- `board()` is the dashboard: each agent, what it does, whether its switch is on, which
  keys it would use (present or missing, never the values), and the latest report.
- `trend_scout()`, `competitor_watch()` and `pain_points()` read what is already saved in
  Jackson. None of them scrapes or calls a paid service.
- `score_idea()` is the Idea Scorer: demand, profit, speed to first sale and fit with the
  three offers, each from the idea's own saved numbers. Missing numbers stay missing; the
  score says how much of it is covered. The result is kept on the Opportunity row
  (`scores["research_team"]`), where the ideas live.
- `lead_report()` is the Research Lead: the week's top three ideas for Jackson, with what
  the other agents found, saved in memory (`research_team:report:<week>`). Read-only:
  nothing is launched, bought, posted or sent, and no idea changes status.

Scraping costs money (Apify bills per result), so nothing here scrapes on a button press.
The one scrape step is the "Weekly trend pull": its own switch, OFF by default, and only
in the weekly n8n run with the Lead and the Trend Scout on too. Even then it only files
one capped Google Trends request (the existing web research task, ADR-043) that waits for
Steady's OK before anything is paid.

Switches (MemoryRecord `research_team:switch:<key>`) are OFF until Steady turns one on.
The weekly n8n run (`research-run`, event `research.run`) does nothing unless the Research
Lead is on, and then only the pieces whose agents are on. The "Run research once now"
button runs every reading piece once on what is already in the database.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import select

from .models import Artifact, Business, MemoryRecord, Opportunity, Ticket

TAG = "ADR-249"
SWITCH = "research_team:switch:"
REPORT = "research_team:report:"
WINDOW_DAYS = 7  # the weekly run reads the last week
MANUAL_DAYS = 30  # the button reads the last month of what's already saved
TOP = 3
OPEN = ("new", "researching", "validated")  # ideas still being looked at

# What the Trend Scout's weekly pull searches for (search terms, not claims).
TOPICS = ["trading course", "AI for small business", "small business website"]
PULL_ITEMS = 20  # results asked of Apify per pull (the cap follows from it)

# --- the three offers the Idea Scorer checks fit against ----------------------------------
OFFERS = [
    {"name": "Make It Command", "business": "Steady Ventures",
     "lines": {"agency", "marketing", "sales", "factory"},
     "words": ("website", "web site", "app", "local business", "small business",
               "booking", "ai tool", "automation", "contractor", "agency")},
    {"name": "Steady Trades University", "business": "Steady Trades University",
     "lines": {"courses"},
     "words": ("trading", "trader", "chart", "stock", "options", "futures", "course",
               "class", "classes", "certificate")},
    {"name": "Replay Trainer", "business": "Steady Trades University", "lines": set(),
     "words": ("replay", "practice", "practise", "entries", "exits", "paper trading")},
]

# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = it can't be switched on).

AGENTS = [
    {"key": "lead", "name": "Research Lead", "brain": "Automation",
     "job": "Ranks the week's scored ideas and writes Jackson a top-three ideas report with "
            "what the other agents found. Saved in memory, read-only: nothing is launched.",
     "auto": "Every Monday (n8n workflow research-run) writes the week's report, using only "
             "the pieces whose agents are on.",
     "keys": [], "needs": ["the n8n workflow research-run installed and turned on"]},
    {"key": "trend_scout", "name": "Trend Scout", "brain": "Automation",
     "job": "Lists what's rising from research already saved in Jackson (Google Trends and "
            "search results, YouTube picks, trend numbers on ideas), each with its link. It "
            "doesn't scrape.",
     "auto": "Lists the week's saved trends. With the Weekly trend pull on too, files one "
             "capped Google Trends request that waits for your OK.",
     "keys": ["APIFY_TOKEN", "YOUTUBE_API_KEY"], "needs": []},
    {"key": "competitor_watcher", "name": "Competitor Watcher", "brain": "Automation",
     "job": "Lists competitor prices and how many sellers there are, from research already "
            "saved (each with its link). It doesn't scrape.",
     "auto": "Lists the week's saved competitor numbers.",
     "keys": [],
     "needs": ["a competitor list and a Meta Ad Library scraper (not built) to save their "
               "new ads each week"]},
    {"key": "pain_miner", "name": "Pain-Point Miner", "brain": "Automation",
     "job": "Counts what people complain about in the week's customer messages (support "
            "tickets), by the words they actually used. Plain rules, no guessing.",
     "auto": "Lists the week's complaints.",
     "keys": [],
     "needs": ["comments and reviews from your posts and pages (not collected yet: tickets "
               "only today)"]},
    {"key": "idea_scorer", "name": "Idea Scorer", "brain": "Automation",
     "job": "Scores each idea 0-100 on demand, profit, speed to first sale and fit with Make "
            "It Command, Steady Trades University and the Replay Trainer, from the idea's "
            "own saved numbers. Missing numbers stay missing.",
     "auto": "Scores the week's ideas.",
     "keys": [], "needs": []},
]
BY_KEY = {a["key"]: a for a in AGENTS}
PIECES = {"trend_scout": "trends", "competitor_watcher": "competitors",
          "pain_miner": "pains", "idea_scorer": "scores"}

# The one scrape step: its own switch, separate from the agents, OFF by default.
PULLS = [
    {"key": "trend_pull", "name": "Weekly trend pull",
     "job": "Once a week, one Google Trends request via Apify for: " + ", ".join(TOPICS)
            + ". It waits for your OK of the capped cost before anything is paid.",
     "keys": ["APIFY_TOKEN"],
     "needs": ["the Research Lead and the Trend Scout switched on",
               "your OK on each request (Apify bills per result)"]},
]
PULL_KEY = {p["key"]: p for p in PULLS}

# The Idea Scorer's rules (Jackson's rules, not a platform's): change them here.
WEIGHTS = {"demand": 0.30, "profit": 0.30, "speed": 0.20, "fit": 0.20}
PROFIT_FULL_USD = 1000  # a month's profit at which "profit" scores full marks
EVIDENCE_FULL = 4  # independent cited sources at which "demand" scores full marks


class Refused(ValueError):
    pass


# --- switches -----------------------------------------------------------------------------

def _switch_rows(db, tenant_id) -> dict[str, MemoryRecord]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{SWITCH}%"),
        MemoryRecord.status == "active")).all()
    return {r.key.removeprefix(SWITCH): r for r in rows}


def _on(row: MemoryRecord | None) -> bool:
    try:
        return bool(row is not None and json.loads(row.content).get("on") is True)
    except (ValueError, AttributeError):
        return False


def switches(db, tenant_id) -> dict[str, bool]:
    """Every agent's and every pull's switch; no row = OFF."""
    rows = _switch_rows(db, tenant_id)
    return {k: _on(rows.get(k)) for k in [*BY_KEY, *PULL_KEY]}


def can_switch(agent: dict) -> bool:
    return agent.get("auto") is not None


def set_switch(db, tenant_id, user_id, key: str, on: bool) -> bool:
    agent = BY_KEY.get(key) or PULL_KEY.get(key)
    if agent is None:
        raise Refused(f"no agent '{key[:40]}' on the Research team")
    if on and key in BY_KEY and not can_switch(agent):
        raise Refused(f"{agent['name']} has nothing to run by itself yet: "
                      + "; ".join(agent["needs"]))
    old = _switch_rows(db, tenant_id).get(key)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="project_state", epistemic="fact",
                        key=f"{SWITCH}{key}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps({"on": bool(on)}),
                        supersedes_id=old.id if old is not None else None))
    return bool(on)


def keys(agent: dict) -> list[dict]:
    """Which keys this agent would use: present or missing. Never the values."""
    return [{"name": k, "set": bool(os.environ.get(k, "").strip())} for k in agent["keys"]]


# --- helpers ------------------------------------------------------------------------------

def week_label(now: datetime | None = None) -> str:
    y, w, _ = (now or datetime.now(UTC)).isocalendar()
    return f"{y}-W{w:02d}"


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def _when(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def _web(url) -> str | None:
    u = str(url or "")
    return u[:500] if u.startswith(("http://", "https://")) else None


def _txt(s, n: int = 160) -> str:
    return " ".join(str(s or "").split())[:n]


def _saved(db, tenant_id, since: datetime, types: tuple[str, ...]) -> tuple[list, list[str]]:
    """Research files already saved (no new fetch): [(type, data)] and notes."""
    from .artifacts import LocalArtifactStore

    rows = db.scalars(select(Artifact).where(
        Artifact.tenant_id == tenant_id, Artifact.kind == "research",
        Artifact.created_at >= since).order_by(Artifact.created_at.desc()).limit(40)).all()
    out, notes, store = [], [], None
    for a in rows:
        t = (a.meta or {}).get("type")
        if t not in types:
            continue
        try:
            store = store or LocalArtifactStore()
            out.append((t, json.loads(store.get(a.storage_key))))
        except (OSError, ValueError):
            notes.append(f"a saved research file ({t}) couldn't be read")
    return out, notes


def _signals(db, tenant_id, since: datetime, types: set[str]) -> list[tuple]:
    from .opportunities import SIGNAL_TYPES

    out = []
    for o in db.scalars(select(Opportunity).where(
            Opportunity.tenant_id == tenant_id, Opportunity.updated_at >= since)
            .order_by(Opportunity.updated_at.desc()).limit(200)):
        for s in o.signals or []:
            when = _when(s.get("observed_at"))
            if s.get("type") in types and _web(s.get("source_url")) and when and when >= since:
                out.append((o, s, SIGNAL_TYPES[s["type"]][0]))
    return out


# --- the Trend Scout ----------------------------------------------------------------------

def trend_scout(db, tenant_id, days: int = WINDOW_DAYS) -> dict:
    """What's rising, from research already saved. Every line keeps its link."""
    since = _since(days)
    items: list[dict] = []
    files, notes = _saved(db, tenant_id, since, ("web_trends", "web_search",
                                                 "clip_candidates"))
    for t, data in files:
        rows = data.get("results") if t != "clip_candidates" else data.get("picks")
        for r in (rows or [])[:60]:
            if not isinstance(r, dict) or not _web(r.get("url")):
                continue
            if t == "web_trends":
                rising = ", ".join(_txt(q, 40) for q in (r.get("rising") or [])[:3] if q)
                what = (f"Google Trends '{_txt(r.get('term'), 60)}': latest "
                        f"{r.get('latest')}, 3-month average {r.get('average')}"
                        + (f"; rising searches: {rising}" if rising else ""))
            elif t == "web_search":
                if (r.get("rank") or 99) > 3:
                    continue
                what = (f"Search '{_txt(r.get('term'), 60)}' #{r.get('rank')}: "
                        f"{_txt(r.get('title'), 100)}")
            else:
                views = r.get("views")
                what = (f"{_txt(r.get('platform'), 20)}: {_txt(r.get('title'), 100)} by "
                        f"{_txt(r.get('creator'), 60)}"
                        + (f", {views:,} views" if isinstance(views, int) else ""))
            items.append({"what": what, "url": _web(r["url"]), "from": t})
    for o, s, meaning in _signals(db, tenant_id, since, {"search_interest", "trend_growth"}):
        items.append({"what": f"{_txt(o.title, 100)}: {meaning} {s.get('value')}",
                      "url": _web(s["source_url"]), "from": "idea signal"})
    if not items:
        notes.append("no trend research saved in this window: run Web research (Trends, "
                     "capped, asks first) or the daily idea scan to add some")
    return {"items": items[:20], "count": len(items), "notes": notes}


# --- the Competitor Watcher ---------------------------------------------------------------

def competitor_watch(db, tenant_id, days: int = WINDOW_DAYS) -> dict:
    """Competitor prices and seller counts from research already saved, each cited."""
    since = _since(days)
    items: list[dict] = []
    for o, s, meaning in _signals(db, tenant_id, since, {"competitor_count", "avg_price"}):
        v = s.get("value")
        val = f"${v:,.2f}" if s["type"] == "avg_price" and isinstance(v, int | float) else v
        items.append({"what": f"{_txt(o.title, 100)}: {meaning} {val}",
                      "url": _web(s["source_url"]), "from": "idea signal"})
    files, notes = _saved(db, tenant_id, since, ("marketplace_research",))
    for _, data in files:
        for row in (data.get("results") or [])[:5]:
            for it in ((row or {}).get("amazon") or [])[:3]:
                if not isinstance(it, dict) or not _web(it.get("url")):
                    continue
                cents = it.get("buy_box_cents") or it.get("lowest_cents")
                price = f" at ${cents / 100:,.2f}" if isinstance(cents, int) else ""
                items.append({"what": f"Amazon '{_txt(row.get('keyword'), 60)}': "
                                      f"{_txt(it.get('title'), 100)}{price}",
                              "url": _web(it["url"]), "from": "marketplace research"})
    if not items:
        notes.append("no competitor numbers saved in this window")
    return {"items": items[:20], "count": len(items), "notes": notes}


# --- the Pain-Point Miner -----------------------------------------------------------------

def pain_points(db, tenant_id, days: int = WINDOW_DAYS) -> dict:
    """What people complain about: the words they used, counted. No names or addresses."""
    from .signal import mood

    since = _since(days)
    tickets = db.scalars(select(Ticket).where(
        Ticket.tenant_id == tenant_id, Ticket.created_at >= since).limit(500)).all()
    names = {b.id: b.name for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id)).all()}
    words: dict[str, dict] = {}
    unhappy = 0
    for t in tickets:
        state, reasons = t.mood, list(t.mood_reasons or [])
        if not reasons:
            state, reasons = mood(f"{t.subject}\n{t.body}")
        if state == "calm" or not reasons:
            continue
        unhappy += 1
        for w in {str(r).lower() for r in reasons}:
            e = words.setdefault(w, {"count": 0, "where": set()})
            e["count"] += 1
            e["where"].add(names.get(t.business_id) or "no company yet")
    ranked = sorted(words.items(), key=lambda kv: (-kv[1]["count"], kv[0]))
    items = [{"what": f"'{w}' in {e['count']} message{'s' if e['count'] != 1 else ''} "
                      f"({', '.join(sorted(e['where']))})", "count": e["count"]}
             for w, e in ranked[:10]]
    notes = [] if tickets else ["no customer messages in this window"]
    return {"items": items, "messages": len(tickets), "unhappy": unhappy, "notes": notes}


# --- the Idea Scorer ----------------------------------------------------------------------

def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def score_idea(o: Opportunity) -> dict:
    """Demand, profit, speed and fit, each 0..1 from the idea's own saved numbers, or None
    when it has none (never guessed). Fit is always known: it's about Steady's offers."""
    sc = o.scores or {}
    comp, basis = {}, {}
    engine = sc.get("components") or {}
    srcs = {urlparse(str(s.get("source_url") or s.get("url") or "")).hostname
            for s in list(o.signals or []) + list(o.sources or []) if isinstance(s, dict)}
    srcs |= {urlparse(str(s)).hostname for s in o.sources or [] if isinstance(s, str)}
    srcs.discard(None)
    srcs.discard("")
    if isinstance(engine.get("demand"), int | float):
        comp["demand"], basis["demand"] = _clamp(engine["demand"]), "search and sales signals"
    elif srcs:
        comp["demand"] = _clamp(len(srcs) / EVIDENCE_FULL)
        basis["demand"] = f"{len(srcs)} independent cited source(s)"
    else:
        comp["demand"] = None
    econ = o.economics or {}
    profit = econ.get("monthly_profit_usd")
    if isinstance(profit, int | float):
        comp["profit"] = _clamp(profit / PROFIT_FULL_USD)
        basis["profit"] = f"${profit:,.2f} a month from its own price, cost and units"
    elif isinstance(engine.get("margin"), int | float):
        comp["profit"], basis["profit"] = _clamp(engine["margin"]), "price vs. unit cost"
    else:
        comp["profit"] = None
    test, plan = sc.get("test"), sc.get("plan") or {}
    if o.category == "realestate":
        comp["speed"], basis["speed"] = 0.0, "real estate is research only"
    elif isinstance(test, dict) and test.get("offer"):
        comp["speed"], basis["speed"] = 1.0, "has a 14-day test for one sale"
    elif isinstance(plan.get("days"), int | float) and plan["days"] > 0:
        comp["speed"] = _clamp(1 - plan["days"] / 90)
        basis["speed"] = f"its plan runs {int(plan['days'])} days"
    else:
        comp["speed"] = None
    text = f"{o.title} {o.summary or ''}".lower()
    fits = [f["name"] for f in OFFERS if (o.category or "") in f["lines"]
            or any(re.search(rf"\b{re.escape(w)}s?\b", text) for w in f["words"])]
    comp["fit"] = 1.0 if fits else 0.0
    basis["fit"] = ("fits " + ", ".join(fits)) if fits else "none of the three offers"
    have = {k: v for k, v in comp.items() if v is not None}
    covered = sum(WEIGHTS[k] for k in have)
    overall = sum(WEIGHTS[k] * v for k, v in have.items()) / covered if covered else 0.0
    return {"score": round(overall * 100, 1), "coverage": round(covered, 2),
            # ranking: an idea backed by more of the four counts for more
            "rank_score": round(overall * 100 * (0.5 + 0.5 * covered), 1),
            "components": {k: (round(v, 3) if v is not None else None)
                           for k, v in comp.items()},
            "basis": basis, "missing": [k for k, v in comp.items() if v is None],
            "fits": fits, "weights": WEIGHTS}


def _ideas(db, tenant_id, days: int) -> list[Opportunity]:
    return list(db.scalars(select(Opportunity).where(
        Opportunity.tenant_id == tenant_id, Opportunity.status.in_(OPEN),
        Opportunity.updated_at >= _since(days)).limit(300)).all())


def score_ideas(db, tenant_id, days: int = WINDOW_DAYS, week: str | None = None) -> list:
    """Score the window's open ideas and keep the score on each idea's own row. Status is
    never touched (that's Steady's call)."""
    week = week or week_label()
    out = []
    for o in _ideas(db, tenant_id, days):
        s = {**score_idea(o), "week": week, "by": TAG}
        o.scores = {**(o.scores or {}), "research_team": s}
        out.append((o, s))
    if out:
        db.flush()
    return out


# --- the Research Lead --------------------------------------------------------------------

def _line(n: int, o: Opportunity, s: dict) -> list[str]:
    parts = ", ".join(f"{k} {'-' if v is None else v}" for k, v in s["components"].items())
    srcs = [u for u in (_web(x.get("url") if isinstance(x, dict) else x)
                        for x in (o.sources or [])) if u][:3]
    out = [f"{n}. {_txt(o.title, 200)}: score {s['score']}/100 ({parts})"]
    if s["missing"]:
        out.append(f"   Missing (not guessed): {', '.join(s['missing'])}")
    out.append(f"   Fit: {s['basis']['fit']}")
    if o.summary:
        out.append(f"   Why: {_txt(o.summary, 300)}")
    if srcs:
        out.append(f"   Sources: {' '.join(srcs)}")
    return out


def lead_report(db, tenant_id, pieces: set[str] | None = None, days: int = WINDOW_DAYS,
                week: str | None = None) -> dict:
    """The week's top three ideas for Jackson, plus what the other agents found. Saved in
    memory; nothing is launched and no idea changes status. `pieces` limits which agents
    work (trends, competitors, pains, scores); None = all of them."""
    week = week or week_label()
    want = set(PIECES.values()) if pieces is None else set(pieces)
    if "scores" in want:
        ranked = sorted(score_ideas(db, tenant_id, days, week),
                        key=lambda p: (-p[1]["rank_score"], p[0].title))
        how = "ranked by the Idea Scorer (demand, profit, speed, fit)"
    else:  # the Idea Scorer is off: the engine's own score, as saved
        rows = sorted(_ideas(db, tenant_id, days), key=lambda o: (-(o.score or 0), o.title))
        ranked = [(o, {**score_idea(o), "score": round(o.score or 0, 1)}) for o in rows]
        how = "ranked by each idea's saved score (the Idea Scorer is off)"
    top = ranked[:TOP]
    found = {}
    if "trends" in want:
        found["trends"] = trend_scout(db, tenant_id, days)
    if "competitors" in want:
        found["competitors"] = competitor_watch(db, tenant_id, days)
    if "pains" in want:
        found["pains"] = pain_points(db, tenant_id, days)

    lines = [f"Research team, week {week}: top {TOP} ideas for Jackson",
             f"From the last {days} days of research already saved; {how}.",
             "Read-only: nothing is launched, bought, posted or sent, and no idea's status "
             "changed.", ""]
    if top:
        for n, (o, s) in enumerate(top, 1):
            lines += _line(n, o, s)
    else:
        lines.append("No open ideas in this window yet. Run the daily idea scan or Web "
                     "research to add some.")
    heads = {"trends": "What's rising (Trend Scout)",
             "competitors": "Competitors (Competitor Watcher)",
             "pains": "What people complain about (Pain-Point Miner)"}
    for k, head in heads.items():
        if k not in found:
            continue
        f = found[k]
        lines += ["", f"{head}:"]
        for it in f["items"][:5]:
            lines.append(f"- {it['what']}" + (f" ({it['url']})" if it.get("url") else ""))
        if not f["items"]:
            lines.append("- nothing yet" + (f": {f['notes'][0]}" if f["notes"] else ""))
    text = "\n".join(lines)[:20000]
    key = f"{REPORT}{week}"
    old = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == key,
        MemoryRecord.status == "active"))
    if old is not None:
        old.status = "superseded"
    top_rows = [{"id": str(o.id), "title": o.title, "score": s["score"],
                 "missing": s["missing"], "fits": s["fits"]} for o, s in top]
    db.add(MemoryRecord(
        tenant_id=tenant_id, kind="project_state", epistemic="inference", key=key,
        content=text, impact="low", source_type="run", created_by_agent="research_lead",
        source_detail={"tag": TAG, "week": week, "days": days, "top": top_rows,
                       "pieces": sorted(want),
                       "counts": {k: f.get("count", len(f["items"]))
                                  for k, f in found.items()}},
        supersedes_id=old.id if old is not None else None))
    db.flush()
    return {"week": week, "days": days, "ideas": len(ranked), "top": top_rows,
            "found": {k: {"items": f["items"][:10], "notes": f["notes"]}
                      for k, f in found.items()},
            "report": text}


def run_once(db, tenant_id) -> dict:
    """The button: every reading piece once, on the last month of what's already saved.
    Never scrapes, never files a pull, whatever the switches say."""
    return lead_report(db, tenant_id, None, MANUAL_DAYS)


# --- the weekly run -----------------------------------------------------------------------

def _pull(db, tenant_id, week: str) -> str:
    """File one capped Google Trends request (the existing web research task). It waits for
    Steady's OK of the cost before Apify is called; nothing is paid here."""
    from .connectors import webresearch as R
    from .runs import CommandError, create_run

    if not R.configured():
        return "trend pull skipped: Apify isn't connected (APIFY_TOKEN)"
    by = _switch_rows(db, tenant_id).get("trend_pull")
    if by is None or by.created_by_user is None:
        return "trend pull skipped: no owner on its switch"
    cap = R.estimate_cents("trends", PULL_ITEMS)
    try:
        run, made = create_run(db, tenant_id, by.created_by_user, {
            "type": "BUILD", "objective": "Research team: weekly trend pull (Google Trends via "
                                          f"Apify) for {', '.join(TOPICS)}"[:300],
            "idempotency_key": f"research-pull-{week}"},
            first_task={"kind": "web_research", "title": "Weekly trend pull (Google Trends)",
                        "tool_scope": [],
                        "input": {"kind": "trends", "terms": TOPICS, "location": "",
                                  "country": "us", "items": PULL_ITEMS}})
    except CommandError as e:
        return f"trend pull not filed: {e.message}"[:200]
    if not made:
        return "trend pull already filed this week"
    return (f"trend pull filed, waiting for your OK (capped at ${cap / 100:.2f}; nothing is "
            "paid until you approve it)")


def weekly(db, tenant_id) -> dict:
    """The automatic run (n8n event research.run): nothing unless the Lead is on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Research Lead is switched off: nothing done"}
    pieces = {p for agent, p in PIECES.items() if on.get(agent)}
    if not pieces:
        return {"ok": True, "recorded": "Research Lead is on but no agent is: nothing done"}
    out = lead_report(db, tenant_id, pieces, WINDOW_DAYS)
    said = f"week {out['week']}: report saved, top {len(out['top'])} of {out['ideas']} ideas"
    if on["trend_scout"] and on["trend_pull"]:
        said += "; " + _pull(db, tenant_id, out["week"])
    return {"ok": True, "recorded": said[:300]}


# --- the dashboard ------------------------------------------------------------------------

def latest_report(db, tenant_id) -> dict | None:
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{REPORT}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc()).limit(1))
    if r is None:
        return None
    d = r.source_detail or {}
    return {"week": d.get("week"), "top": d.get("top") or [], "text": r.content,
            "at": r.created_at.isoformat() if r.created_at else None}


def board(db, tenant_id) -> dict:
    on = switches(db, tenant_id)
    agents = []
    for a in AGENTS:
        ks = keys(a)
        state = ("on" if on[a["key"]] else "off") if can_switch(a) else "manual"
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]], "state": state,
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"]})
    pulls = []
    for p in PULLS:
        ks = keys(p)
        pulls.append({"key": p["key"], "name": p["name"], "job": p["job"], "on": on[p["key"]],
                      "state": "on" if on[p["key"]] else "off", "can_switch": True,
                      "keys": ks, "keys_missing": [k["name"] for k in ks if not k["set"]],
                      "needs": p["needs"]})
    rep = latest_report(db, tenant_id)
    return {"week": week_label(), "agents": agents, "pulls": pulls, "report": rep,
            "totals": {"on": sum(1 for a in AGENTS if on[a["key"]]),
                       "pulls_on": sum(1 for p in PULLS if on[p["key"]]),
                       "top": len(rep["top"]) if rep else 0},
            "note": "Every switch starts off. Research only reads and scores: nothing is "
                    "launched, posted, sent or spent. The trend pull asks your OK first."}

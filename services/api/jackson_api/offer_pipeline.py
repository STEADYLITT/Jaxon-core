"""ADR-258: put an offer in, the Marketing team markets it.

Steady, Dec 18 2026: "It needs to be where I put the offer in and he markets it for me."
And for any offer: research competitors, trends and ideas first, then market it (ads,
emails, content, UGC videos), and off content: creating, uploading and posting.

One offer runs this pipeline. Every piece is a draft in Preview with its agent's name on
it; nothing here posts, sends, spends or publishes:

    Research -> Marketing: Ads, Email, Landing page, Content
                                                    Content -> Create (posts, UGC script,
                                                               Veo video) -> Publish
    Results (what got posted and approved) -> back to Research next time it runs

- `add()` / `offers()` / `remove()`: the offers Steady types in (name, price, link, who it's
  for, what it is, trading yes/no), kept in memory (`marketing_team:offer:<id>`).
- `run()` drafts every piece once per offer (running again only fills what's missing).
- `pipeline()` is the live view: each node's state from the real rows (queued, draft
  waiting on you, approved, posted), with a link to where each piece is.
- Veo: `veo_budget()` / `veo_check()` are the hard cap (2 videos and $15 a day, whichever
  comes first, Steady's numbers on Dec 18). Videos run 8 to 20 seconds and the dollar cap
  counts each video's whole cost. No video is generated in this ADR: the Veo node says what it
  needs (GEMINI_API_KEY) and waits for his GO.

Copy is built from the offer's own words only: no results, income or win-rate claims.
Trading offers get the risk line and the ad-policy notes.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, datetime
from urllib.parse import quote_plus

from sqlalchemy import func, select

from .copywriting import assemble
from .house_rules import DISCLAIMER
from .marketing_plans import S_FTC_EARN, S_META_FIN, S_TIKTOK_FIN
from .models import Business, ContentItem, MemoryRecord

TAG = "ADR-258"
KEY = "marketing_team:offer:"
RESEARCH = "marketing_team:offer_research:"
PREFIX = "Offer"
MAX_OFFERS = 20
PREVIEW = "#more/pv-h"

# --- Veo (Google) -------------------------------------------------------------------------
# Price from Google's Gemini API pricing page (ai.google.dev/gemini-api/docs/pricing, read
# Dec 18 2026): veo-3.1-generate-preview, $0.40 per second of video with audio at 720p and
# 1080p. 8 seconds = $3.20 a clip.
VEO_MODEL = "veo-3.1-generate-preview"
VEO_USD_PER_SECOND = 0.40
VEO_SECONDS = 8          # one Veo clip; longer videos (up to 20 s) are made from clips
VEO_MAX_SECONDS = 20     # Steady, Dec 18: "wiggle room to make 15-second or 20-second videos"
VEO_DEFAULT_SECONDS = 15  # two 15 s videos = $12 fit the $15 cap; two 20 s = $16 don't
VEO_MAX_PER_DAY = 2      # Steady, Dec 18: "2 videos a day"
VEO_MAX_USD_PER_DAY = 15.0  # Steady, Dec 18: "$15 cap a day for videos"
VEO_KEY = "GEMINI_API_KEY"
VEO_SOURCE = {"title": "Google Gemini API pricing (Veo 3.1)",
              "url": "https://ai.google.dev/gemini-api/docs/pricing"}
VEO_SPENT = "marketing_team:veo_spend:"  # one row per video made, per day (none yet);
# its content is {"seconds": n, "usd": cost}: the whole video's cost, every clip counted


class Refused(ValueError):
    pass


def _txt(s, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def _today(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).date().isoformat()


def veo_clip_usd() -> float:
    return round(VEO_USD_PER_SECOND * VEO_SECONDS, 2)


def veo_usd(seconds: int) -> float:
    """The whole video's cost: every second Google bills, whatever clips make it up."""
    return round(VEO_USD_PER_SECOND * seconds, 2)


def _spent_rows(db, tenant_id, day: str) -> list[MemoryRecord]:
    return db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{VEO_SPENT}{day}",
        MemoryRecord.status == "active")).all()


def _row_usd(r: MemoryRecord) -> float:
    try:
        d = json.loads(r.content or "{}")
    except ValueError:
        d = {}
    usd = d.get("usd") if isinstance(d, dict) else None
    # A row with no cost on it counts as the longest video: the cap never under-counts.
    return float(usd) if isinstance(usd, (int, float)) else veo_usd(VEO_MAX_SECONDS)


def veo_check(db, tenant_id, seconds: int = VEO_DEFAULT_SECONDS,
              now: datetime | None = None) -> dict:
    """The gate any Veo generation has to pass first: a video of `seconds` fits today only
    if it is one of the first 2 and its whole cost keeps the day at $15 or under."""
    b = veo_budget(db, tenant_id, now)
    if not isinstance(seconds, int) or seconds < 1:
        return {"ok": False, "reason": "give the video a length in seconds", **b}
    if seconds > VEO_MAX_SECONDS:
        return {"ok": False, "reason": f"{VEO_MAX_SECONDS} seconds at most", **b}
    cost = veo_usd(seconds)
    if b["made"] >= VEO_MAX_PER_DAY:
        return {"ok": False, "reason": f"{VEO_MAX_PER_DAY} videos already made today",
                "cost_usd": cost, **b}
    if b["spent_usd"] + cost > VEO_MAX_USD_PER_DAY + 1e-9:
        return {"ok": False, "cost_usd": cost, **b,
                "reason": (f"a {seconds}-second video costs ${cost:.2f}; only "
                           f"${b['usd_left']:.2f} of today's ${VEO_MAX_USD_PER_DAY:.0f} "
                           "is left")}
    return {"ok": True, "cost_usd": cost, "reason": None, **b}


def veo_budget(db, tenant_id, now: datetime | None = None) -> dict:
    """Today's Veo room: 2 videos and $15 a day, whichever is hit first. Dollars count the
    whole cost of each video, so a 20-second video uses $8.00 of the $15."""
    day = _today(now)
    rows = _spent_rows(db, tenant_id, day)
    made = len(rows)
    spent = round(sum(_row_usd(r) for r in rows), 2)
    usd_left = round(max(0.0, VEO_MAX_USD_PER_DAY - spent), 2)
    videos_left = max(0, VEO_MAX_PER_DAY - made)
    longest = (min(VEO_MAX_SECONDS, int((usd_left + 1e-9) // VEO_USD_PER_SECOND))
               if videos_left else 0)
    left = videos_left if longest >= VEO_SECONDS else 0
    clip = veo_clip_usd()
    return {"day": day, "made": made, "spent_usd": spent, "usd_left": usd_left,
            "left": left, "longest_seconds_now": longest,
            "clip_usd": clip, "seconds": VEO_SECONDS, "max_seconds": VEO_MAX_SECONDS,
            "usd_per_second": VEO_USD_PER_SECOND, "model": VEO_MODEL,
            "max_per_day": VEO_MAX_PER_DAY, "max_usd_per_day": VEO_MAX_USD_PER_DAY,
            "prices": {f"{n}s": veo_usd(n) for n in (8, 15, 20)},
            "key_set": bool(os.environ.get(VEO_KEY, "").strip()), "key": VEO_KEY,
            "source": VEO_SOURCE,
            "line": (f"{left} of {VEO_MAX_PER_DAY} videos left today, ${usd_left:.2f} of "
                     f"${VEO_MAX_USD_PER_DAY:.0f} left (8 s ${veo_usd(8):.2f}, 15 s "
                     f"${veo_usd(15):.2f}, 20 s ${veo_usd(20):.2f})")}


# --- the offers ---------------------------------------------------------------------------

def _rows(db, tenant_id) -> list[MemoryRecord]:
    return list(db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{KEY}%"),
        MemoryRecord.status == "active").order_by(MemoryRecord.created_at.desc())).all())


def _load(r: MemoryRecord) -> dict | None:
    try:
        d = json.loads(r.content)
    except ValueError:
        return None
    return d if isinstance(d, dict) and d.get("id") else None


def offers(db, tenant_id) -> list[dict]:
    return [d for d in (_load(r) for r in _rows(db, tenant_id)) if d]


def get(db, tenant_id, oid: str) -> dict:
    for d in offers(db, tenant_id):
        if d["id"] == oid:
            return d
    raise LookupError("no such offer")


def add(db, tenant_id, user_id, name: str, price: str = "", link: str = "",
        audience: str = "", what: str = "", trading: bool = False) -> dict:
    name = _txt(name, 120)
    if not name:
        raise Refused("give the offer a name")
    link = _txt(link, 500)
    if link and not re.match(r"^https://[^\s/]+\.[^\s]+$", link):
        raise Refused("the link has to start with https://")
    if len(offers(db, tenant_id)) >= MAX_OFFERS:
        raise Refused(f"{MAX_OFFERS} offers at most; remove one first")
    d = {"id": uuid.uuid4().hex[:12], "name": name, "price": _txt(price, 60),
         "link": link, "audience": _txt(audience, 300), "what": _txt(what, 600),
         "trading": bool(trading), "added": datetime.now(UTC).isoformat()}
    db.add(MemoryRecord(tenant_id=tenant_id, kind="business_fact", epistemic="fact",
                        key=f"{KEY}{d['id']}", impact="low", source_type="owner",
                        created_by_user=user_id, content=json.dumps(d)))
    db.flush()
    return d


def remove(db, tenant_id, oid: str) -> bool:
    """Takes the offer off the list (its drafts stay in Preview)."""
    for r in _rows(db, tenant_id):
        d = _load(r)
        if d and d["id"] == oid:
            r.status = "superseded"
            return True
    return False


# --- the copy (the offer's own words only) ------------------------------------------------

def _who(o: dict) -> str:
    return o["audience"] or "people who need this"


def _what(o: dict) -> str:
    return o["what"] or o["name"]


def _cta(o: dict) -> str:
    return "Get it here:" if o["link"] else "Message me for the link."


def _tail(o: dict) -> str:
    return DISCLAIMER if o["trading"] else ""


def angles(o: dict) -> list[tuple[str, str, str]]:
    """Four angles to test, built only from what Steady typed."""
    name, who, what = o["name"], _who(o), _what(o)
    price = f" {o['price']}." if o["price"] else ""
    return [
        ("who it's for", f"{who[:1].upper()}{who[1:]}: this one's for you.",
         f"{name}: {what}{price}"),
        ("the problem", f"Still stuck on the thing {name} fixes?",
         f"{what} That's what {name} is for.{price}"),
        ("what you get", f"Here's exactly what you get with {name}.",
         f"{what}{price}"),
        ("straight ask", f"If you've been waiting for a sign to start: {name}.",
         f"{what}{price}"),
    ]


def _post(o: dict, angle: tuple[str, str, str], short: bool) -> str:
    _, hook, body = angle
    link = o["link"]
    if short:  # X: the hook, the link, the risk line
        text = f"{hook}\n\n{_cta(o)} {link}".strip()
        return f"{text}\n\n{_tail(o)}" if _tail(o) else text
    return assemble(hook, body, _cta(o), link, _tail(o))


def _ugc(o: dict) -> str:
    a = angles(o)
    return (f"UGC VIDEO SCRIPT ({o['name']}, 20-30 seconds, vertical, one person talking "
            "to the phone)\n\n"
            f"0-3s hook (say it, and put it on screen): {a[1][1]}\n"
            f"3-15s: show it. {_what(o)}\n"
            f"15-25s: who it's for: {_who(o)}.\n"
            f"25-30s: {_cta(o)} {o['link']}\n\n"
            "Film it yourself or with a creator. No results or income promises."
            + (f"\n\nOn screen at the end: {DISCLAIMER}" if o["trading"] else ""))


def _veo_prompt(o: dict) -> str:
    return (f"VEO VIDEO PROMPT ({o['name']}, {VEO_DEFAULT_SECONDS} seconds; {VEO_SECONDS} to "
            f"{VEO_MAX_SECONDS} allowed, "
            f"9:16, {VEO_MODEL})\n\n"
            f"Prompt: A clean, cinematic vertical ad shot for \"{o['name']}\". "
            f"{_what(o)} Show {_who(o)} in a real, everyday setting, natural light, "
            "smooth slow push-in, modern and premium look, no on-screen text, no logos.\n\n"
            f"Cost at Google's list price (${VEO_USD_PER_SECOND:.2f} a second): 8 s "
            f"${veo_usd(8):.2f}, 15 s ${veo_usd(15):.2f}, 20 s ${veo_usd(20):.2f}. Capped "
            f"at {VEO_MAX_PER_DAY} videos and ${VEO_MAX_USD_PER_DAY:.0f} a day, whole cost "
            "counted, whichever hits first.")


def _ad(o: dict) -> str:
    a = angles(o)
    rules = ""
    if o["trading"]:
        rules = ("\n\nBefore any ad runs (trading/finance):\n- " + "\n- ".join(
            s["title"] for s in (S_META_FIN, S_TIKTOK_FIN, S_FTC_EARN)))
    return (f"AD IDEA ({o['name']}, Facebook/Instagram)\n\n"
            f"Headline: {a[2][1]}\n"
            f"Text: {a[0][2]}\n"
            f"Button: Learn more -> {o['link'] or '(add a link to the offer)'}\n"
            f"Show it to: {_who(o)}\n"
            f"Test against: {a[1][1]}\n\n"
            "Nothing runs until you set a budget and say yes." + rules)


def _email(o: dict) -> str:
    _, hook, body = angles(o)[1]
    return (f"Subject: {hook}\n\n"
            "Hi {first_name},\n\n"
            f"{body}\n\n"
            f"It's for {_who(o)}.\n\n"
            f"{_cta(o)} {o['link']}\n\n"
            "Steady\n{postal_address}\n\n"
            + (f"{DISCLAIMER}\n" if o["trading"] else "")
            + "Reply STOP and I won't email you again.")


def _page(o: dict) -> str:
    a = angles(o)
    return (f"LANDING PAGE DRAFT ({o['name']})\n\n"
            f"Headline: {a[2][1]}\n"
            f"Under it: {_what(o)}\n\n"
            f"Who it's for: {_who(o)}\n"
            f"What you get: {_what(o)}\n"
            + (f"Price: {o['price']}\n" if o["price"] else "")
            + f"\nButton: {'Get started' if o['link'] else 'Message me'} -> "
            f"{o['link'] or '(add a link)'}\n"
            + (f"\nFooter: {DISCLAIMER}" if o["trading"] else "")
            + "\n\nThis is copy for the page, not a live page. Nothing is published.")


# --- research -----------------------------------------------------------------------------

def _research(db, tenant_id, o: dict) -> dict:
    """What Jackson can say without scraping: the angles, what's already saved on trends
    and competitors, and the searches to run by hand. Nothing here is a fact about the
    market it didn't read."""
    from . import research_team as RT

    saved = {}
    for name, f in (("trends", RT.trend_scout), ("competitors", RT.competitor_watch)):
        try:
            r = f(db, tenant_id, days=30)
            saved[name] = [{"what": _txt(x.get("what"), 200), "url": x.get("url")}
                           for x in (r.get("items") or [])[:5] if isinstance(x, dict)]
        except Exception:  # noqa: BLE001 - research is a help, never a blocker
            db.rollback()
            saved[name] = []
    q = f"{o['name']} {o['audience']}".strip()
    look = [{"what": "Competitors selling this", "url": "https://www.google.com/search?q="
             + quote_plus(f"{o['name']} alternative")},
            {"what": "What people ask about it", "url": "https://www.reddit.com/search/?q="
             + quote_plus(q)},
            {"what": "Interest over time", "url": "https://trends.google.com/trends/explore"
             "?geo=US&q=" + quote_plus(o["name"])},
            {"what": "Ads others run", "url": "https://www.facebook.com/ads/library/"
             "?active_status=active&ad_type=all&country=US&q=" + quote_plus(o["name"])}]
    return {"at": datetime.now(UTC).isoformat(),
            "angles": [{"angle": a, "hook": h} for a, h, _ in angles(o)],
            "who": _who(o), "saved": saved, "look": look,
            "note": "Angles come from your own words about the offer. Saved trends and "
                    "competitors are what Jackson already had; the links are searches to "
                    "check, not results."}


# --- run ----------------------------------------------------------------------------------

# piece -> (agent key on the Marketing team, node, channel, kind, held note or None)
PIECES = [
    ("ad idea", "ad_launcher", "ads", "facebook", "ad_idea",
     "an ad idea: it runs only with a budget you approve"),
    ("email", "newsletter", "email", "email", "email",
     "an email draft: Jackson never sends it; you send it to people who opted in"),
    ("landing page", "page_writer", "page", "blog", "landing_page",
     "landing page copy: build or update the page with it; nothing is published"),
    ("facebook post", "copywriter", "create", "facebook", "post", None),
    ("instagram post", "copywriter", "create", "instagram", "post", None),
    ("x post", "copywriter", "create", "x", "post", None),
    ("linkedin post", "copywriter", "create", "linkedin", "post", None),
    ("ugc script", "video_maker", "create", "tiktok", "video_brief",
     "a UGC script: film it, then it posts like any video"),
    ("veo video", "veo_video", "create", "tiktok", "video_brief",
     "a Veo prompt: the video is made only with GEMINI_API_KEY set and your GO, inside "
     "the 2-a-day, $15-a-day cap"),
]
PIECE_AGENT = {p[0]: p[1] for p in PIECES}
MOTION = "motion video"  # ADR-261: made by a worker job, not drafted here


def title(o: dict, piece: str) -> str:
    return f"{PREFIX} {o['id']} · {o['name']} · {piece}"[:200]


def _business(db, tenant_id, o: dict):
    want = "Steady Trades University" if o["trading"] else "Steady Ventures"
    b = db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                         func.lower(Business.name) == want.lower()))
    return b or db.scalar(select(Business).where(Business.tenant_id == tenant_id)
                          .order_by(Business.created_at).limit(1))


def _body(o: dict, piece: str) -> str:
    a = angles(o)
    return {"ad idea": lambda: _ad(o), "email": lambda: _email(o),
            "landing page": lambda: _page(o),
            "facebook post": lambda: _post(o, a[0], False),
            "instagram post": lambda: _post(o, a[2], False),
            "x post": lambda: _post(o, a[1], True),
            "linkedin post": lambda: _post(o, a[3], False),
            "ugc script": lambda: _ugc(o), "veo video": lambda: _veo_prompt(o)}[piece]()


def replaced(c: ContentItem) -> bool:
    """A draft Steady had written again: it's kept, but it no longer counts (ADR-262)."""
    return bool((c.review or {}).get("replaced"))


def _rows_of(db, tenant_id, oid: str) -> list[ContentItem]:
    return [c for c in db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id,
        ContentItem.title.like(f"{PREFIX} {oid} %"))).all() if not replaced(c)]


def missing(db, tenant_id, o: dict) -> list[str]:
    """The pieces this offer has no draft of."""
    have = {c.title for c in _rows_of(db, tenant_id, o["id"])}
    return [p[0] for p in PIECES if title(o, p[0]) not in have]


def item(tenant_id, business_id, o: dict, spec: tuple, text: str, note: str,
         template: bool, tag: str, run_id=None) -> ContentItem:
    """One piece as a draft waiting in Preview."""
    piece, _agent, _node, channel, kind, held = spec
    review = {"passed": held is None, "template": template, "team": "marketing",
              "agent": piece, "offer": o["id"], "tag": tag, "note": note}
    if held:
        review["held"] = held
    return ContentItem(tenant_id=tenant_id, business_id=business_id, run_id=run_id,
                       channel=channel, kind=kind, title=title(o, piece), body=text,
                       hashtags=[], assets=[], status="in_review", review=review)


def rewrite(db, tenant_id, oid: str) -> int:
    """ADR-262: set aside the drafts Steady hasn't approved, so they're written again. An
    approved, scheduled or posted one stays, and so does the motion video."""
    o = get(db, tenant_id, oid)
    mine = {title(o, p[0]) for p in PIECES}
    n = 0
    for c in _rows_of(db, tenant_id, oid):
        if c.title in mine and c.status in ("draft", "in_review", "rejected"):
            c.status = "rejected"
            c.review = {**(c.review or {}), "replaced": True,
                        "rejected_why": "written again"}
            n += 1
    db.flush()
    return n


def run(db, tenant_id, user_id, oid: str, templates: bool = True) -> dict:
    """Research, then every draft once. Running again fills only what's missing. With
    `templates` off the drafts are left to Claude (ADR-262)."""
    o = get(db, tenant_id, oid)
    old = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{RESEARCH}{oid}",
        MemoryRecord.status == "active"))
    brief = _research(db, tenant_id, o)
    if old is not None:
        old.status = "superseded"
    db.add(MemoryRecord(tenant_id=tenant_id, kind="tool_result", epistemic="inference",
                        key=f"{RESEARCH}{oid}", impact="low", source_type="run",
                        created_by_user=user_id, content=json.dumps(brief),
                        supersedes_id=old.id if old is not None else None))
    made = missing(db, tenant_id, o) if templates else []
    b = _business(db, tenant_id, o)
    for spec in PIECES:
        if spec[0] in made:
            db.add(item(tenant_id, b.id if b else None, o, spec, _body(o, spec[0]),
                        "Marketing team draft for your offer: nothing goes out until you "
                        "approve it and press Post", template=True, tag=TAG))
    db.flush()
    return {"offer": o, "drafted": len(made), "pieces": made,
            "pipeline": pipeline(db, tenant_id, oid)}


# --- the live view ------------------------------------------------------------------------

STATE_OF = {"draft": "waiting on you", "in_review": "waiting on you",
            "approved": "approved", "scheduled": "approved", "published": "posted",
            "rejected": "rejected"}
RANK = ["queued", "rejected", "waiting on you", "approved", "posted"]


def _node(key, name, agents, items, link=PREVIEW, extra=None) -> dict:
    states = [STATE_OF.get(i.status, "waiting on you") for i in items]
    if not items:
        state = "queued"
    elif "waiting on you" in states:
        state = "waiting on you"
    else:
        state = max(states, key=RANK.index)
    n = {"key": key, "name": name, "agents": agents, "state": state,
         "made": len(items), "posted": states.count("posted"),
         "waiting": states.count("waiting on you"), "link": link if items else None,
         "items": [{"title": i.title.split(" · ")[-1], "state": STATE_OF.get(
             i.status, i.status), "channel": i.channel, "id": str(i.id)} for i in items]}
    if extra:
        n.update(extra)
    return n


def pipeline(db, tenant_id, oid: str) -> dict:
    o = get(db, tenant_id, oid)
    rows = _rows_of(db, tenant_id, oid)
    by = {}
    for i in rows:
        piece = i.title.split(" · ")[-1]
        node = ("create" if piece == MOTION
                else next((p[2] for p in PIECES if p[0] == piece), None))
        by.setdefault(node, []).append(i)
    r = db.scalar(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key == f"{RESEARCH}{oid}",
        MemoryRecord.status == "active"))
    brief = None
    if r is not None:
        try:
            brief = json.loads(r.content)
        except ValueError:
            brief = None
    create = by.get("create", [])
    publish_ready = [i for i in create if i.status in ("approved", "scheduled",
                                                      "published")]
    posted = [i for i in rows if i.status == "published"]
    veo = veo_budget(db, tenant_id)
    nodes = [
        {"key": "research", "name": "Research", "agents": ["offer_researcher"],
         "state": "done" if brief else "queued", "made": 1 if brief else 0,
         "brief": brief, "link": None},
        _node("ads", "Ads", ["ad_launcher", "ad_optimizer"], by.get("ads", [])),
        _node("email", "Email", ["newsletter"], by.get("email", [])),
        _node("page", "Landing page", ["page_writer"], by.get("page", [])),
        _node("create", "Content: create",
              ["copywriter", "video_maker", "veo_video", "motion_maker"], create,
              extra={"veo": veo}),
        {"key": "publish", "name": "Content: publish", "agents": ["social_poster"],
         "state": ("posted" if posted else "waiting on you" if publish_ready
                   else "queued"),
         "made": len(posted), "ready": len(publish_ready), "link": PREVIEW if create
         else None, "line": (f"{len(posted)} posted, {len(publish_ready)} approved and "
                             "ready to post (you press Post in Preview)")},
        {"key": "results", "name": "Results", "agents": ["ad_optimizer"],
         "state": "done" if posted else "queued", "made": len(posted), "link": None,
         "line": (f"{len(posted)} posted so far. Ad numbers show here once an ad has run."
                  if posted else "Nothing posted yet, so no results yet.")},
    ]
    return {"offer": o, "nodes": nodes,
            "flow": ["research", ["ads", "email", "page", "create"], "publish", "results"],
            "waiting_on_you": sum(n.get("waiting", 0) for n in nodes),
            "note": "Every piece is a draft in Preview. Nothing posts, sends, spends or "
                    "publishes until you approve it."}

"""ADR-247: the Marketing team (the Marketing leg), every piece switched off.

Jackson's Marketing leg as nine named agents over the marketing machinery that already
exists (Preview, copywriting, Upload-Post, Resend, fal, ElevenLabs, the ads drafts). It
sells the three offers of Jackson's first goal: Make It Command, Steady Trades University
and the Replay Trainer.

What it does:
- `board()` is the dashboard: each agent, what it does, whether its switch is on, which
  keys it would use (present or missing, never the values), drafts waiting and posts out.
- `plan_week()` is the Marketing Lead: one week of drafts per offer into Preview. Posts
  with an A/B version, a video brief, a DM keyword script, an ad idea and one newsletter.
  Written from fixed templates and the offers' real facts in this file; Claude rewrites any
  of them when Steady presses Improve in Preview (ADR-161). Nothing is ever sent or posted:
  posts wait for Steady's yes and his press of Post, the newsletter is an email draft
  (email is never posted), and briefs, DM scripts and ad ideas are held drafts that can't
  be approved as posts at all.
- `optimizer()` is the Ad Optimizer: it reads real reported ad numbers only (AdCampaign
  rows) and suggests keep / cut / look closer. It never changes a budget or an ad.

Switches (MemoryRecord `marketing_team:switch:<agent>`) are OFF until Steady turns one on.
A switch only decides what runs by itself: the weekly n8n run (`marketing-weekly`, event
`marketing.week`) drafts nothing unless the Marketing Lead is on, and then only the pieces
whose agents are on. The "Draft a sample week" button drafts everything once, on his press.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from sqlalchemy import func, or_, select

from .copywriting import ab_record, assemble
from .house_rules import DISCLAIMER
from .marketing_plans import S_CANSPAM, S_FTC_EARN, S_META_FIN, S_TIKTOK_FIN
from .models import AdCampaign, Business, ContentItem, MemoryRecord

TAG = "ADR-247"
PREFIX = "Marketing team"
EXTRA_PREFIXES = ("Offer",)  # ADR-258: drafts for the offers Steady adds
SWITCH = "marketing_team:switch:"
OPT_OUT = "Reply STOP and I won't email you again."

# --- the offers ---------------------------------------------------------------------------
# Facts only. Links are real pages (checked Dec 18 2026); no prices, results, income or
# win-rate claims anywhere. SU copy uses Steady's own pitch.

SU_PITCH = ("A university built for traders: from nothing to something. Not just some Zoom "
            "one-on-one session: you learn, get graded as if you were a real student, and "
            "earn certificates. Read charts, entries and exits the Steady way.")

OFFERS = [
    {"key": "make-it", "name": "Make It Command", "business": "Steady Ventures",
     "trading": False, "link": "https://www.makeitcommand.com",
     "cta": "See the work and book a call:",
     "what": "Websites, apps and simple AI tools built for local businesses.",
     "facts": ["Steady builds websites, apps and simple AI tools for local businesses",
               "a free call to see what he'd change first",
               "a written scope and price before any work starts"],
     "posts": [
         ("who it's for", "Contractors, salons, shops: is your website still from 2015?",
          "Make It Command builds websites, apps and simple AI tools for local businesses. "
          "A free call first, then a written scope and price before any work starts."),
         ("the problem", "If booking you takes five clicks, people book someone else.",
          "Make It Command fixes the website and the booking for local businesses, and adds "
          "simple AI tools where they save you time. Start with a free call."),
         ("what you get", "A website that books jobs, not one that just sits there.",
          "Make It Command builds the site, the booking and the small AI helpers behind "
          "them for local businesses. You see a written scope and price before anything "
          "starts."),
         ("a quick tip", "Quick check: can a customer book you from their phone in a minute?",
          "If not, that's the first thing Make It Command would fix. Free call, then a "
          "written scope and price before any work starts."),
     ],
     "keyword": "BUILD", "audience": "Local service business owners near Steady (contractors, "
     "salons, shops, clinics); interests: small business, home services",
     "ad_rules": []},
    {"key": "steady-university", "name": "Steady Trades University",
     "business": "Steady Trades University", "trading": True,
     "link": "https://steadytradesuniversity.com/apply?offer=one_on_one",
     "cta": "Book a free 15-minute call:",
     "what": SU_PITCH,
     "facts": ["Classes 1 to 5", "graded quizzes", "practice cards and the Replay Trainer",
               "certificates", "a free 15-minute call"],
     "posts": [
         ("not a Zoom call", "Not just some Zoom one-on-one session. A university for "
          "traders.",
          "Steady Trades University: Classes 1 to 5, graded quizzes, practice cards and "
          "certificates. You learn, you get graded like a real student, the Steady way."),
         ("from nothing to something", "From nothing to something: how Steady teaches "
          "charts.",
          "Five classes, graded quizzes and the Replay Trainer, so you read charts, entries "
          "and exits the Steady way, then earn the certificate."),
         ("graded like a student", "You don't watch videos here. You get graded.",
          "Steady Trades University grades your quizzes like a real school and gives you "
          "practice cards and replay to drill entries and exits. Certificates at the end."),
         ("who it's for", "New to trading and tired of guessing on entries?",
          "Steady Trades University starts from nothing: Classes 1 to 5, graded quizzes, "
          "practice on replay, certificates. Talk to Steady first, free."),
     ],
     "keyword": "CLASS", "audience": "People learning to trade (18+), US; interests: stock "
     "market education, chart reading", "ad_rules": [S_META_FIN, S_TIKTOK_FIN, S_FTC_EARN]},
    {"key": "replay", "name": "Replay Trainer", "business": "Steady Trades University",
     "trading": True, "link": "https://steadytradesuniversity.com",
     "cta": "Try a replay day free:",
     "what": "Practise entries and exits on market replay; scored on execution, not profit.",
     "facts": ["practise entries and exits on market replay",
               "scored on execution, not profit", "free members get one replay day a day"],
     "posts": [
         ("reps, not strategies", "You don't need more strategies. You need reps on the one "
          "you have.",
          "The Replay Trainer at Steady Trades University lets you practise entries and "
          "exits on market replay, scored on execution, not profit."),
         ("practise first", "Practise the entry on replay before you take it with real "
          "money.",
          "Replay the open, pause, make your plan, play it. The Replay Trainer scores how "
          "well you followed it. Free members get one replay day a day."),
         ("exits", "Most mistakes happen in the exit. Drill it on replay.",
          "The Replay Trainer at Steady Trades University: entries and exits on market "
          "replay, scored on execution, not profit."),
         ("paper trading", "Paper trading feels fake. Replay feels like the real tape.",
          "Practise on market replay and get scored on how you followed your plan. One "
          "replay day a day is free for members."),
     ],
     "keyword": "REPLAY", "audience": "People learning to trade (18+), US; interests: day "
     "trading education, trading practice", "ad_rules": [S_META_FIN, S_TIKTOK_FIN, S_FTC_EARN]},
]

# --- the team -----------------------------------------------------------------------------
# keys: env var names only (presence is checked, values are never read out).
# auto: what it does by itself when switched on (None = nothing runs by itself in this ADR).

AGENTS = [
    {"key": "lead", "name": "Marketing Lead", "brain": "AI",
     "job": "Plans each week's drafts for the three offers and runs the team.",
     "auto": "Every Monday (n8n workflow marketing-weekly) drafts the week into Preview, "
             "only the pieces whose agents are on.",
     "keys": [], "needs": ["the n8n workflow marketing-weekly installed and turned on"]},
    {"key": "copywriter", "name": "Copywriter", "brain": "AI",
     "job": "Two posts per offer a week, each with an A and a B version to test. Press "
            "Improve in Preview to have Claude rewrite one.",
     "auto": "Writes the week's posts.", "keys": ["ANTHROPIC_API_KEY"], "needs": []},
    {"key": "video_maker", "name": "Video Maker", "brain": "AI",
     "job": "A 15-second video brief per offer: script, the picture prompt and the voice-over "
            "words. Making the clip costs money, so it stays your press (Make video in "
            "Preview).",
     "auto": "Writes the week's video briefs (no clip is made).",
     "keys": ["FAL_KEY", "ELEVENLABS_API_KEY"], "needs": []},
    {"key": "clip_cutter", "name": "Clip Cutter", "brain": "Automation",
     "job": "Cuts short clips from your long videos.", "auto": None,
     "keys": [], "needs": ["an OpusClip account (not connected)"]},
    {"key": "social_poster", "name": "Social Poster", "brain": "Automation",
     "job": "Posts what you approved, through Upload-Post, when you press Post in Preview.",
     "auto": None, "keys": ["UPLOADPOST_API_KEY", "UPLOADPOST_USER"],
     "needs": ["your press of Post on each approved post (never automatic)"]},
    {"key": "dm_setter", "name": "DM Setter", "brain": "Automation",
     "job": "A comment-keyword DM script per offer (comment BUILD, CLASS or REPLAY, get the "
            "link). You paste it into ManyChat or answer DMs with it.",
     "auto": "Writes the week's DM scripts.", "keys": [],
     "needs": ["ManyChat (not connected) to send them by itself"]},
    {"key": "ad_launcher", "name": "Ad Launcher", "brain": "Automation",
     "job": "One ad idea per offer a week: headline, text and who to show it to. Ads run only "
            "inside a Launch with a budget you approve.",
     "auto": "Writes the week's ad ideas (nothing launches).",
     "keys": ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"],
     "needs": ["Meta Ads keys (missing) and your budget yes before any ad runs"]},
    {"key": "ad_optimizer", "name": "Ad Optimizer", "brain": "AI",
     "job": "Reads real ad results and suggests what to keep or cut. Never changes a budget.",
     "auto": "Shows its suggestions on this board.",
     "keys": ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"], "needs": []},
    {"key": "newsletter", "name": "Newsletter Sender", "brain": "Automation",
     "job": "One weekly email to Steady Trades University's list as a draft. Jackson never "
            "sends it.",
     "auto": "Writes the week's newsletter draft.",
     "keys": ["RESEND_API_KEY", "RESEND_FROM"],
     "needs": ["your mailing address in the email", "you send it yourself"]},
    # ADR-258: the offer pipeline (put an offer in, the team works it)
    {"key": "offer_researcher", "name": "Offer Researcher", "brain": "Rules",
     "job": "Starts every offer you add: who it's for, the angles to test, what Jackson "
            "already saved on trends and competitors, and the searches to check by hand.",
     "auto": None, "keys": [],
     "needs": ["an offer added on the Marketing screen (it runs when you press Market it)"]},
    {"key": "page_writer", "name": "Landing Page Writer", "brain": "Rules",
     "job": "A landing page draft for each offer: headline, who it's for, what they get, "
            "the price and the button. It's a draft in Preview; nothing is published.",
     "auto": None, "keys": [],
     "needs": ["an offer added on the Marketing screen"]},
    {"key": "veo_video", "name": "Veo Video Maker", "brain": "AI",
     "job": "Makes vertical videos with Google Veo 3.1 (top quality) from the "
            "offer's video script, 8 to 20 seconds. Capped at 2 videos and $15 a day "
            "(each video's whole cost counted), whichever comes first.",
     "auto": None, "keys": ["GEMINI_API_KEY"],
     "needs": ["a Gemini API key with billing on (aistudio.google.com) in Railway as "
               "GEMINI_API_KEY", "your GO on each video until you say otherwise"]},
    # ADR-261: HyperFrames (open source), on Jackson's own server
    {"key": "motion_maker", "name": "Motion Video Maker", "brain": "AI",
     "job": "Makes one 15-second vertical motion video for each offer you add: Claude writes "
            "the words, HyperFrames draws it on Jackson's own server. No price per video. It "
            "lands in Preview for you to watch and download; Jackson never posts it.",
     "auto": None, "keys": [],
     "needs": ["an offer added on the Marketing screen"]},
]
BY_KEY = {a["key"]: a for a in AGENTS}
PIECES = {"copywriter": "post", "video_maker": "video", "dm_setter": "dm",
          "ad_launcher": "ad", "newsletter": "newsletter"}
SOURCES = [S_CANSPAM, S_FTC_EARN, S_META_FIN, S_TIKTOK_FIN]

# The Ad Optimizer's rules (Jackson's rules, not a platform's): change them here.
CUT_AFTER_CENTS = 2000  # spent $20 or more with no results -> suggest cutting it


class Refused(ValueError):
    pass


# --- switches -----------------------------------------------------------------------------

def _switch_rows(db, tenant_id) -> dict[str, MemoryRecord]:
    rows = db.scalars(select(MemoryRecord).where(
        MemoryRecord.tenant_id == tenant_id, MemoryRecord.key.like(f"{SWITCH}%"),
        MemoryRecord.status == "active")).all()
    return {r.key.removeprefix(SWITCH): r for r in rows}


def switches(db, tenant_id) -> dict[str, bool]:
    """Every agent's switch; no row = OFF."""
    rows = _switch_rows(db, tenant_id)
    out = {}
    for a in AGENTS:
        r = rows.get(a["key"])
        try:
            out[a["key"]] = bool(r is not None and json.loads(r.content).get("on") is True)
        except (ValueError, AttributeError):
            out[a["key"]] = False
    return out


def can_switch(agent: dict) -> bool:
    return agent["auto"] is not None


def set_switch(db, tenant_id, user_id, key: str, on: bool) -> bool:
    agent = BY_KEY.get(key)
    if agent is None:
        raise Refused(f"no agent '{key[:40]}' on the Marketing team")
    if on and not can_switch(agent):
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


# --- the week -----------------------------------------------------------------------------

def week_label(now: datetime | None = None) -> str:
    y, w, _ = (now or datetime.now(UTC)).isocalendar()
    return f"{y}-W{w:02d}"


def _week_no(label: str) -> int:
    return int(label.split("-W")[1])


def _biz(db, tenant_id, name: str):
    return db.scalar(select(Business).where(Business.tenant_id == tenant_id,
                                            func.lower(Business.name) == name.lower()))


def title(week: str, offer: dict, piece: str) -> str:
    return f"{PREFIX} {week} · {offer['name']} · {piece}"


def _tail(offer: dict) -> str:
    return DISCLAIMER if offer["trading"] else ""


def _posts(offer: dict, week: str) -> list[tuple[str, str, dict]]:
    """Two posts (Facebook and X) for the week, each with an A and a B version."""
    from .reality import PLACEHOLDER

    ps, n = offer["posts"], _week_no(week)
    out = []
    for i, channel in enumerate(("facebook", "x")):
        a = ps[(n * 2 + i) % len(ps)]
        b = ps[(n * 2 + i + 1) % len(ps)]
        post = {"cta": offer["cta"], "a": {}, "b": {}}
        for side, (angle, hook, body) in (("a", a), ("b", b)):
            if channel == "x":  # X takes 280 characters: the hook, the link, the risk line
                text = f"{hook}\n\n{offer['cta']} {offer['link']}"
                text = f"{text}\n\n{_tail(offer)}" if _tail(offer) else text
            else:
                text = assemble(hook, body, offer["cta"], offer["link"], _tail(offer))
            post[side] = {"angle": angle, "hook": hook, "body": body, "text": text}
        words = [offer["name"].split()[0]]
        # the quality checks read the call to action from the last line, so they look at
        # the post without the risk line (which code adds after the link, ADR-160)
        tail = _tail(offer)
        bare = {**post, **{s: {**post[s], "text": post[s]["text"].removesuffix(
            f"\n\n{tail}") if tail else post[s]["text"]} for s in ("a", "b")}}
        ab = ab_record(bare, offer["link"], PLACEHOLDER, words)
        ab["b"]["body"] = post["b"]["text"]  # version B keeps its risk line too
        out.append((channel, post["a"]["text"], ab))
    return out


def _video(offer: dict, week: str) -> str:
    angle, hook, body = offer["posts"][_week_no(week) % len(offer["posts"])]
    say = f"{hook} {body}"
    return (f"VIDEO BRIEF ({offer['name']}, 15 seconds, vertical)\n\n"
            f"0-3s hook on screen: {hook}\n"
            f"3-12s: {body}\n"
            f"12-15s end card: {offer['cta']} {offer['link']}\n\n"
            f"Voice-over words (ElevenLabs): {say}\n\n"
            "Picture prompt (fal): a plain, well-lit screen recording style shot that matches "
            "the words; no money, no profit numbers, no lifestyle flexing, no real people's "
            "faces.\n\n"
            "Making the clip costs money (fal per second, ElevenLabs per character), so it is "
            "your press: Make video in Preview, then watch it before you approve it."
            + (f"\n\n{DISCLAIMER}" if offer["trading"] else ""))


def _dm(offer: dict) -> str:
    return (f"DM SCRIPT ({offer['name']})\n\n"
            f"Add to the end of a post: Comment {offer['keyword']} and I'll send you the "
            "link.\n\n"
            f"When someone comments {offer['keyword']}, send:\n"
            f"Hey, thanks for asking. {offer['what']} {offer['cta']} {offer['link']}\n\n"
            "If they ask anything else, answer it yourself. Don't send it to anyone who "
            "didn't comment the word."
            + (f"\n\n{DISCLAIMER}" if offer["trading"] else ""))


def _ad(offer: dict, week: str) -> str:
    angle, hook, body = offer["posts"][(_week_no(week) + 1) % len(offer["posts"])]
    rules = "".join(f"\n- {s['title']}: {s['url']}" for s in offer["ad_rules"])
    return (f"AD IDEA ({offer['name']}): not an ad yet\n\n"
            f"Headline: {hook}\n"
            f"Text: {body}\n"
            f"Button: {offer['cta'].rstrip(':')}\n"
            f"Link: {offer['link']}\n"
            f"Show it to: {offer['audience']}\n"
            "Daily budget: yours to set. Nothing runs until Meta Ads is connected and you "
            "approve a budget inside a Launch."
            + (f"\n\nRead first:{rules}" if rules else "")
            + (f"\n\n{DISCLAIMER}" if offer["trading"] else ""))


def _newsletter(week: str) -> str:
    su = OFFERS[1]
    rp = OFFERS[2]
    _, hook, body = su["posts"][_week_no(week) % len(su["posts"])]
    _, rhook, rbody = rp["posts"][_week_no(week) % len(rp["posts"])]
    return (f"Subject: {hook}\n\n"
            "Hi {first_name},\n\n"
            f"{SU_PITCH}\n\n"
            f"{body}\n\n"
            f"This week's drill: {rhook} {rbody} {rp['cta']} {rp['link']}\n\n"
            f"Want to talk first? {su['cta']} {su['link']}\n\n"
            "Steady\nSteady Trades University\n{postal_address}\n\n"
            f"{DISCLAIMER}\n{OPT_OUT}")


HELD = {
    "video": "a video brief, not a post: make the clip from it first (Make video in "
             "Preview costs money, so it's your press)",
    "dm": "a DM script: paste it into ManyChat or answer DMs with it yourself",
    "ad": "an ad idea: ads only run inside a Launch with a budget you approve",
}


def plan_week(db, tenant_id, pieces: set[str] | None = None, week: str | None = None) -> dict:
    """The Marketing Lead: one week of drafts per offer into Preview, once per week.
    `pieces` limits it to some kinds (post, video, dm, ad, newsletter); None = all."""
    week = week or week_label()
    want = set(PIECES.values()) if pieces is None else set(pieces)
    have = set(db.scalars(select(ContentItem.title).where(
        ContentItem.tenant_id == tenant_id,
        ContentItem.title.like(f"{PREFIX} {week} %"))).all())
    made, missing = [], []

    def add(b, offer, piece, channel, kind, body, ab=None, held=None, note=""):
        t = title(week, offer, piece)
        if t in have:
            return
        review = {"passed": held is None, "template": True, "team": "marketing",
                  "agent": piece, "note": note or "Marketing team draft: nothing goes out "
                  "until you approve it and press Post"}
        if held:
            review["held"] = held
        db.add(ContentItem(tenant_id=tenant_id, business_id=b.id, channel=channel, kind=kind,
                           title=t, body=body, hashtags=[], assets=[], status="in_review",
                           review=review, ab=ab))
        have.add(t)
        made.append(t)

    for offer in OFFERS:
        b = _biz(db, tenant_id, offer["business"])
        if b is None:
            missing.append(offer["business"])
            continue
        if "post" in want:
            for channel, text, ab in _posts(offer, week):
                add(b, offer, f"{channel} post", channel, "post", text, ab=ab)
        if "video" in want:
            add(b, offer, "video brief", "tiktok", "video_brief", _video(offer, week),
                held=HELD["video"])
        if "dm" in want:
            add(b, offer, "DM script", "instagram", "dm", _dm(offer), held=HELD["dm"])
        if "ad" in want:
            add(b, offer, "ad idea", "facebook", "ad_idea", _ad(offer, week),
                held=HELD["ad"])
        if "newsletter" in want and offer["key"] == "steady-university":
            add(b, offer, "newsletter", "email", "email", _newsletter(week),
                note="Newsletter draft: Jackson never sends email. Fill in your mailing "
                     "address, then send it yourself to people who opted in.")
    if made:
        db.flush()
    return {"week": week, "drafted": len(made), "titles": made,
            "missing_businesses": sorted(set(missing))}


def weekly(db, tenant_id) -> dict:
    """The automatic run (n8n event marketing.week): nothing unless the Lead is on."""
    on = switches(db, tenant_id)
    if not on["lead"]:
        return {"ok": True, "recorded": "Marketing Lead is switched off: nothing drafted"}
    pieces = {p for agent, p in PIECES.items() if on.get(agent)}
    if not pieces:
        return {"ok": True, "recorded": "Marketing Lead is on but no agent is: nothing "
                                        "drafted"}
    out = plan_week(db, tenant_id, pieces)
    return {"ok": True, "recorded": f"week {out['week']}: {out['drafted']} drafts in Preview"
            + (f" (no business named {', '.join(out['missing_businesses'])})"
               if out["missing_businesses"] else "")}


# --- the Ad Optimizer ---------------------------------------------------------------------

def optimizer(db, tenant_id) -> list[dict]:
    """Suggestions from real reported ad numbers only. Empty = no ad has reported yet."""
    names = {o["business"] for o in OFFERS}
    ids = [b.id for b in db.scalars(select(Business).where(
        Business.tenant_id == tenant_id, Business.name.in_(names))).all()]
    if not ids:
        return []
    rows = db.scalars(select(AdCampaign).where(
        AdCampaign.tenant_id == tenant_id, AdCampaign.business_id.in_(ids),
        AdCampaign.spend_cents_reported.is_not(None))).all()
    out = []
    for c in rows:
        spend, res = c.spend_cents_reported or 0, c.results or 0
        name = f"{c.platform} ad {str(c.id)[:8]}"
        if res == 0 and spend >= CUT_AFTER_CENTS:
            out.append({"ad": name, "say": "cut", "line": f"{name}: ${spend / 100:,.2f} "
                        "spent, no results reported. Suggest pausing it (your yes)."})
        elif res == 0:
            out.append({"ad": name, "say": "wait", "line": f"{name}: ${spend / 100:,.2f} "
                        "spent, no results yet. Too early to call."})
        else:
            out.append({"ad": name, "say": "keep", "line": f"{name}: {res} results for "
                        f"${spend / 100:,.2f} (${spend / res / 100:,.2f} each)."})
    keeps = [r for r in out if r["say"] == "keep"]
    if len(keeps) >= 2:  # name the cheapest, from the numbers above
        best = min(keeps, key=lambda r: float(r["line"].rsplit("$", 1)[1].split(" ")[0]
                                              .replace(",", "")))
        best["line"] += " Cheapest per result: the one to give more budget to, if you say so."
    return out


# --- the dashboard ------------------------------------------------------------------------

def board(db, tenant_id) -> dict:
    on = switches(db, tenant_id)
    items = db.scalars(select(ContentItem).where(
        ContentItem.tenant_id == tenant_id, or_(*(ContentItem.title.like(f"{p} %")
                                                 for p in (PREFIX, *EXTRA_PREFIXES))))).all()
    waiting, approved, posted = {}, 0, 0
    for c in items:
        agent = (c.review or {}).get("agent")
        if c.status in ("draft", "in_review"):
            waiting[agent] = waiting.get(agent, 0) + 1
        elif c.status in ("approved", "scheduled"):
            approved += 1
        elif c.status == "published":
            posted += 1
    by_piece = {"copywriter": ["facebook post", "x post"], "video_maker": ["video brief"],
                "dm_setter": ["DM script"], "ad_launcher": ["ad idea"],
                "newsletter": ["newsletter", "email"],
                "page_writer": ["landing page"], "veo_video": ["veo video"],
                "motion_maker": ["motion video"]}
    by_piece["copywriter"] += ["instagram post", "linkedin post"]  # ADR-258 offer drafts
    by_piece["video_maker"] += ["ugc script"]
    agents = []
    for a in AGENTS:
        ks = keys(a)
        state = ("on" if on[a["key"]] else "off") if can_switch(a) else "manual"
        agents.append({
            "key": a["key"], "name": a["name"], "brain": a["brain"], "job": a["job"],
            "auto": a["auto"], "on": on[a["key"]], "state": state,
            "can_switch": can_switch(a), "keys": ks,
            "keys_missing": [k["name"] for k in ks if not k["set"]], "needs": a["needs"],
            "waiting": sum(waiting.get(p, 0) for p in by_piece.get(a["key"], [])),
        })
    suggestions = optimizer(db, tenant_id) if on["ad_optimizer"] else []
    return {"week": week_label(), "agents": agents,
            "offers": [{"key": o["key"], "name": o["name"], "link": o["link"]}
                       for o in OFFERS],
            "totals": {"waiting": sum(waiting.values()), "approved": approved,
                       "posted": posted, "on": sum(1 for v in on.values() if v)},
            "optimizer": suggestions,
            "note": "Every switch starts off. A switch only decides what runs by itself each "
                    "week; nothing is posted, sent or spent without your yes.",
            "sources": SOURCES}

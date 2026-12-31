"""What Steady just said to Jarvis, in plain rules (ADR-262). Pure functions: no database,
no model, no network, so every spoken move works even when the thinking model is off.

`understand()` turns one sentence into one move:
  hush | sleep | back | rundown | film | open | launch | agents | browsers | go | halt |
  remember | file | start | drop | do (something to get done) | ask (a question for the model)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Place:
    """A group, as the rules see it."""
    key: str
    name: str
    kind: str  # work | company
    words: tuple[str, ...] = ()


# The kinds of work every board starts with. Companies come from the workspace's own
# businesses, never from this file (the repo is public).
WORK_PLACES = (
    Place("builds", "Builds", "work", (
        "build", "builds", "site", "website", "page", "feature", "fix", "bot", "lesson",
        "course", "code", "design")),
    Place("apps", "Apps", "work", ("app", "apps", "dashboard", "login", "admin", "signup")),
    Place("conversations", "Conversations", "work", (
        "plan", "agreement", "contract", "research", "decide", "meeting", "price", "pricing",
        "question", "conversation", "conversations", "call")),
    Place("marketing", "Marketing", "work", (
        "marketing", "campaign", "campaigns", "ad", "ads", "post", "posts", "posting", "reel",
        "reels", "video", "videos", "social", "instagram", "tiktok", "facebook", "youtube",
        "lead", "leads", "email", "emails", "promote", "caption", "captions")),
)
# When a sentence fits two kinds, the more telling one wins: "a post about the new app".
WORK_ORDER = ("marketing", "apps", "conversations", "builds")

_LEAD = re.compile(r"^(?:(?:hey|ok|okay|alright|all right|so|yo|um|uh|well|and|now) )*"
                   r"(?:jarvis |jackson )?(?:(?:can|could|would|will) you |please |go ahead and |"
                   r"let'?s |now |just )*")
_DO = re.compile(
    r"^(?:(?:i (?:want|need) (?:you )?to|we (?:need|have) to|you (?:need|have) to|go|"
    r"have (?:him|her|them|someone)|make sure (?:to|we|you)) )*"
    r"(?:build|make|create|write|draft|design|send|email|call|text|post|publish|schedule|fix|"
    r"change|add|remove|delete|update|finish|redo|set up|hook up|turn on|turn off|launch|"
    r"research|look into|look up|find|plan|order|buy|pay|book|record|edit|get|start building|"
    r"put|move the|work on|run)\b")
_QUESTION = re.compile(r"^(?:who|what|whats|when|where|why|how|which|is|are|was|were|do|does|did|"
                       r"am|should|have we|has|any|tell me|give me|show me how|explain)\b")


_ALL = r"(?:the |your |my |all |all the |jackson's )?(?:four |4 )?(?:browsers|windows)"
_BROWSE = r"(?:start|go) browsing"


def clean(text: str) -> str:
    s = re.sub(r"[’`]", "'", (text or "").lower())
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _strip(text: str) -> str:
    return _LEAD.sub("", clean(text), count=1).strip()


def _has(text: str, phrase: str) -> bool:
    p = clean(phrase)
    return bool(p) and re.search(rf"(?<![a-z0-9]){re.escape(p)}(?:'s)?(?![a-z0-9])", text) \
        is not None


def named(text: str, places) -> Place | None:
    """The place a sentence names outright. The longest name wins, so "Make It Command" is
    never read as something shorter that sits inside it."""
    s = clean(text)
    hits = [(len(clean(p.name)), p) for p in places if _has(s, p.name)]
    return max(hits, key=lambda h: h[0])[1] if hits else None


def sort_into(text: str, places, here: str | None = None) -> tuple[str | None, str | None]:
    """(work group key, company group key) for an ask. None where the words don't say; the
    group Steady is standing in fills its own side."""
    s = clean(text)
    companies = [p for p in places if p.kind == "company"]
    works = {p.key: p for p in places if p.kind == "work"}
    co = named(s, companies)
    if co is None:
        by_word = [(len(w), p) for p in companies for w in p.words if _has(s, w)]
        co = max(by_word, key=lambda h: h[0])[1] if by_word else None
    rest = s.replace(clean(co.name), " ") if co else s  # a company called "... Ads" isn't an ad
    order = [k for k in WORK_ORDER if k in works] + [k for k in works if k not in WORK_ORDER]
    work = next((k for k in order if any(_has(rest, w) for w in works[k].words)), None)
    at = next((p for p in places if p.key == here), None)
    if at is not None:
        if at.kind == "work" and work is None:
            work = at.key
        if at.kind == "company" and co is None:
            co = at
    return work, (co.key if co else None)


@dataclass
class Move:
    kind: str
    key: str | None = None      # a group
    on: bool | None = None      # film view
    text: str | None = None     # what to remember / do / ask
    extra: dict = field(default_factory=dict)


def understand(text: str, places, here: str | None = None, filing: bool = False) -> Move:
    """One sentence -> one move. `filing`: Jarvis just asked which group an ask goes in."""
    s = _strip(text)
    if not s:
        return Move("ask", text=text.strip())
    if re.fullmatch(r"(?:stop|be quiet|quiet|shut up|hush|stop talking|enough|pause)", s):
        return Move("hush")
    if re.fullmatch(r"(?:stop listening|mic off|turn off the mic|that's all|thats all|goodbye|"
                    r"bye|good night|never ?mind)", s):
        return Move("sleep")
    if re.fullmatch(r"(?:go |take me )?(?:back|home|go home|(?:the )?main (?:screen|board)|"
                    r"close (?:it|that|this))", s):
        return Move("back")
    if re.fullmatch(r"wake up(?: jarvis)?|(?:play|show(?: me)?|run) (?:the |your )?"
                    r"(?:opening|intro)(?: again)?", s):
        return Move("wake")
    if re.fullmatch(r"good (?:morning|afternoon|evening)", s) or re.search(
            r"\b(?:rundown|run down|catch me up|start my day|what did i miss|morning brief)\b", s):
        return Move("rundown")
    if re.fullmatch(r"(?:hide (?:the |all )?names|film(?:ing)?(?: view| mode)?(?: on)?)", s):
        return Move("film", on=True)
    if re.fullmatch(r"(?:show (?:the |all )?names|(?:film|filming)(?: view| mode)? off)", s):
        return Move("film", on=False)
    m = re.match(r"^(?:remember|note|don't forget|dont forget)(?: that| this)?[ :,]+(.+)$", s)
    if m:
        raw = re.sub(r"(?i)^.*?\b(?:remember|note|don['’]?t forget)\b(?: that| this)?[\s:,]+", "",
                     text.strip(), count=1)
        return Move("remember", text=raw)
    m = re.fullmatch(rf"(?:go|roll|{_BROWSE}|(?:start|open|run|fire up|launch) {_ALL})"
                     r"(?: and record| (?:with|without) recording)?", s)
    if m:
        rec = False if "without" in s else True if "record" in s else None
        return Move("go", on=rec)
    if re.fullmatch(rf"(?:stop|close|shut|kill|end)(?: down)? (?:{_ALL}|recording|"
                    r"the recording|filming)|cut|that's a wrap|thats a wrap", s):
        return Move("halt")
    if re.fullmatch(rf"(?:show(?: me)?|open up|go to|pull up|bring up|check)? ?{_ALL}"
                    r"(?: screen| page)?", s):
        return Move("browsers")
    if re.fullmatch(r"(?:start|do|run|kick off) (?:it|that|that one|this one)|start(?: it)? now|"
                    r"go ahead", s):
        return Move("start")
    if re.fullmatch(r"(?:drop|forget|cancel|scratch|delete) (?:it|that|that one|this one)", s):
        return Move("drop")
    if re.search(r"\b(?:going out|lined up|launch screen|launch board|queued up)\b", s) and \
            len(s.split()) <= 12:
        p = named(s, [x for x in places if x.kind == "company"])
        return Move("launch", key=p.key if p else None)
    m = re.match(r"^(?:open(?: up)?|show(?: me)?|go (?:in ?to|to|in)|take me (?:in ?to|to)|"
                 r"pull up|click (?:in ?to|on)|bring up|switch to|jump to)\b ?(.*)$", s)
    said = re.sub(r"\b(?:the|my|our|all|group|page|board|section|tab|stuff)\b", " ",
                  m.group(1) if m else s)
    said = re.sub(r"\s+", " ", said).strip()
    if re.fullmatch(r"(?:marketing )?agents|jackson's (?:marketing )?agents", said):
        return Move("agents")
    only = next((p for p in places if said == clean(p.name) or said == p.key), None)
    if only is not None:
        return Move("file" if filing and not m else "open", key=only.key)
    if filing and len(s.split()) <= 6:
        p = named(s, places)
        if p is not None:
            return Move("file", key=p.key)
    if m:
        p = named(said, places)
        if p is not None and len(said.split()) <= len(clean(p.name).split()) + 2:
            return Move("open", key=p.key)
    if _DO.match(s) and not _QUESTION.match(s):
        return Move("do", text=text.strip())
    return Move("ask", text=text.strip())


def scrub(text: str | None, names) -> str | None:
    """Filming view: real names, emails and phone numbers never reach the screen or voice."""
    if not text:
        return text
    out = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "an email address", str(text))
    out = re.sub(r"(?:\+?1[\s.-])?\(?\b\d{3}\)?[\s.-]\s?\d{3}[\s.-]\d{4}\b",
                 "a phone number", out)
    pairs = [(m, n.get("say") or "a client") for n in names or [] for m in n.get("match") or []
             if str(m).strip()]
    for m, say in sorted(pairs, key=lambda x: -len(x[0])):  # full names before first names
        out = re.sub(rf"(?<!\w){re.escape(m)}(?:['’]s)?(?!\w)", say, out, flags=re.IGNORECASE)
    return out

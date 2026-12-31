"""ADR-263: what may be spent by voice. Steady's private phrase (kept as a salted hash) and
his daily and total limits. With no phrase or no limits, nothing that spends can start."""

from __future__ import annotations

import hashlib
import hmac
import math
import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .jarvis_words import clean
from .models import AdCampaign, JarvisSpend, Launch

MAX_TRIES = 3
LOCK = timedelta(minutes=15)
FORGOT_LOCK = timedelta(hours=24)  # a phrase replaced without the old one waits a day
# How much of a day's budget a platform may really spend. Google: up to twice on a busy day.
DAY_FACTOR = {"google": 2}
_GO = ("ok", "okay", "yes", "yep", "yeah", "go", "ahead", "send", "launch", "it", "them", "do",
       "jarvis", "jackson", "and", "please", "alright", "all", "right", "let's", "lets", "now",
       "that", "that's", "thats", "good", "everything")
_SAID_YES = {"ok", "okay", "yes", "yep", "yeah", "go", "send", "launch"}


def after_okay(heard: str) -> tuple[bool, str]:
    """(did he say okay, the words that are left). "Okay, blue river" -> (True, "blue river").
    Anything left over that isn't the phrase means it was not a plain okay."""
    w = clean(heard).split()
    yes = False
    while w and w[0] in _GO:
        yes = yes or w[0] in _SAID_YES
        w.pop(0)
    while w and w[-1] in _GO:
        yes = yes or w[-1] in _SAID_YES
        w.pop()
    return yes, " ".join(w)


def bad_phrase(phrase: str) -> str | None:
    p = clean(phrase)
    if after_okay(phrase)[1] != p:
        return "don't start or end it with a word like okay, go or send"
    if len(p.split()) < 2 or len(p) < 8:
        return "use at least two words"
    if len(p.split()) > 6:
        return "keep it to six words or fewer"
    if re.search(r"\d", p):
        return "use words, not numbers: numbers are heard differently each time"
    if re.search(r"\b(?:hold|stop|cancel|wait|ads?|posts?|emails?)\b", p):
        return "leave out words Jarvis acts on, like hold, stop or ads"
    return None


def _hash(phrase: str, salt: str) -> str:
    return hashlib.scrypt(clean(phrase).encode(), salt=bytes.fromhex(salt), n=2**14, r=8,
                          p=1, dklen=32).hex()


def row(db: Session, tenant_id, lock: bool = False) -> JarvisSpend | None:
    q = select(JarvisSpend).where(JarvisSpend.tenant_id == tenant_id)
    return db.scalar(q.with_for_update().execution_options(populate_existing=True)
                     if lock else q)


def same(s: JarvisSpend | None, phrase: str) -> bool:
    return bool(s and s.phrase_hash and phrase) and hmac.compare_digest(
        _hash(phrase, s.phrase_salt), s.phrase_hash)


def holds_phrase(s: JarvisSpend | None, text: str) -> bool:
    """Is the phrase somewhere in a short sentence? Used so it is never saved in a chat."""
    w = clean(text).split()
    if not s or not s.phrase_words or not s.phrase_words <= len(w) <= 16:
        return False
    n = s.phrase_words
    return any(same(s, " ".join(w[i:i + n])) for i in range(len(w) - n + 1))


def locked(s: JarvisSpend | None) -> str | None:
    if s and s.locked_until and s.locked_until > datetime.now(UTC):
        m = math.ceil((s.locked_until - datetime.now(UTC)).total_seconds() / 60)
        return f"{m} minute{'s' if m > 1 else ''}" if m < 90 else f"{math.ceil(m / 60)} hours"
    return None


def check(db: Session, tenant_id, phrase: str) -> str | None:
    """None when the phrase is right, else what to say. Three wrong tries lock spending."""
    s = row(db, tenant_id, lock=True)
    wait = locked(s)
    if wait:
        return f"Spending is locked for another {wait}."
    if same(s, phrase):
        s.tries, s.locked_until = 0, None
        return None
    s.tries += 1
    if s.tries >= MAX_TRIES:
        s.tries, s.locked_until = 0, datetime.now(UTC) + LOCK
        return "That's three wrong tries, so spending is locked for 15 minutes."
    return "That wasn't your phrase."


def set_phrase(s: JarvisSpend, phrase: str, old: str | None) -> bool:
    """Save a new phrase. Without the old one, spending waits 24 hours, so somebody at the
    screen can't replace it and spend. Returns whether it waits."""
    waits = bool(s.phrase_hash) and not same(s, old or "")
    s.phrase_salt = secrets.token_hex(16)
    s.phrase_hash, s.phrase_words = _hash(phrase, s.phrase_salt), len(clean(phrase).split())
    s.tries = 0
    if waits:
        s.locked_until = datetime.now(UTC) + FORGOT_LOCK
    return waits


def days_left(la: Launch) -> int:
    return max(1, math.ceil((la.ends_at - datetime.now(UTC)).total_seconds() / 86400))


def most(c: AdCampaign, la: Launch, left_cents: int) -> tuple[int, int]:
    """(most in one day, most in all) an ad can spend from now until its Launch ends."""
    day = c.daily_budget_cents * DAY_FACTOR.get(c.platform, 1)
    return min(day, left_cents), min(day * days_left(la), left_cents)


def committed(db: Session, tenant_id) -> tuple[int, int]:
    """(what the ads running now can spend in a day, everything spent or still spendable)."""
    from .launches import metrics

    day = total = 0
    left: dict = {}
    for c in db.scalars(select(AdCampaign).where(AdCampaign.tenant_id == tenant_id,
                                                 AdCampaign.status != "mock")):
        total += c.spend_cents_reported or 0
        la = db.get(Launch, c.launch_id) if c.launch_id and c.status == "active" else None
        if la is None or la.ends_at is None or la.ends_at <= datetime.now(UTC):
            continue
        if la.id not in left:
            left[la.id] = metrics(db, la)["budget_left_cents"]
        d, t = most(c, la, left[la.id])
        day, total, left[la.id] = day + d, total + t, left[la.id] - t
    return day, total


def money(cents: int) -> str:
    return f"${cents // 100:,}" if cents % 100 == 0 else f"${cents / 100:,.2f}"


def over(db: Session, tenant_id, day_cents: int, max_cents: int) -> str | None:
    """Why this much more spending is past Steady's limits, or None."""
    s = row(db, tenant_id)
    if s is None or not s.phrase_hash or not s.day_cents:
        return "Set your spending limits and private phrase in Settings first."
    day, total = committed(db, tenant_id)
    if day + day_cents > s.day_cents:
        return (f"That could spend {money(day + day_cents)} in a day, and your daily limit is "
                f"{money(s.day_cents)}.")
    if total + max_cents > s.total_cents:
        return (f"That could take ads to {money(total + max_cents)} in all, and your total "
                f"limit is {money(s.total_cents)}.")
    return None


def view(db: Session, tenant_id) -> dict:
    s = row(db, tenant_id)
    day, total = committed(db, tenant_id)
    return {"day_cents": s.day_cents if s else 0, "total_cents": s.total_cents if s else 0,
            "phrase_set": bool(s and s.phrase_hash), "locked_for": locked(s),
            "running_day_cents": day, "committed_cents": total}

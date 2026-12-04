"""Stronger post drafts with an A/B variant (ADR-147).

Every post Jackson drafts for Steady Trades University (Track A) and the Track B test is
built from four parts, two versions each:
  hook  the first line, under 90 characters: a specific person, problem or detail from the
        facts. It's what shows before "see more".
  body  one useful thing (a tip, what's inside, who it's for), from the facts only.
  cta   one action in plain words, the same for both versions.
  link  the REAL checkout link, added here by code. The model never writes a link; if there
        is no real link yet, the marked PLACEHOLDER goes in and the post can't go out.
Version A and version B use different angles (for example "a quick tip" vs "the problem
it solves"), so Steady can post either one and the results say which worked.

`checks()` is a rule-only quality list (no model cost) that the card shows in plain words.
"""

from __future__ import annotations

import re

HOOK_MAX = 90
POST_MAX = 600  # the text before the link; short posts read better on every channel

POST_SCHEMA = {
    "type": "object",
    "properties": {"posts": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "cta": {"type": "string"},
            "a": {"type": "object", "properties": {
                "angle": {"type": "string"}, "hook": {"type": "string"},
                "body": {"type": "string"}},
                "required": ["angle", "hook", "body"], "additionalProperties": False},
            "b": {"type": "object", "properties": {
                "angle": {"type": "string"}, "hook": {"type": "string"},
                "body": {"type": "string"}},
                "required": ["angle", "hook", "body"], "additionalProperties": False},
        },
        "required": ["cta", "a", "b"], "additionalProperties": False}}},
    "required": ["posts"],
    "additionalProperties": False,
}

RULES = f"""You write short social posts that sell one offer. Use ONLY the facts given.
Never invent numbers, results, income, reviews, testimonials, ratings, scarcity, deadlines
or features. No "guaranteed", "best", "#1". No links: the real link is added after your text.
Each post has two versions, A and B, with DIFFERENT angles (for example: a quick useful tip;
the problem it solves; who it is for; what is inside). For each version:
- hook: the first line, under {HOOK_MAX} characters. Specific: name the person, the problem
  or a concrete detail from the facts. No clickbait, no questions that can't be answered.
- body: 1 to 3 short sentences: one useful thing, then the offer in plain words (say the
  price if it is given).
- angle: 2 to 5 words naming the angle.
cta: one short call to action that both versions share, telling the reader exactly what to
do (for example "Get the guide here:"). It is followed directly by the link.
Plain, warm, direct. No hype, no get-rich language, no fake urgency, no income, profit or
win-rate claims. No hashtags, no emojis, at most one exclamation mark."""

CTA_VERBS = ("get", "join", "grab", "start", "learn", "book", "download", "enrol", "enroll",
             "sign up", "buy", "see", "try", "watch", "read", "claim", "shop", "order")
GENERIC_HOOKS = ("check this out", "big news", "you won't believe", "attention",
                 "exciting news", "hey everyone")


def _clip(s, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def assemble(hook: str, body: str, cta: str, link: str, tail: str = "") -> str:
    """hook / body / cta + link, in that order; the link is from code. ADR-160: `tail` (the
    risk line for trading education) goes after the link, also from code."""
    out = f"{hook}\n\n{body}\n\n{cta} {link}".strip()
    return f"{out}\n\n{tail}" if tail else out


def version(raw: dict | None) -> dict | None:
    if not isinstance(raw, dict):
        return None
    hook, body = _clip(raw.get("hook"), HOOK_MAX + 40), _clip(raw.get("body"), POST_MAX)
    if not hook or not body:
        return None
    return {"angle": _clip(raw.get("angle"), 60) or "another angle", "hook": hook,
            "body": body}


def posts(raw: list, link: str, tail: str = "") -> list[dict]:
    """Model output -> [{"a": {...,"text"}, "b": {...,"text"} | None, "cta"}]."""
    out = []
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict):
            continue
        a, b = version(p.get("a")), version(p.get("b"))
        cta = _clip(p.get("cta"), 80) or "Get it here:"
        if a is None:
            a, b = b, None
        if a is None:
            continue
        for v in (a, b):
            if v:
                v["text"] = assemble(v["hook"], v["body"], cta, link, tail)
        out.append({"a": a, "b": b, "cta": cta})
    return out


def checks(text: str, link: str, placeholder: str, offer_words: list[str] | None = None,
           price: float | None = None) -> list[dict]:
    """Rule-only quality list for one version: [{key, ok, words}]."""
    from .connectors.claims import check_claims

    t = text or ""
    first = t.split("\n", 1)[0].strip()
    low = t.lower()
    cta_line = t.rsplit("\n", 1)[-1].lower()
    out = []
    hook_ok = 0 < len(first) <= HOOK_MAX and not any(g in first.lower() for g in GENERIC_HOOKS)
    out.append({"key": "hook", "ok": hook_ok,
                "words": f"Hook: the first line is {len(first)} characters"
                         + ("" if hook_ok else f" (keep it under {HOOK_MAX} and specific)")})
    words = [w.lower() for w in (offer_words or []) if w]
    offer_ok = (any(w in low for w in words) if words else True) and (
        price is None or f"{price:g}" in t.replace(",", ""))
    out.append({"key": "offer", "ok": offer_ok,
                "words": "Offer: says what it is" + (f" and the price (${price:g})"
                                                     if price is not None else "")
                if offer_ok else "Offer: doesn't say clearly what it is"
                + (" or the price" if price is not None else "")})
    cta_ok = any(re.search(rf"\b{v}\b", cta_line) for v in CTA_VERBS)
    out.append({"key": "cta", "ok": cta_ok,
                "words": "Call to action: one clear step before the link" if cta_ok
                else "Call to action: no clear step before the link"})
    real = bool(link) and link != placeholder and link in t
    out.append({"key": "link", "ok": real,
                "words": "Checkout link: the real link" if real else
                "Checkout link: PLACEHOLDER until you say where people buy"})
    from .house_rules import DISCLAIMER

    body_len = len(t.replace(link or "", "").replace(DISCLAIMER, ""))
    out.append({"key": "length", "ok": body_len <= POST_MAX + 200,
                "words": f"Length: {body_len} characters"})
    bad = check_claims(t)
    out.append({"key": "claims", "ok": not bad,
                "words": "Claims: none that need proof" if not bad
                else "Claims: " + "; ".join(bad)[:160]})
    return out


def ab_record(post: dict, link: str, placeholder: str, offer_words=None, price=None) -> dict:
    """The content_items.ab value for one post (A is the body; B is kept here)."""
    a, b = post["a"], post.get("b")
    rec = {"chosen": "A", "cta": post.get("cta"),
           "a": {"angle": a["angle"], "hook": a["hook"],
                 "checks": checks(a["text"], link, placeholder, offer_words, price)},
           "b": None}
    if b:
        rec["b"] = {"angle": b["angle"], "hook": b["hook"], "body": b["text"],
                    "checks": checks(b["text"], link, placeholder, offer_words, price)}
    return rec


def swap(ab: dict, body: str) -> tuple[str, dict]:
    """Use the other version: returns (new body, new ab). The old text is kept as the other
    version, so swapping back gives exactly the old words."""
    b = (ab or {}).get("b")
    if not b or not b.get("body"):
        raise ValueError("this draft has no second version")
    a = ab["a"]
    new = {**ab, "chosen": "B" if ab.get("chosen", "A") == "A" else "A",
           "a": {k: b[k] for k in ("angle", "hook", "checks") if k in b},
           "b": {**{k: a[k] for k in ("angle", "hook", "checks") if k in a}, "body": body}}
    return b["body"], new


def relink(ab: dict | None, old: str, new: str, placeholder: str) -> dict | None:
    """A real checkout link replaced the PLACEHOLDER: put it in the other version too and
    redo both versions' link check."""
    if not ab:
        return ab
    out = {**ab}
    if out.get("b") and out["b"].get("body"):
        out["b"] = {**out["b"], "body": out["b"]["body"].replace(old, new)}
    for side in ("a", "b"):
        if out.get(side) and out[side].get("checks"):
            out[side] = {**out[side], "checks": [
                {**c, "ok": True, "words": "Checkout link: the real link"}
                if c["key"] == "link" and new and new != placeholder else c
                for c in out[side]["checks"]]}
    return out


def plain(ab: dict | None) -> str:
    """One line for an approval card."""
    if not ab or not ab.get("b"):
        return "One version (no B variant)."
    return (f"A/B: version A ({ab['a']['angle']}) is the text above; version B "
            f"({ab['b']['angle']}) is saved with the draft. Press \"Use B\" on the post to "
            "swap before posting.")

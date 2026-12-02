"""Links as people type them (ADR-129): "see https://x.com/a, and ..." means
https://x.com/a. Trailing sentence punctuation is never part of a link."""

import re

URL_RE = re.compile(r"https?://[^\s<>\"']+")
TRAILING = ".,;:!?)]}>'\""


def clean(url: str) -> str:
    u = str(url or "").strip()
    while u and u[-1] in TRAILING:
        if u[-1] == ")" and u.count("(") > u.count(")") - 1:
            break  # a balanced ")" belongs to the link (wikipedia-style)
        u = u[:-1]
    return u


def find(text: str) -> list[str]:
    return list(dict.fromkeys(c for c in (clean(u) for u in URL_RE.findall(text or "")) if c))


def clean_all(urls) -> list[str]:
    return list(dict.fromkeys(c for c in (clean(u) for u in urls or []) if c))

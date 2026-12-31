"""What Jackson's browsers may open, press and show. Pure functions, so every rule is tested."""

from __future__ import annotations

import re
from urllib.parse import urlparse

# A press on anything that reads like one of these is refused, whoever asked for it.
_NEVER = re.compile(
    r"\b(?:buy|pay|purchase|order|checkout|check out|subscribe|upgrade|donate|bid|send|reply|post|"
    r"publish|share|tweet|submit|confirm|approve|accept|agree|allow|authorize|grant|delete|remove|"
    r"discard|cancel|archive|unsubscribe|save|apply|activate|enable|disable|turn on|turn off|"
    r"launch|start campaign|create|add to|invite|follow|connect|disconnect|log ?in|log ?out|"
    r"sign ?in|sign ?up|sign ?out|register|continue with|transfer|withdraw|deposit|call|message|"
    r"comment|like|upload|import|install|download|run|deploy|merge|reset|change|edit|update)\b",
    re.I)
# A plain link to another page on the list only reads, so fewer words stop it.
_NEVER_LINK = re.compile(
    r"\b(?:buy|pay|checkout|check out|purchase|send|submit|confirm|approve|accept|agree|allow|"
    r"authorize|delete|remove|unsubscribe|cancel|activate|disconnect|log ?in|log ?out|sign ?in|"
    r"sign ?up|sign ?out|register|continue with|transfer|withdraw|deposit|install|download)\b",
    re.I)
_SEARCH = re.compile(r"\b(?:search|find|filter|look up|query)\b", re.I)


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().rstrip(".")


def on_list(url: str, sites: list[str]) -> bool:
    """Is this page on a site Steady marked safe on camera? https only, and a listed site covers
    its own subdomains and nothing that only looks like it."""
    u = urlparse(url)
    h = host(url)
    return u.scheme == "https" and bool(h) and any(
        h == s or h.endswith("." + s) for s in (x.lower().strip(".") for x in sites) if s)


def may_open(url: str, sites: list[str]) -> bool:
    return url == "about:blank" or on_list(url, sites)


def may_press(label: str, kind: str = "") -> str | None:
    """None if Jackson may press it, else why not."""
    text = re.sub(r"\s+", " ", label or "").strip()
    if not text:
        return "it has no name, so I can't tell what it does"
    if kind == "submit" and not _SEARCH.search(text):
        return "it sends a form"
    if (_NEVER_LINK if kind == "link" else _NEVER).search(text):
        return "it could send, spend or change something"
    return None


def may_type(kind: str, label: str) -> str | None:
    """Only a search box."""
    if kind == "search" or _SEARCH.search(label or ""):
        return None
    return "Jackson only types into search boxes"

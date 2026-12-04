"""Firecrawl (ADR-137): read a web page as clean text, or search the web and read the top
results. Read-only. Needs FIRECRAWL_API_KEY; without it every call answers MOCK, saying so,
and returns no invented content.

Caps (ESTIMATE, Firecrawl bills in credits): about 1 credit per page read, about 1 credit
per search result. Jackson reserves FIRECRAWL_CENTS_PER_CALL (default 2 cents) from the
run's budget for each call, stops at FIRECRAWL_DAILY_CALLS calls a day (default 100), reads
at most MAX_RESULTS search results and MAX_CHARS characters per page.
"""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime

import httpx

from ..worker_errors import NonRetryableError

BASE = "https://api.firecrawl.dev/v1"
MAX_RESULTS = 5
MAX_CHARS = 20_000

_lock = threading.Lock()
_day: dict = {"date": None, "calls": 0}


def configured() -> bool:
    return bool(os.environ.get("FIRECRAWL_API_KEY", "").strip())


def cents_per_call() -> int:
    try:
        return max(1, int(os.environ.get("FIRECRAWL_CENTS_PER_CALL", "2")))
    except ValueError:
        return 2


def daily_limit() -> int:
    try:
        return max(1, int(os.environ.get("FIRECRAWL_DAILY_CALLS", "100")))
    except ValueError:
        return 100


def _count_call() -> None:
    """A second guard on top of the budget: at most FIRECRAWL_DAILY_CALLS calls a day
    (per worker process)."""
    today = datetime.now(UTC).date().isoformat()
    with _lock:
        if _day["date"] != today:
            _day.update(date=today, calls=0)
        if _day["calls"] >= daily_limit():
            raise NonRetryableError(f"Firecrawl's daily cap is reached ({daily_limit()} calls "
                                    "today, FIRECRAWL_DAILY_CALLS): try again tomorrow")
        _day["calls"] += 1


def words(status: int, body: str = "") -> str:
    if status in (401, 403):
        return (f"Firecrawl refused FIRECRAWL_API_KEY (HTTP {status}): create a key at "
                "firecrawl.dev/app/api-keys and replace it in Railway")
    if status == 402:
        return ("Firecrawl says the account is out of credits (HTTP 402): add credits at "
                "firecrawl.dev")
    if status == 429:
        return "Firecrawl is rate-limiting (HTTP 429): Jackson will try again later"
    return f"Firecrawl answered HTTP {status}: {body[:200]}"


def _check(r: httpx.Response) -> None:
    """ADR-148: rate limits and server errors are retried later; other refusals stop."""
    if r.status_code == 429 or r.status_code >= 500:
        raise RuntimeError(words(r.status_code, r.text))
    if r.status_code >= 400:
        raise NonRetryableError(words(r.status_code, r.text))


class Firecrawl:
    def __init__(self, key: str, client: httpx.Client | None = None):
        self.key = key
        self.client = client or httpx.Client(timeout=45.0)

    def _post(self, path: str, body: dict) -> dict:
        r = self.client.post(f"{BASE}{path}", json=body,
                             headers={"Authorization": f"Bearer {self.key}"})
        _check(r)
        try:
            return r.json()
        except ValueError:
            raise NonRetryableError("Firecrawl sent something that isn't JSON") from None

    def credits(self) -> dict:
        r = self.client.get(f"{BASE}/team/credit-usage",
                            headers={"Authorization": f"Bearer {self.key}"})
        _check(r)
        return (r.json() or {}).get("data") or {}

    def scrape(self, url: str) -> dict:
        b = self._post("/scrape", {"url": url, "formats": ["markdown"],
                                   "onlyMainContent": True})
        d = b.get("data") or {}
        md = d.get("markdown") or ""
        meta = d.get("metadata") or {}
        return {"url": meta.get("sourceURL") or url, "title": meta.get("title"),
                "status": meta.get("statusCode"), "text": md[:MAX_CHARS],
                "truncated": len(md) > MAX_CHARS}

    def search(self, query: str, limit: int = MAX_RESULTS) -> list[dict]:
        b = self._post("/search", {"query": query, "limit": min(limit, MAX_RESULTS),
                                   "scrapeOptions": {"formats": ["markdown"],
                                                     "onlyMainContent": True}})
        out = []
        for d in (b.get("data") or [])[:MAX_RESULTS]:
            md = d.get("markdown") or d.get("description") or ""
            out.append({"url": d.get("url"), "title": d.get("title"),
                        "text": md[:MAX_CHARS // MAX_RESULTS]})
        return out


def run(url: str | None, query: str | None, client: httpx.Client | None = None) -> dict:
    """One capped, read-only call. MOCK (no content) when FIRECRAWL_API_KEY isn't set."""
    if not configured():
        return {"mode": "mock", "connector": "firecrawl", "results": [],
                "note": "MOCK: FIRECRAWL_API_KEY isn't set in Railway, so nothing was read. "
                        "No content is made up."}
    _count_call()
    fc = Firecrawl(os.environ["FIRECRAWL_API_KEY"].strip(), client=client)
    if url:
        return {"mode": "live", "connector": "firecrawl", "results": [fc.scrape(url)],
                "estimate_cents": cents_per_call()}
    return {"mode": "live", "connector": "firecrawl", "query": query,
            "results": fc.search(query or ""), "estimate_cents": cents_per_call()}

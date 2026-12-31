"""Instantly: start and pause an email campaign Steady built there (ADR-264).

Instantly API v2 (developer.instantly.ai, read 2026-12-31), `Authorization: Bearer <key>`:
- GET  /api/v2/campaigns?limit=&search=&starting_after=    -> {items: [...]}
- GET  /api/v2/campaigns/{id}
- GET  /api/v2/campaigns/analytics?id=                      -> [{leads_count, ...}]
- POST /api/v2/campaigns/{id}/activate                      start, or resume
- POST /api/v2/campaigns/{id}/pause
status: 0 draft, 1 active, 2 paused, 3 completed, 4 running subsequences, negative = trouble.

Jackson never writes the emails or the lead list here: Steady (or his export) puts them in
Instantly. `seen()` is a fingerprint of the words, the senders, the daily limit and how many
people are in it, so an okay is only good for exactly what was read back.
"""

import hashlib
import json
import os
import re

import httpx

from ..worker_errors import NonRetryableError

API = "https://api.instantly.ai/api/v2"
STATUS = {0: "draft", 1: "active", 2: "paused", 3: "completed", 4: "running subsequences"}


def configured() -> bool:
    return bool(os.environ.get("INSTANTLY_API_KEY"))


def _new_client() -> httpx.Client:
    return httpx.Client(timeout=15)


def _check(r: httpx.Response, what: str):
    if r.status_code == 429 or r.status_code >= 500:
        r.raise_for_status()
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400:
        msg = body.get("message") if isinstance(body, dict) else None
        raise NonRetryableError(f"Instantly refused the {what}: {str(msg or r.status_code)[:200]}")
    return body


def _plain(html: str | None) -> str:
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", html or "")
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"<[^>]+>", "", t)).strip()


def words(c: dict) -> list[dict]:
    """Every email in the campaign, in order: subject and plain body, all versions."""
    return [{"subject": v.get("subject") or "", "body": _plain(v.get("body"))}
            for s in c.get("sequences") or [] for step in s.get("steps") or []
            for v in step.get("variants") or [] if not v.get("v_disabled")]


def seen(c: dict, people: int) -> str:
    raw = json.dumps([words(c), sorted(c.get("email_list") or []),
                      sorted(c.get("email_tag_list") or []), c.get("daily_limit"), people],
                     sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


class Instantly:
    def __init__(self, key: str | None = None, client: httpx.Client | None = None):
        self._h = {"Authorization": f"Bearer {key or os.environ['INSTANTLY_API_KEY']}"}
        self._client = client or _new_client()

    def _get(self, path: str, what: str, **params):
        return _check(self._client.get(f"{API}{path}", headers=self._h, params=params), what)

    def list(self) -> list[dict]:
        """Campaigns that haven't been started (drafts and paused ones)."""
        out, after = [], None
        for _ in range(5):
            b = self._get("/campaigns", "campaign list", limit=100,
                          **({"starting_after": after} if after else {}))
            out += b.get("items") or []
            after = b.get("next_starting_after")
            if not after:
                break
        return [{"id": c["id"], "name": c.get("name") or "", "status": STATUS.get(
            c.get("status"), "stopped")} for c in out if c.get("status") in (0, 2)]

    def look(self, cid: str) -> dict:
        """One campaign as it is right now, with how many people are in it."""
        c = self._get(f"/campaigns/{cid}", "campaign")
        rows = self._get("/campaigns/analytics", "campaign numbers", id=cid)
        row = rows[0] if isinstance(rows, list) and rows else {}
        people = int(row.get("leads_count") or 0)
        return {"id": c["id"], "name": c.get("name") or "", "status": c.get("status"),
                "words": words(c), "people": people, "senders": len(c.get("email_list") or []),
                "daily_limit": c.get("daily_limit"), "seen": seen(c, people)}

    def start(self, cid: str) -> dict:
        return _check(self._client.post(f"{API}/campaigns/{cid}/activate", headers=self._h),
                      "start")

    def pause(self, cid: str) -> dict:
        return _check(self._client.post(f"{API}/campaigns/{cid}/pause", headers=self._h),
                      "pause")


def backend() -> Instantly:
    if not configured():
        raise NonRetryableError("Instantly isn't connected: add INSTANTLY_API_KEY in Railway")
    return Instantly()

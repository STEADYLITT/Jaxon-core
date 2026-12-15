"""n8n (ADR-239): Jackson's hands. n8n watches apps Jackson has no connector for (Facebook
lead forms, Google Sheets, Gmail, simple web forms) and posts what it sees to Jackson's
n8n hook. Jackson stays the brain: it installs workflows from its own templates, always
INACTIVE, and only the owner turns one on. Nothing installed here messages a person.

Needs N8N_BASE_URL (the n8n service's https address) and N8N_API_KEY (made in n8n:
Settings > n8n API). Without them every call refuses and says what to set; nothing is
pretended.
"""

from __future__ import annotations

import os

import httpx

from ..worker_errors import NonRetryableError

TIMEOUT = 20


def base_url() -> str:
    return os.environ.get("N8N_BASE_URL", "").strip().rstrip("/")


def configured() -> bool:
    return bool(base_url() and os.environ.get("N8N_API_KEY", "").strip())


def words(status: int, body: str = "") -> str:
    if status in (401, 403):
        return (f"n8n refused N8N_API_KEY (HTTP {status}): in n8n open Settings > n8n API, "
                "create a key with the scopes in docs/N8N.md and replace it in Railway")
    if status == 404:
        return ("n8n answered 404: check N8N_BASE_URL is the n8n service's own address "
                "(no /api/v1 on the end)")
    if status == 429:
        return "n8n is rate-limiting (HTTP 429): try again in a minute"
    return f"n8n answered HTTP {status}: {body[:200]}"


def _check(r: httpx.Response) -> dict:
    if r.status_code == 429 or r.status_code >= 500:
        raise RuntimeError(words(r.status_code, r.text))
    if r.status_code >= 400:
        raise NonRetryableError(words(r.status_code, r.text))
    try:
        return r.json() if r.content else {}
    except ValueError:
        raise RuntimeError("n8n sent back something that isn't JSON") from None


class N8n:
    """The few n8n public-API calls Jackson needs. Nothing here runs a workflow."""

    def __init__(self, base: str | None = None, key: str | None = None,
                 client: httpx.Client | None = None):
        self.base = (base or base_url()).rstrip("/")
        self.key = (key or os.environ.get("N8N_API_KEY", "")).strip()
        if not (self.base and self.key):
            raise NonRetryableError("n8n isn't connected: set N8N_BASE_URL and N8N_API_KEY "
                                    "in Railway (see docs/N8N.md)")
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def _req(self, method: str, path: str, **kw) -> dict:
        try:
            r = self.client.request(method, f"{self.base}/api/v1{path}",
                                    headers={"X-N8N-API-KEY": self.key,
                                             "Accept": "application/json"}, **kw)
        except httpx.HTTPError as e:
            raise RuntimeError(f"can't reach n8n at {self.base}: {type(e).__name__}") from None
        return _check(r)

    def workflows(self, limit: int = 100) -> list[dict]:
        return self._req("GET", "/workflows", params={"limit": limit}).get("data") or []

    def workflow(self, wid: str) -> dict:
        return self._req("GET", f"/workflows/{wid}")

    def create_workflow(self, wf: dict) -> dict:
        """Create a workflow. n8n creates every workflow switched off; Jackson never asks
        it to activate one here (that is turn_on, owner only)."""
        body = {k: wf[k] for k in ("name", "nodes", "connections", "settings") if k in wf}
        body.setdefault("settings", {})
        return self._req("POST", "/workflows", json=body)

    def turn_on(self, wid: str) -> dict:
        return self._req("POST", f"/workflows/{wid}/activate")

    def turn_off(self, wid: str) -> dict:
        return self._req("POST", f"/workflows/{wid}/deactivate")

    def create_header_credential(self, name: str, header: str, value: str) -> dict:
        """The 'Jackson' credential every template uses to call Jackson's hook. n8n keeps
        it encrypted; the API never returns the value."""
        return self._req("POST", "/credentials", json={
            "name": name, "type": "httpHeaderAuth", "data": {"name": header, "value": value}})

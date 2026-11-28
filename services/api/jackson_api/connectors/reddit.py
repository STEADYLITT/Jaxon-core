"""Reddit (ADR-065): read a community's rules, post as Steady's own connected account, and
read back how the post did. A "script" app on Steady's own Reddit account:
REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USERNAME, REDDIT_PASSWORD.

Jackson never creates accounts and never posts from any account but this one."""

import os
import re

import httpx

from ..worker_errors import NonRetryableError

AUTH = "https://www.reddit.com/api/v1/access_token"
API = "https://oauth.reddit.com"
VARS = ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME", "REDDIT_PASSWORD")


def _new_client() -> httpx.Client:
    return httpx.Client(timeout=20)


def configured() -> bool:
    return all(os.environ.get(v) for v in VARS)


def sub_name(s: str) -> str:
    n = re.sub(r"^(/?r/)", "", str(s or "").strip(), flags=re.I)
    if not re.fullmatch(r"[A-Za-z0-9_]{2,21}", n):
        raise NonRetryableError(f"'{s}' isn't a subreddit name")
    return n


def _check(r: httpx.Response, what: str):
    if r.status_code == 429 or r.status_code >= 500:
        r.raise_for_status()  # the worker retries with backoff
    if r.status_code >= 400:
        raise NonRetryableError(f"Reddit {what} failed: HTTP {r.status_code}")
    return r.json() if r.content else {}


class Reddit:
    def __init__(self, client_id: str, secret: str, username: str, password: str,
                 client: httpx.Client | None = None):
        self._client = client or _new_client()
        self.username = username
        self._ua = f"jackson-os/1.0 (by u/{username})"
        tok = _check(self._client.post(AUTH, auth=(client_id, secret), headers={
            "User-Agent": self._ua}, data={"grant_type": "password", "username": username,
                                           "password": password}), "sign-in")
        if not tok.get("access_token"):
            raise NonRetryableError("Reddit sign-in failed: check the app id/secret and the "
                                    "account's username/password (2FA accounts can't use a "
                                    "script app)")
        self._h = {"Authorization": f"bearer {tok['access_token']}", "User-Agent": self._ua}

    def me(self) -> dict:
        return _check(self._client.get(f"{API}/api/v1/me", headers=self._h), "account")

    def about(self, sub: str) -> dict:
        return (_check(self._client.get(f"{API}/r/{sub_name(sub)}/about", headers=self._h),
                       "community lookup").get("data") or {})

    def rules(self, sub: str) -> list[dict]:
        r = _check(self._client.get(f"{API}/r/{sub_name(sub)}/about/rules", headers=self._h),
                   "rules")
        return [{"name": str(x.get("short_name") or ""),
                 "text": str(x.get("description") or "")[:1500],
                 "applies_to": x.get("kind")} for x in r.get("rules") or []]

    def submit(self, sub: str, title: str, text: str) -> dict:
        r = _check(self._client.post(f"{API}/api/submit", headers=self._h, data={
            "sr": sub_name(sub), "kind": "self", "title": title[:300], "text": text[:40000],
            "api_type": "json", "sendreplies": "true"}), "post")
        j = r.get("json") or {}
        if j.get("errors"):
            raise NonRetryableError("Reddit refused the post: " + "; ".join(
                " ".join(str(p) for p in e) for e in j["errors"])[:400])
        d = j.get("data") or {}
        return {"id": d.get("name") or d.get("id"), "url": d.get("url")}

    def info(self, fullname: str) -> dict | None:
        r = _check(self._client.get(f"{API}/api/info", headers=self._h,
                                    params={"id": fullname}), "post lookup")
        kids = (r.get("data") or {}).get("children") or []
        if not kids:
            return None
        d = kids[0].get("data") or {}
        return {"score": d.get("score"), "comments": d.get("num_comments"),
                "upvote_ratio": d.get("upvote_ratio"),
                "removed": bool(d.get("removed_by_category")),
                "url": f"https://www.reddit.com{d['permalink']}" if d.get("permalink") else None}


def reddit() -> Reddit:
    if not configured():
        raise NonRetryableError("Reddit isn't connected: set " + ", ".join(VARS) + " in Railway")
    return Reddit(*(os.environ[v] for v in VARS))

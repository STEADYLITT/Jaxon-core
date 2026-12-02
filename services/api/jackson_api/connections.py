"""Connections: is each outside service LIVE, MOCK or in ERROR, and a "Test" that makes
one real, harmless call (ADR-038).

- Values of keys are never returned, logged or stored: only variable NAMES, and whether
  each is set. Any provider message is scrubbed of every configured secret before it is
  shown.
- A test result is kept in the audit log (who ran it, when, ok or not, short summary).
- Tests do nothing that costs money or reaches anyone but the owner:
    Claude      GET /v1/models (free)
    Shopify     token + read the shop's name/plan (read-only)
    Upload-Post GET /api/uploadposts/me (account + plan)
    Resend      one email to the signed-in owner's own address
    fal.ai      GET /v1/account/billing?expand=credits (balance)
    Whop        GET /api/v1/accounts/me (the account behind the key)
    ElevenLabs  GET /v1/user/subscription (plan and characters left)
    Apify       GET /v2/users/me (account and plan)
    Discord     GET /guilds/{id}?with_counts=true (the server, read-only)
    Telegram    getMe + getChat (the bot and the group, read-only)
    Netlify     GET /api/v1/user (the account behind the token)
    BatchData   no free endpoint: checks the token and price are set (no call, no charge)
    Meta ads    GET act_{id}?fields=name,account_status,currency,amount_spent
    TikTok ads  GET advertiser/info/ (the advertiser account)
    GitHub      GET /user (who the token is)
    YouTube     GET /youtube/v3/videos?part=id (1 quota unit)
    Twitch      app token + GET /helix/games/top?first=1
    Amazon      LWA token + GET /sellers/v1/marketplaceParticipations
    eBay        app token + one Browse search (limit 1)
    Clip payouts GET the CLIP_PAYOUTS_SOURCE feed (reads it; records nothing)
    Creator earnings GET the CREATOR_EARNINGS_SOURCE feed (reads it; records nothing)
    Followers   reads today's follower counts (YouTube 1 quota unit; records nothing)
    Twilio      GET the account and its phone numbers (sends nothing)
"""

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

SECRET_VARS = ("ANTHROPIC_API_KEY", "SHOPIFY_CLIENT_SECRET", "SHOPIFY_ADMIN_API_TOKEN",
               "UPLOADPOST_API_KEY", "RESEND_API_KEY", "RESEND_WEBHOOK_SECRET", "FAL_KEY",
               "CLERK_SECRET_KEY", "WHOP_API_KEY", "WHOP_WEBHOOK_SECRET",
               "ELEVENLABS_API_KEY", "APIFY_TOKEN",
               "DISCORD_BOT_TOKEN", "TELEGRAM_BOT_TOKEN",
               "NETLIFY_AUTH_TOKEN", "BATCHDATA_API_TOKEN", "TELEGRAM_WEBHOOK_SECRET",
               "META_ACCESS_TOKEN", "TIKTOK_ACCESS_TOKEN",
               "GITHUB_APP_TOKEN", "YOUTUBE_API_KEY", "TWITCH_CLIENT_SECRET",
               "AMAZON_SP_CLIENT_SECRET", "AMAZON_SP_REFRESH_TOKEN", "EBAY_CLIENT_SECRET",
               "CLIP_PAYOUTS_TOKEN",
               "CREATOR_EARNINGS_TOKEN", "TIKTOK_DISPLAY_TOKEN",
               "TWILIO_AUTH_TOKEN")


def _new_client() -> httpx.Client:
    return httpx.Client(timeout=20)


# Anything that looks like a credential is masked on the Connections page, even when it
# isn't one of the configured secrets (e.g. a key pasted into a non-secret variable).
_TOKEN_RE = re.compile(
    r"eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]*"   # JWTs
    r"|\b(?:sk|pk|rk|whsec|xox[abp]|ghp|gho|github_pat|shpat|shpss|AC|SK)[_\-][A-Za-z0-9_\-]{8,}"
    r"|\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{28,}\b")


_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                      r"[0-9a-fA-F]{12}")


def mask(text: str) -> str:
    """Show only the first 4 characters of anything that looks like a key or token.
    UUIDs (ids, not secrets) are left as they are."""
    ids: list[str] = []

    def keep(m):
        ids.append(m.group(0))
        return f"\x00{len(ids) - 1}\x00"
    out = _TOKEN_RE.sub(lambda m: m.group(0)[:4] + "…(hidden)", _UUID_RE.sub(keep, str(text)))
    return re.sub(r"\x00(\d+)\x00", lambda m: ids[int(m.group(1))], out)


def looks_like_secret(v: str | None) -> bool:
    return bool(v) and mask(v) != v


def mask_all(x):
    """Scrub configured secrets and mask anything key-like, through dicts and lists."""
    if isinstance(x, str):
        return mask(scrub(x))
    if isinstance(x, dict):
        return {k: mask_all(v) for k, v in x.items()}
    if isinstance(x, list):
        return [mask_all(v) for v in x]
    return x


# Where each service sends its events (Steady pastes these into Whop / Resend / Twilio).
WEBHOOKS = {
    "whop_loop": ("/webhooks/whop/{t}", "Whop → Developer → Webhooks: add this URL "
                  "(payment.succeeded, membership.activated), then copy its signing secret "
                  "into WHOP_WEBHOOK_SECRET"),
    "whop": ("/webhooks/whop/{t}", "Whop → Developer → Webhooks: add this URL, then copy its "
                                   "signing secret into WHOP_WEBHOOK_SECRET"),
    "email": ("/webhooks/resend/{t}", "Resend → Webhooks: add this URL (email.bounced, "
                                      "email.complained), then copy its signing secret into "
                                      "RESEND_WEBHOOK_SECRET"),
    "sms": ("/webhooks/twilio/{t}", "Twilio → Phone Numbers → your number → Messaging: "
                                    "'A message comes in' = this URL, HTTP POST"),
    "telegram": ("/webhooks/telegram/{t}", "set automatically by the auto-invite Setup "
                                           "button (uses TELEGRAM_WEBHOOK_SECRET)"),
}


def webhook(cid: str, tenant_id) -> dict | None:
    w = WEBHOOKS.get(cid)
    if w is None:
        return None
    base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    return {"url": f"{base}{w[0].format(t=tenant_id)}" if base.startswith("https://") else None,
            "path": w[0].format(t=tenant_id), "where": w[1],
            "note": None if base.startswith("https://") else "set PUBLIC_BASE_URL to the app's "
                                                             "https address for a full URL"}


def scrub(text: str) -> str:
    out = str(text)
    for name in SECRET_VARS:
        raw = os.environ.get(name) or ""
        # also the trimmed and escaped forms: a pasted key with a stray newline shows up
        # in error messages without it, or as "\n"
        for v in {raw, raw.strip(), raw.strip().strip("\"'").strip(), repr(raw)[1:-1]}:
            if v and len(v) >= 6:
                out = out.replace(v, "•••")
    return out[:500]


class TestFailed(Exception):
    pass


def _json(r: httpx.Response) -> dict:
    try:
        body = r.json()
        return body if isinstance(body, dict) else {"data": body}
    except ValueError:
        return {}


def _msg(body: dict, r: httpx.Response) -> str:
    err = body.get("error")
    if isinstance(err, dict):
        err = err.get("message")
    return str(err or body.get("message") or body.get("detail") or f"HTTP {r.status_code}")


# --- The real, harmless test calls -------------------------------------------------------------

def test_models(ctx: dict) -> dict:
    """Uses the worker's own settings (cleaned key, base URL check), so a pass here means
    Jaxon's brain can reach Claude. A failure names the real cause, never the key."""
    from .models_ai.anthropic_provider import base_url, clean_key, config_report

    cfg = config_report()
    root = base_url() or "https://api.anthropic.com"
    try:
        with _new_client() as c:
            r = c.get(f"{root}/v1/models", params={"limit": 20}, headers={
                "x-api-key": clean_key(os.environ["ANTHROPIC_API_KEY"]),
                "anthropic-version": "2023-06-01"})
    except httpx.HTTPError as e:
        raise TestFailed(f"Can't reach {cfg['base_url_host']}: {type(e).__name__}: {e} "
                         f"[{cfg}]") from None
    body = _json(r)
    if r.status_code != 200:
        raise TestFailed(f"Anthropic refused the key: {_msg(body, r)} [{cfg}]")
    ids = [m.get("id") for m in body.get("data", []) if isinstance(m, dict)]
    return {"models_available": len(ids), "examples": ids[:3], **cfg}


def test_shopify(ctx: dict) -> dict:
    from .connectors.shopify import ClientCredentials, ShopifyAdmin

    domain = os.environ["SHOPIFY_STORE_DOMAIN"].strip().lower()
    token = os.environ.get("SHOPIFY_ADMIN_API_TOKEN")
    with _new_client() as c:
        auth = token or ClientCredentials(domain, os.environ["SHOPIFY_CLIENT_ID"],
                                          os.environ["SHOPIFY_CLIENT_SECRET"], client=c)
        try:
            body = ShopifyAdmin(domain, auth, client=c)._gql(
                "{ shop { name myshopifyDomain plan { displayName } } }", {})
        except Exception as e:  # noqa: BLE001 - shown (scrubbed) to the owner
            raise TestFailed(str(e)) from None
    if body.get("errors"):
        raise TestFailed(f"Shopify: {body['errors']}")
    shop = (body.get("data") or {}).get("shop") or {}
    return {"store": shop.get("myshopifyDomain"), "name": shop.get("name"),
            "plan": (shop.get("plan") or {}).get("displayName"),
            "access": "drafts only until a Launch approval covers publishing"}


def test_uploadpost(ctx: dict) -> dict:
    with _new_client() as c:
        r = c.get("https://api.upload-post.com/api/uploadposts/me",
                  headers={"Authorization": f"Apikey {os.environ['UPLOADPOST_API_KEY']}"})
    body = _json(r)
    if r.status_code != 200 or body.get("success") is False:
        raise TestFailed(f"Upload-Post refused the key: {_msg(body, r)}")
    user = os.environ.get("UPLOADPOST_USER", "")
    out = {"plan": body.get("plan"), "account_email": body.get("email"),
           "posting_profile": mask(user)}
    if looks_like_secret(user):  # a key pasted into the profile-name variable
        out["warning"] = ("UPLOADPOST_USER looks like a key: it should be your Upload-Post "
                          "profile (user) name, not an API key. Replace it in Railway.")
    return out


def resend_reason(r) -> str:
    try:
        j = r.json() or {}
        return str(j.get("message") or j.get("name") or r.text[:120])
    except ValueError:
        return r.text[:120]


def resend_send_only(r) -> bool:
    """Resend answers 401 `restricted_api_key` when a valid key only has Sending access."""
    if r.status_code != 401:
        return False
    try:
        return (r.json() or {}).get("name") == "restricted_api_key"
    except ValueError:
        return False


def check_resend_readonly() -> dict:
    """Is RESEND_API_KEY accepted and RESEND_FROM a real address? Reads only, sends nothing."""
    from .live_tiles import RESEND

    frm = os.environ.get("RESEND_FROM", "").strip()
    if "@" not in frm:
        raise TestFailed("RESEND_FROM is not an email address (e.g. Jackson <hi@yourdomain>)")
    with _new_client() as c:
        r = c.get(RESEND, params={"limit": 1}, headers={
            "Authorization": f"Bearer {os.environ['RESEND_API_KEY'].strip()}"})
    if resend_send_only(r):  # a valid "Sending access" key: it can send, not list emails
        return {"key_accepted": True, "key_kind": "sending only", "from_set": True,
                "sent": False, "note": "read-only check: nothing was sent"}
    if r.status_code in (401, 403):
        raise TestFailed(f"Resend rejected RESEND_API_KEY (HTTP {r.status_code}: "
                         f"{resend_reason(r)}): replace it in Railway")
    if r.status_code >= 400:
        raise TestFailed(f"Resend answered HTTP {r.status_code}")
    return {"key_accepted": True, "from_set": True, "sent": False,
            "note": "read-only check: nothing was sent"}


def test_resend(ctx: dict) -> dict:
    from .connectors.email import ResendSender

    to = ctx.get("owner_email")
    if not to:  # the watchdog (no person): a read-only key check, nothing is sent
        return check_resend_readonly()
    r = ResendSender(os.environ["RESEND_API_KEY"], os.environ["RESEND_FROM"],
                     client=_new_client())
    try:
        email_id = r.send(to=to, subject="Jackson OS: email connection test",
                          text="This is a test from Jackson OS. If you can read it, sending "
                               "email through Resend works. No one else received this.",
                          from_addr=r.default_from,
                          unsubscribe_url=f"{os.environ.get('PUBLIC_BASE_URL', '')}/console",
                          idempotency_key=f"conn-test-{int(time.time())}")
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"sent_to": to, "from": r.default_from, "resend_email_id": email_id,
            "webhook_secret_set": bool(os.environ.get("RESEND_WEBHOOK_SECRET"))}


def test_fal(ctx: dict) -> dict:
    with _new_client() as c:
        r = c.get("https://api.fal.ai/v1/account/billing", params={"expand": "credits"},
                  headers={"Authorization": f"Key {os.environ['FAL_KEY']}"})
    body = _json(r)
    if r.status_code == 200:
        cr = body.get("credits") or {}
        return {"account": body.get("username"), "credit_balance": cr.get("current_balance"),
                "currency": cr.get("currency")}
    if r.status_code == 403:  # a valid key that may generate but not read billing
        return {"key": "accepted", "credit_balance": "hidden (this key can't read billing)",
                "note": "generation works with this key; for the balance, use a key with "
                        "the READONLY or FULL permission preset"}
    raise TestFailed(f"fal.ai refused the key: {_msg(body, r)}")


def test_whop(ctx: dict) -> dict:
    from .connectors.whop import Whop

    try:
        me = Whop(os.environ["WHOP_API_KEY"], client=_new_client()).me()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"account": me.get("id"), "name": me.get("title") or me.get("name"),
            "webhook_secret_set": bool(os.environ.get("WHOP_WEBHOOK_SECRET")),
            "access": "reads members and sales; makes checkout links only for plans you name"}


def test_elevenlabs(ctx: dict) -> dict:
    from .connectors.voice import ElevenLabs

    try:
        el = ElevenLabs(os.environ["ELEVENLABS_API_KEY"], client=_new_client())
        sub = el.subscription()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    used, limit = sub.get("character_count"), sub.get("character_limit")
    return {"plan": sub.get("tier"), "characters_used": used, "character_limit": limit,
            "characters_left": (limit - used) if isinstance(used, int) and isinstance(
                limit, int) else None, "model": el.model}


def test_apify(ctx: dict) -> dict:
    from .connectors.webresearch import Apify

    try:
        me = Apify(os.environ["APIFY_TOKEN"], client=_new_client()).me()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    plan = me.get("plan") or {}
    return {"account": me.get("username"), "plan": plan.get("id"),
            "monthly_limit_usd": plan.get("maxMonthlyUsageUsd"),
            "access": "runs only after you approve each run's cost cap"}


def test_discord(ctx: dict) -> dict:
    from .connectors.community import Discord

    try:
        g = Discord(os.environ["DISCORD_BOT_TOKEN"], os.environ["DISCORD_GUILD_ID"],
                    client=_new_client()).server()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    role = os.environ.get("DISCORD_MEMBER_ROLE_ID")
    names = {str(r.get("id")): r.get("name") for r in g.get("roles") or []}
    if role not in names:
        raise TestFailed(f"the bot sees server '{g.get('name')}' but no role with id "
                         "DISCORD_MEMBER_ROLE_ID: copy the role's id again")
    return {"server": g.get("name"), "members": g.get("approximate_member_count"),
            "member_role": names[role],
            "announce_channel_set": bool(os.environ.get("DISCORD_ANNOUNCE_CHANNEL_ID"))}


def test_telegram(ctx: dict) -> dict:
    from .connectors.community import Telegram

    try:
        t = Telegram(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"],
                     client=_new_client())
        me, chat = t.me(), t.chat_info()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"bot": me.get("username"), "chat": chat.get("title"), "type": chat.get("type")}


def test_reddit(ctx: dict) -> dict:
    from .connectors import reddit as R

    try:
        me = R.Reddit(*(os.environ[v] for v in R.VARS), client=_new_client()).me()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"account": f"u/{me.get('name')}", "karma": (me.get("link_karma") or 0)
            + (me.get("comment_karma") or 0),
            "access": "posts only inside a launch that covers reddit, after reading the "
                      "community's rules"}


def test_local_model(ctx: dict) -> dict:
    """The cheap lane (ADR-071): the endpoint answers, the model is there, one tiny reply."""
    import time

    base = os.environ["LOCAL_MODEL_BASE_URL"].rstrip("/")
    name = os.environ["LOCAL_MODEL_NAME"]
    h = {"Authorization": f"Bearer {os.environ.get('LOCAL_MODEL_API_KEY', 'not-needed')}"}
    try:
        with _new_client() as c:
            r = c.get(f"{base}/models", headers=h, timeout=10)
            if r.status_code in (401, 403):
                raise TestFailed("the endpoint refused the key (LOCAL_MODEL_API_KEY)")
            r.raise_for_status()
            ids = [m.get("id") for m in (r.json().get("data") or [])]
            if name not in ids:
                raise TestFailed(f"'{name}' isn't on this endpoint (it has: "
                                 f"{', '.join(map(str, ids[:8])) or 'nothing'})")
            t0 = time.monotonic()
            r = c.post(f"{base}/chat/completions", headers=h, timeout=60, json={
                "model": name, "max_tokens": 5,
                "messages": [{"role": "user", "content": "Reply with the word OK."}]})
            r.raise_for_status()
            ms = round((time.monotonic() - t0) * 1000)
    except TestFailed:
        raise
    except Exception as e:  # noqa: BLE001
        raise TestFailed(f"can't reach the local model ({type(e).__name__}); is the PC on "
                         f"and the tunnel running? Jackson uses Claude until it's back") \
            from None
    return {"model": name, "reply_ms": ms,
            "used_for": "low-stakes bulk work only; Claude stays the brain"}


def test_netlify(ctx: dict) -> dict:
    from .connectors.hosting import NetlifyHost

    try:
        u = NetlifyHost(os.environ["NETLIFY_AUTH_TOKEN"], client=_new_client()).user()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"account": u.get("full_name") or u.get("slug"), "email": u.get("email"),
            "access": "publishes only after you approve each launch"}


def test_batchdata(ctx: dict) -> dict:
    tok = os.environ["BATCHDATA_API_TOKEN"].strip()
    if len(tok) < 20 or " " in tok:
        raise TestFailed("BATCHDATA_API_TOKEN doesn't look like a BatchData server-side token")
    per = os.environ.get("BATCHDATA_CENTS_PER_RECORD", "")
    if not per.isdigit():
        raise TestFailed("set BATCHDATA_CENTS_PER_RECORD to your plan's price per record "
                         "(in cents) so every lookup shows its cost first")
    return {"token": "set", "price_per_record_cents": int(per),
            "note": "BatchData has no free test call: the first approved comps search is "
                    "the real check"}


def test_meta_ads(ctx: dict) -> dict:
    from .connectors.ads import MetaAds

    try:
        a = MetaAds(os.environ["META_ACCESS_TOKEN"], client=_new_client()).account()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {**a, "access": "drafts are paused; ads only switch on inside an approved Launch"}


def test_tiktok_ads(ctx: dict) -> dict:
    from .connectors.ads import TikTokAds

    try:
        a = TikTokAds(os.environ["TIKTOK_ACCESS_TOKEN"], os.environ["TIKTOK_ADVERTISER_ID"],
                      client=_new_client()).account()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {**a, "access": "drafts are disabled; ads only switch on inside an approved Launch"}


def test_github(ctx: dict) -> dict:
    from .connectors.github_repos import GitHub

    try:
        u = GitHub(os.environ["GITHUB_APP_TOKEN"], os.environ["GITHUB_OWNER"],
                   client=_new_client()).user()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"signed_in_as": u.get("login"), "owner": os.environ["GITHUB_OWNER"],
            "access": "creates PRIVATE repos only, after you approve each push"}


def test_youtube(ctx: dict) -> dict:
    from .connectors.clips import YouTube

    try:
        YouTube(os.environ["YOUTUBE_API_KEY"], client=_new_client()).ping()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"key": "accepted", "cost": "1 quota unit (free daily quota is 10,000)"}


def test_twitch(ctx: dict) -> dict:
    from .connectors.clips import Twitch

    try:
        r = Twitch(os.environ["TWITCH_CLIENT_ID"], os.environ["TWITCH_CLIENT_SECRET"],
                   client=_new_client()).ping()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"app_login": "ok", "top_game_now": r.get("top_game")}


def test_amazon(ctx: dict) -> dict:
    from .connectors.marketplaces import Amazon

    try:
        r = Amazon(os.environ["AMAZON_SP_CLIENT_ID"], os.environ["AMAZON_SP_CLIENT_SECRET"],
                   os.environ["AMAZON_SP_REFRESH_TOKEN"], client=_new_client()).ping()
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"marketplaces": r["marketplaces"], "access": "read-only research"}


def test_ebay(ctx: dict) -> dict:
    from .connectors.marketplaces import Ebay

    try:
        r = Ebay(os.environ["EBAY_CLIENT_ID"], os.environ["EBAY_CLIENT_SECRET"],
                 client=_new_client()).search("test", 1)
    except Exception as e:  # noqa: BLE001
        raise TestFailed(str(e)) from None
    return {"app_login": "ok", "listings_for_test_search": r["total_listings"]}


def test_clip_payouts(ctx: dict) -> dict:
    return _test_payouts("clips")


def test_twilio(ctx: dict) -> dict:
    """Reads the account and checks the From number is really on it. Sends nothing."""
    from .connectors import telephony as T
    from .worker_errors import NonRetryableError

    try:
        t = T.Twilio(os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"],
                     os.environ["TWILIO_FROM_NUMBER"], client=_new_client())
        a = t.account()
    except NonRetryableError as e:
        raise TestFailed(str(e)) from None
    if not a["from_number_owned"]:
        raise TestFailed("TWILIO_FROM_NUMBER is not a number on this Twilio account")
    return {**a, "sends": "only approved SMS/call campaigns to contacts with recorded "
                          "consent, 8am-9pm their time"}


def test_analytics(ctx: dict) -> dict:
    """Reads today's follower counts (records nothing)."""
    from .connectors import analytics as A
    from .worker_errors import NonRetryableError

    try:
        readings, errors = A.read_all()
    except NonRetryableError as e:
        raise TestFailed(str(e)) from None
    if not readings:
        raise TestFailed("no follower counts read: " + "; ".join(
            f"{p}: {e}" for p, e in errors.items()))
    return {"accounts": [f"{A.LABEL[r['platform']]} {r['handle'] or r['account_id']}: "
                         f"{r['followers']:,} followers" for r in readings],
            "not_read": [f"{A.LABEL[p]}: {e}" for p, e in errors.items()]
            + [f"{A.LABEL[p]}: not connected (set {' + '.join(A.NEEDS[p])} and add {p} "
               "to PLATFORM_ANALYTICS)" for p in A.PLATFORMS if p not in A.enabled()]}


def test_creator_earnings(ctx: dict) -> dict:
    return _test_payouts("creators")


def _test_payouts(line: str) -> dict:
    """Reads the feed (nothing is recorded) and reports what an import would see."""
    from .connectors import payouts as P

    if not P.feed_url(line):
        if P.source(line) == "import":
            return {"mode": "import", "feed": False,
                    "note": f"upload statements at POST /payouts/{line}/import"}
        raise TestFailed(f"{P.LINES[line]['source']} must be an https feed address or "
                         f"'import'")
    from .worker_errors import NonRetryableError
    try:
        raw = P.pull(line)
    except NonRetryableError as e:
        raise TestFailed(str(e)) from None
    rows, skipped = P.normalize(raw, line)
    return {"mode": "feed", "payouts_in_feed": len(raw), "usable": len(rows),
            "skipped": skipped, "total_usd": round(sum(r["amount_cents"] for r in rows) / 100,
                                                   2)}


# --- The list -----------------------------------------------------------------------------------

@dataclass
class Connector:
    id: str
    name: str
    needs: list[str]  # all required
    any_of: list[list[str]] = field(default_factory=list)  # alternatives (one group must be set)
    optional: list[str] = field(default_factory=list)
    test: Callable[[dict], dict] | None = None
    note: str = ""
    # ADR-077: a connector whose readiness is more than "these variables are set" returns
    # (variables still missing, a note on what is live right now)
    check: Callable[[], tuple[list[str], str]] | None = None


CONNECTORS = [
    Connector("models", "Claude (thinking)", ["ANTHROPIC_API_KEY"], test=test_models),
    Connector("local_model", "Cheap model lane (Ollama / Hermes, optional)",
              ["LOCAL_MODEL_BASE_URL", "LOCAL_MODEL_NAME"], optional=["LOCAL_MODEL_API_KEY"],
              test=test_local_model,
              note="bulk work only; falls back to Claude when unset or unreachable"),
    Connector("shopify", "Shopify store (drafts)", ["SHOPIFY_STORE_DOMAIN"],
              any_of=[["SHOPIFY_CLIENT_ID", "SHOPIFY_CLIENT_SECRET"],
                      ["SHOPIFY_ADMIN_API_TOKEN"]], test=test_shopify,
              note="drafts only: nothing is published without your approval"),
    Connector("social", "Social posting (Upload-Post)", ["UPLOADPOST_API_KEY", "UPLOADPOST_USER"],
              test=test_uploadpost),
    Connector("email", "Email (Resend)", ["RESEND_API_KEY", "RESEND_FROM"],
              optional=["RESEND_WEBHOOK_SECRET"], test=test_resend),
    Connector("video", "UGC video (fal.ai)", ["FAL_KEY"],
              optional=["FAL_VIDEO_MODEL", "FAL_VIDEO_CENTS_PER_SECOND"], test=test_fal),
    Connector("whop_loop", "Whop sales loop (webhook)", ["WHOP_WEBHOOK_SECRET"],
              note="verified payments and new members reach the City in seconds; CFO + CRO "
                   "draft the receipt check, thank-you and welcome for your approval"),
    Connector("whop", "Whop (checkout, members, sales)", ["WHOP_API_KEY"],
              optional=["WHOP_WEBHOOK_SECRET"], test=test_whop),
    Connector("voice", "AI voice (ElevenLabs)", ["ELEVENLABS_API_KEY"],
              optional=["ELEVENLABS_MODEL", "ELEVENLABS_CENTS_PER_1K_CHARS"],
              test=test_elevenlabs),
    Connector("research", "Web research (Apify)", ["APIFY_TOKEN"], test=test_apify),
    Connector("discord", "Discord (roles, announcements)",
              ["DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID", "DISCORD_MEMBER_ROLE_ID"],
              optional=["DISCORD_ANNOUNCE_CHANNEL_ID"], test=test_discord),
    Connector("telegram", "Telegram (group access, announcements)",
              ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"], optional=["TELEGRAM_WEBHOOK_SECRET"],
              test=test_telegram),
    Connector("reddit", "Reddit (Steady's own account: read rules, post, track)",
              ["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME",
               "REDDIT_PASSWORD"], test=test_reddit),
    Connector("realestate", "Real-estate data (BatchData)",
              ["BATCHDATA_API_TOKEN", "BATCHDATA_CENTS_PER_RECORD"], test=test_batchdata),
    Connector("meta_ads", "Ads: Meta (Facebook/Instagram)",
              ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"], optional=["META_PAGE_ID"],
              test=test_meta_ads),
    Connector("tiktok_ads", "Ads: TikTok", ["TIKTOK_ACCESS_TOKEN", "TIKTOK_ADVERTISER_ID"],
              optional=["TIKTOK_IDENTITY_ID", "TIKTOK_IDENTITY_TYPE"], test=test_tiktok_ads),
    Connector("github", "GitHub repos (App Factory)", ["GITHUB_APP_TOKEN", "GITHUB_OWNER"],
              optional=["GITHUB_REPO_PREFIX"], test=test_github),
    Connector("youtube", "YouTube (clip scouting)", ["YOUTUBE_API_KEY"],
              optional=["CLIP_ALLOWED_CREATORS"], test=test_youtube),
    Connector("twitch", "Twitch (clip scouting)", ["TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET"],
              optional=["CLIP_ALLOWED_CREATORS"], test=test_twitch),
    Connector("amazon", "Amazon (SP-API research)",
              ["AMAZON_SP_CLIENT_ID", "AMAZON_SP_CLIENT_SECRET", "AMAZON_SP_REFRESH_TOKEN"],
              test=test_amazon),
    Connector("ebay", "eBay (Browse research)", ["EBAY_CLIENT_ID", "EBAY_CLIENT_SECRET"],
              test=test_ebay),
    Connector("dns", "Domain checks (DNS)", ["SITE_DOMAIN_VERIFY"],
              note="set to dns when you launch a site on your own domain; no key needed"),
    Connector("hosting", "Website hosting (Netlify)", ["NETLIFY_AUTH_TOKEN"],
              optional=["NETLIFY_SITE_PREFIX"], test=test_netlify),
    Connector("clip_payouts", "Clip views & payouts", ["CLIP_PAYOUTS_SOURCE"],
              optional=["CLIP_PAYOUTS_TOKEN"], test=test_clip_payouts,
              note="an https feed, or import: upload a CSV at POST /payouts/clips/import"),
    Connector("creator_earnings", "Creator earnings", ["CREATOR_EARNINGS_SOURCE"],
              optional=["CREATOR_EARNINGS_TOKEN"], test=test_creator_earnings,
              note="an https feed, or import: upload a CSV at POST /payouts/creators/import"),
    Connector("analytics", "Follower analytics", ["PLATFORM_ANALYTICS"],
              optional=["YOUTUBE_CHANNEL_IDS", "INSTAGRAM_USER_IDS", "TIKTOK_DISPLAY_TOKEN"],
              test=test_analytics, check=lambda: _analytics_check(),
              note="youtube uses YOUTUBE_API_KEY, instagram uses META_ACCESS_TOKEN"),
    Connector("sms", "SMS and calls (Twilio)",
              ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"],
              test=test_twilio,
              note="STOP replies: point the number's messaging webhook at "
                   "/webhooks/twilio/<tenant id>"),
    Connector("artifacts", "File storage (S3)", ["S3_BUCKET"],
              note="optional: files live on the Railway disk until this is set"),
]
BY_ID = {c.id: c for c in CONNECTORS}


def missing(c: Connector) -> list[str]:
    out = [v for v in c.needs if not os.environ.get(v)]
    if c.any_of and not any(all(os.environ.get(v) for v in group) for group in c.any_of):
        out += [v for v in c.any_of[0] if not os.environ.get(v)]  # suggest the first way
    if not out and c.check is not None:
        out += [v for v in c.check()[0] if v not in out]
    return out


def _analytics_check() -> tuple[list[str], str]:
    """Follower analytics is LIVE once at least one platform it reads has every variable it
    needs; the note says which platforms are read and which are not connected (by name)."""
    from .connectors import analytics as A

    gaps = A.missing()
    ready = [p for p in A.enabled() if not gaps[p]]
    off = [p for p in A.PLATFORMS if p not in ready]
    note = ("reads " + ", ".join(A.LABEL[p] for p in ready) if ready else "")
    if off:
        note += ("; " if note else "") + "not connected: " + "; ".join(
            f"{A.LABEL[p]} ({' + '.join(gaps.get(p) or A.NEEDS[p])})" for p in off)
    if ready:
        return [], note
    first = next(iter(A.enabled()), "youtube")
    return list(gaps.get(first) or A.NEEDS[first]), note


def live(last_tests: dict) -> list[dict]:
    """The connectors that are LIVE right now (configured, last test not failed)."""
    out = []
    for c in CONNECTORS:
        st = status(c, last_tests.get(c.id))
        if st["mode"] == "LIVE":
            out.append({"id": c.id, "name": c.name, "note": st["note"]})
    return out


def status(c: Connector, last: dict | None) -> dict:
    """LIVE when configured (and the last test, if any, passed); ERROR when configured but
    the last test failed; MOCK when not configured or not built."""
    built = bool(c.needs or c.any_of)
    miss = missing(c) if built else []
    if not built or miss:
        mode = "MOCK"
    elif last is not None and not last.get("ok"):
        mode = "ERROR"
    else:
        mode = "LIVE"
    note = c.note
    if built and c.check is not None and not [v for v in c.needs if not os.environ.get(v)]:
        note = c.check()[1] or c.note
    return {"id": c.id, "name": c.name, "mode": mode, "built": built,
            "missing": miss, "optional_unset": [v for v in c.optional if not os.environ.get(v)],
            "variables": sorted(set(c.needs + [v for g in c.any_of for v in g] + c.optional)),
            "testable": c.test is not None, "note": note, "last_test": last}


def run_test(c: Connector, ctx: dict) -> dict:
    if c.test is None:
        return {"ok": False, "error": "nothing to test for this connector"}
    miss = missing(c)
    if miss:
        return {"ok": False, "error": f"not configured: set {', '.join(miss)} in Railway"}
    started = time.monotonic()
    try:
        result = c.test(ctx)
        return {"ok": True, "result": mask_all(result),
                "ms": int((time.monotonic() - started) * 1000)}
    except httpx.HTTPError as e:
        return {"ok": False, "error": mask_all(f"couldn't reach the service: {e}"),
                "ms": int((time.monotonic() - started) * 1000)}
    except Exception as e:  # noqa: BLE001 - every failure is shown, scrubbed and masked
        return {"ok": False, "error": mask_all(str(e)),
                "ms": int((time.monotonic() - started) * 1000)}

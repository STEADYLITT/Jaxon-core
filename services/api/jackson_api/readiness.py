"""Launch readiness (ADR-084): for every Launch step and every connection, exactly which
variable unblocks it, whether it is LIVE or MOCK right now, and three plain steps to fix it.
Read-only: Jackson never sets a variable; Steady adds them in Railway himself."""

from . import connections as C

# Where each key comes from (step 1 of 3). Names only; never a value.
WHERE = {
    "models": "In console.anthropic.com open API Keys and create a key",
    "local_model": "On your Ollama / OpenAI-compatible host, note its /v1 base URL and the "
                   "model name it serves",
    "shopify": "In Shopify admin open Settings, Apps and sales channels, Develop apps; create "
               "an app with product write access, install it and copy the Admin API token "
               "(and your store's .myshopify.com domain)",
    "social": "In Upload-Post open API keys and create one; note your Upload-Post username",
    "email": "In Resend create an API key and verify a sending domain; use an address on it "
             "as the From address",
    "video": "In fal.ai open Dashboard, Keys and create a key",
    "whop_loop": "In Whop open Developer, Webhooks; add the webhook URL shown on Connections "
                 "and copy its signing secret",
    "whop": "In Whop open Developer, API keys and create a company key with member and "
            "payment read and checkout create",
    "voice": "In ElevenLabs open your profile and copy the API key",
    "research": "In Apify open Settings, Integrations and copy your API token",
    "discord": "In the Discord developer portal create an application with a bot and copy its "
               "token; with Developer Mode on, copy your server ID and the member role ID",
    "telegram": "Message @BotFather, run /newbot and copy the token; add the bot to your "
                "group and note the group's chat ID",
    "reddit": "At reddit.com/prefs/apps create a 'script' app; note its client ID and secret "
              "and your Reddit username and password",
    "realestate": "In BatchData create an API token; note the cents per record on your plan",
    "meta_ads": "In Meta Business Settings create a system-user token with ads_management; "
                "note your ad account ID (act_…)",
    "tiktok_ads": "In TikTok for Business developers create an app and access token; note "
                  "your advertiser ID from TikTok Ads Manager",
    "google_ads": "In your Google Ads manager account open API Center and copy the developer "
                  "token; in Google Cloud create an OAuth client and a refresh token for the "
                  "adwords scope; note your 10-digit customer ID",
    "instantly": "In Instantly open Settings, Integrations and create an API v2 key that can "
                 "read and update campaigns",
    "github": "In GitHub open Settings, Developer settings and create a token with repo "
              "access; note your user or organisation name",
    "youtube": "In Google Cloud enable the YouTube Data API v3 and create an API key",
    "twitch": "In dev.twitch.tv/console register an application; note its client ID and "
              "secret",
    "amazon": "In Seller Central register an SP-API app; note its LWA client ID, secret and a "
              "refresh token",
    "ebay": "In developer.ebay.com open Application keys; note the production client ID and "
            "secret",
    "dns": "No key needed: the value is just the word dns",
    "hosting": "In Netlify open User settings, Applications and create a personal access token",
    "clip_payouts": "Get an https feed URL from your payout provider, or use the word import "
                    "and upload CSVs",
    "creator_earnings": "Get an https feed URL from your payout provider, or use the word "
                        "import and upload CSVs",
    "analytics": "List the platforms to read (youtube,instagram,tiktok) and get each "
                 "platform's keys",
    "sms": "In the Twilio console copy the Account SID and Auth Token and buy or pick a "
           "phone number",
    "artifacts": "Create an S3 bucket for Jackson's files and note its name",
}


def steps3(cid: str, variables: list[str]) -> list[str]:
    return [WHERE.get(cid, "Open the service's developer settings and create an API key"),
            f"In Railway, Jaxon-core, Variables add: {', '.join(variables)}",
            "Come back to Connections and press Test: it turns LIVE"]


def _owner_of(var: str) -> str | None:
    for c in C.CONNECTORS:
        if var in c.needs or any(var in g for g in c.any_of) or var in c.optional:
            return c.id
    return None


def connectors(last_tests: dict) -> list[dict]:
    out = []
    for c in C.CONNECTORS:
        st = C.status(c, last_tests.get(c.id))
        needs = st["missing"] or ([v for v in c.needs] if st["mode"] == "ERROR" else [])
        out.append({"id": c.id, "name": c.name, "mode": st["mode"], "missing": st["missing"],
                    "note": st["note"],
                    "instructions": [] if st["mode"] == "LIVE" else steps3(c.id, needs)})
    return out


def steps(db, tenant_id) -> list[dict]:
    from sqlalchemy import select

    from .models import ToolGrant
    from .ventures import DRAFT_FALLBACK, STEPS, hands_missing

    out = []
    for kind, s in STEPS.items():
        miss = sorted(set(hands_missing(kind)))
        if kind == "human":
            state, why = "YOU", "always something only you can do; Jackson asks once"
        elif kind == "store_build" and db.scalar(select(ToolGrant.id).where(
                ToolGrant.tenant_id == tenant_id, ToolGrant.tool_name == "shopify.drafts",
                ToolGrant.status == "active").limit(1)) is None:
            state, why = "BLOCKED", "grant the shopify.drafts tool to the business"
        elif not miss:
            state, why = "READY", "runs now"
        elif kind in DRAFT_FALLBACK:
            state, why = "DRAFTS ONLY", "writes drafts now; publishing waits for these"
        else:
            state, why = "BLOCKED", "waits for these (or Skip it in the Launch)"
        fixes = {}
        for v in miss:
            if v.startswith("TELEGRAM") or v.startswith("DISCORD"):
                cid = "telegram" if v.startswith("TELEGRAM") else "discord"
            else:
                cid = _owner_of(v) or "?"
            fixes.setdefault(cid, []).append(v)
        out.append({"kind": kind, "what": s["what"], "state": state, "why": why,
                    "missing": miss,
                    "fix": [{"connector": cid, "variables": vs, "instructions": steps3(cid, vs)}
                            for cid, vs in fixes.items()] + (
                        [{"connector": "shopify.drafts", "variables": [],
                          "instructions": ["Open the console, Tools",
                                           "Grant shopify.drafts to the business",
                                           "Store builds then make Shopify drafts (never "
                                           "published)"]}]
                        if kind == "store_build" and state == "BLOCKED" and not miss else [])})
    return out


def summary(conns: list[dict], stps: list[dict]) -> dict:
    count = lambda xs, k, v: sum(1 for x in xs if x[k] == v)  # noqa: E731
    return {"live": count(conns, "mode", "LIVE"), "mock": count(conns, "mode", "MOCK"),
            "error": count(conns, "mode", "ERROR"), "steps_ready": count(stps, "state", "READY"),
            "steps_drafts_only": count(stps, "state", "DRAFTS ONLY"),
            "steps_blocked": count(stps, "state", "BLOCKED")}

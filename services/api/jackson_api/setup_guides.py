"""Guided setup cards (ADR-151): for a connection with missing keys, the exact Railway
variable names, where to get each value, what it looks like, then paste, Deploy, Test.

Names only, never values: the card never shows or receives a key. Steady pastes the value
into Railway himself; Jackson only sees whether the name is set.
"""

from __future__ import annotations

import os

RAILWAY = {
    "where": "railway.com → your project → the jaxon-core service → Variables",
    "link": "https://railway.com/dashboard",
    "steps": [
        "Open Railway, then your project, then the jaxon-core service, then Variables.",
        "Press New Variable. Copy the name from this card and paste it as the name, "
        "exactly as written. Paste the value you copied as the value.",
        "Press Deploy (Railway may call it 'Apply changes'). Wait about 2 minutes until the "
        "deploy says Active.",
        "Come back here and press Test. A green LIVE badge means it works.",
    ],
}

GUIDES: dict[str, dict] = {
    "social": {
        "title": "Connect Upload-Post so approved posts really go out",
        "minutes": 10,
        "vars": {
            "UPLOADPOST_API_KEY": {
                "where": "Sign in at app.upload-post.com, open API Keys, create a key and copy "
                         "it.",
                "link": "https://app.upload-post.com/",
                "looks_like": "a long code (keep it secret)"},
            "UPLOADPOST_USER": {
                "where": "In Upload-Post, open Manage Users, create a profile (any name, for "
                         "example steady) and link your Facebook, Instagram or TikTok to it. "
                         "Copy that profile name.",
                "link": "https://app.upload-post.com/",
                "looks_like": "the profile name you typed, for example steady"},
        },
        "before": "Link at least one social account to the profile inside Upload-Post first.",
    },
    "email": {
        "title": "Connect Resend so receipts, welcomes and the morning brief go by email",
        "minutes": 15,
        "vars": {
            "RESEND_API_KEY": {
                "where": "Sign in at resend.com, open API Keys, press Create API Key, choose "
                         "Full access, copy the key (it's shown once).",
                "link": "https://resend.com/api-keys",
                "looks_like": "starts with re_"},
            "RESEND_FROM": {
                "where": "Verify your domain at resend.com/domains (add the DNS records it "
                         "shows). Then use an address on that domain.",
                "link": "https://resend.com/domains",
                "looks_like": "Steady <hello@yourdomain.com>"},
            "RESEND_WEBHOOK_SECRET": {
                "where": "Optional, for delivery stats: in Resend open Webhooks, add the URL "
                         "shown on this card, pick email.delivered / bounced / complained, "
                         "then copy its signing secret.",
                "link": "https://resend.com/webhooks",
                "looks_like": "starts with whsec_",
                "optional": True},
        },
        "before": "The domain must show Verified in Resend, or emails are refused.",
    },
    "gateway_telegram": {
        "title": "Chat with Jackson on Telegram (commands, status, stop)",
        "minutes": 5,
        "vars": {
            "TELEGRAM_BOT_TOKEN": {
                "where": "In Telegram, message @BotFather, send /newbot, pick a name and a "
                         "username ending in bot. Copy the token it sends.",
                "link": "https://t.me/BotFather",
                "looks_like": "numbers, a colon, then letters: 123456789:AA..."},
            "TELEGRAM_WEBHOOK_SECRET": {
                "where": "Make one up: any long password of letters and numbers (20 or more, "
                         "no spaces). Telegram sends it back so Jackson knows the message is "
                         "real.",
                "link": None,
                "looks_like": "20+ letters and numbers, no spaces"},
            "OWNER_TELEGRAM_ID": {
                "where": "In Telegram, message @userinfobot. It replies with your Id. Only "
                         "this account can command Jackson.",
                "link": "https://t.me/userinfobot",
                "looks_like": "a number, for example 123456789"},
        },
        "after": "Then press Connect on this card: it points your bot at Jackson.",
    },
    "telegram": {
        "title": "Telegram group access for paying members",
        "minutes": 10,
        "vars": {
            "TELEGRAM_BOT_TOKEN": {
                "where": "The same bot token from @BotFather (one bot does both jobs).",
                "link": "https://t.me/BotFather",
                "looks_like": "numbers, a colon, then letters: 123456789:AA..."},
            "TELEGRAM_CHAT_ID": {
                "where": "Create the members group and add your bot as an admin (allow "
                         "'invite users'). To read the group's id, add @RawDataBot to the "
                         "group for a moment: it posts the chat id. Copy it, then remove "
                         "@RawDataBot.",
                "link": None,
                "looks_like": "a negative number, usually starting -100"},
        },
    },
}


def guide(cid: str, env=os.environ) -> dict | None:
    """The setup card for one connector, or None when there isn't one or nothing is
    missing. Each variable says only whether it is set (never its value)."""
    g = GUIDES.get(cid)
    if g is None:
        return None
    rows = []
    for name, v in g["vars"].items():
        rows.append({"name": name, "set": bool(env.get(name)),
                     "optional": bool(v.get("optional")), "where": v["where"],
                     "link": v.get("link"), "looks_like": v["looks_like"]})
    needed = [r for r in rows if not r["optional"]]
    if all(r["set"] for r in needed):
        return None
    left = [r["name"] for r in needed if not r["set"]]
    return {"title": g["title"], "minutes": g["minutes"], "before": g.get("before"),
            "after": g.get("after"), "vars": rows, "railway": RAILWAY,
            "left": left,
            "summary": f"{len(left)} of {len(needed)} to set, about {g['minutes']} minutes"}

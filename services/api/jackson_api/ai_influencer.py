"""AI influencer pilot (ADR-216): the first idea seeded through Idea to Launch (ADR-215).

One original, fictional AI character with its own TikTok account. Everything here is
research Jackson did on 2026-12-10 from public pages (sources listed with each number).
Costs, commissions and prices are ESTIMATES: vendors change them, and some sources
disagreed (marked "unconfirmed"). Nothing here is a result: results come only from the
launch ledger and real posts once the pilot runs.

Guardrails built in (and enforced again by content.review for virtual_influencer personas):
- AI label ON for every post (Upload-Post is_ai_generated, plus the words in the caption);
- no fake testimonials; the character never says it owns, used or tried a product;
- FTC affiliate disclosure on every promo post, next to the link, not buried in hashtags;
- no income claims; no real person's likeness; no copyrighted characters; SFW only;
- avoid finance, medical and political niches; follow TikTok's and each program's terms.
"""

from __future__ import annotations

import re

KIND = "ai_influencer"
LINE = "influencers"
RESEARCHED = "2026-12-10"
WORDS = ("ai influencer", "ai character", "virtual influencer", "ai persona", "ai model",
         "virtual model", "ai account", "ai creator", "ai tiktok")


def matches(text: str) -> bool:
    t = (text or "").lower()
    return any(w in t for w in WORDS)


# --- niches (3 with evidence; finance, medical and political were excluded up front) ---------

NICHES = [
    {"key": "cleaning", "name": "Home cleaning and organization gadgets (#CleanTok)",
     "picked": True,
     "demand": [
         ("#CleanTok passed 78 billion views (a blog citing a TikTok newsroom post; "
          "secondary source)", "https://www.webtonic.io/blog/cleaning-services-tiktok-ads-"
          "statistics"),
         ("#cleantok led cleaning hashtags with 29.4M views in the 7 days to Nov 17, 2026 "
          "(down 41% week over week)", "https://virlo.ai/data/hashtags/cleaning"),
         ("#AmazonFinds about 42.4B views (undated)",
          "https://news.yahoo.com/10-viral-tiktok-items-amazon-180000296.html"),
     ],
     "money": [
         ("Amazon US commission: Home 3.00%, Kitchen 4.50%",
          "https://affiliate-program.amazon.com/help/node/topic/GRXPHT8U84RAYDXZ"),
         ("TikTok Shop home & garden commissions about 8 to 12% (third-party)",
          "https://ttcalculator.net/learn/tiktok-shop-commission-rates/"),
         ("Home supplies a top-5 TikTok Shop category worldwide in 2024",
          "https://statista.com/statistics/1461497/category-tiktok-shops-worldwide"),
     ],
     "why": "Largest documented audience of the three; cheap impulse products that suit "
            "demo-style videos; no health or money claims needed; also fits print-on-demand "
            "and a printable digital product."},
    {"key": "pets", "name": "Pet accessories (toys, beds, grooming tools; no supplements)",
     "picked": False,
     "demand": [
         ("TikTok Shop sold nearly one million pet products in a month in the US",
          "https://globalpetindustry.com/news/tiktok-shop-sells-nearly-one-million-pet-"
          "products-in-a-month-in-the-us/"),
         ("860 shoppable pet videos: median 606 views, 1.6% passed 1M, 60.2% were demos",
          "https://virlo.ai/data/tiktok-shop-videos/pets"),
     ],
     "money": [("Amazon US Pet Products 3.00%",
                "https://affiliate-program.amazon.com/help/node/topic/GRXPHT8U84RAYDXZ")],
     "why": "Strong sales but the median video is small, and supplements drift into "
            "health claims. Second choice."},
    {"key": "kitchen", "name": "Kitchen gadgets and home cooking", "picked": False,
     "demand": [
         ("#AmazonFinds about 42.4B views (undated)",
          "https://news.yahoo.com/10-viral-tiktok-items-amazon-180000296.html"),
         ("Kitchenware fell out of the US TikTok Shop top 10 in January 2025",
          "https://chinesellers.substack.com/p/tiktok-marketplace-monitorjanuary"),
     ],
     "money": [("Amazon US Kitchen 4.50%, the highest of the three",
                "https://affiliate-program.amazon.com/help/node/topic/GRXPHT8U84RAYDXZ")],
     "why": "Best Amazon rate, but the TikTok Shop category is cooling. Kitchen picks are "
            "folded into the cleaning niche instead."},
]

# --- the character -----------------------------------------------------------------------

CHARACTER = {
    "name": "Juni Sweep",
    "name_note": "A working name. Check the TikTok handle is free when you create the account "
                 "(Jackson can't check that); any original name works.",
    "handle_ideas": ["juni.sweep.ai", "junisweeps.ai", "juni.tidy.ai"],
    "what": "An original, clearly stylized (not photo-real) animated AI character who shares "
            "60-second home reset tips, cleaning routines and what organizing gadgets are "
            "for.",
    "look": "Soft 3D cartoon style; teal overalls, a yellow headscarf, round glasses; a tiny "
            "robot dust-bunny sidekick called Lint. Bright, tidy rooms. Never photo-real, "
            "never modeled on a real person, celebrity or existing character.",
    "voice": "Warm, upbeat, quick. Short sentences. Gentle humor about mess. Never preachy.",
    "says_about_itself": "\"I'm Juni, an AI character.\" Said or shown in every video.",
    "never": [
        "says it owns, used, tried, bought or loves a product (it's an AI: it can't)",
        "fake reviews, customer testimonials, star ratings or before/after claims",
        "income or money-making claims",
        "health, safety-chemistry, medical, finance or political topics",
        "a real person's face, voice or name; copyrighted characters or music",
        "anything not safe for work",
    ],
    "disclosure": "AI-generated character",
    "do_not_impersonate": [],
}

PILLARS = [
    {"key": "reset", "name": "60-second resets", "share": "30%",
     "what": "One small area, one quick routine. No product needed.", "promo": False},
    {"key": "explainer", "name": "What this gadget is for", "share": "25%",
     "what": "Explains a product's purpose from its listing facts only. Affiliate link with "
             "the disclosure next to it.", "promo": True},
    {"key": "routine", "name": "Routines and schedules", "share": "20%",
     "what": "Daily and weekly cleaning plans; leads to the printable schedule.",
     "promo": True},
    {"key": "fixit", "name": "Mess myths and fixes", "share": "15%",
     "what": "Common organizing mistakes and simple fixes (no chemistry or health advice).",
     "promo": False},
    {"key": "studio", "name": "How Juni is made", "share": "10%",
     "what": "Behind the scenes of an AI character, openly. Builds trust.", "promo": False},
]

_ROTATION = ["reset", "explainer", "routine", "reset", "fixit", "explainer", "studio"]
_TOPICS = {
    "reset": ["Kitchen sink", "Entry shoes", "Bathroom counter", "Nightstand",
              "Fridge door", "Junk drawer", "Desk top", "Couch cushions", "Laundry corner"],
    "explainer": ["Under-sink organizers", "Drawer dividers", "Lazy Susans",
                  "Over-the-door racks", "Stackable bins", "Cable boxes", "Spin mops",
                  "Lint rollers", "Shower caddies"],
    "routine": ["10-minute daily reset", "Weekly bathroom plan", "Sunday kitchen plan",
                "Monthly declutter list", "Laundry day flow"],
    "fixit": ["Too many bins", "Cleaning top to bottom", "The doom pile",
              "Clean as you cook", "One in, one out"],
    "studio": ["How Juni's voice is made", "Why Juni says she's AI", "From script to video",
               "Lint the dust-bunny's design"],
}


def calendar(days: int = 30) -> list[dict]:
    """A 30-day plan: one video a day, rotating pillars; at most 3 promo posts a week."""
    out, seen = [], {k: 0 for k in _TOPICS}
    for d in range(days):
        key = _ROTATION[d % len(_ROTATION)]
        topic = _TOPICS[key][seen[key] % len(_TOPICS[key])]
        seen[key] += 1
        p = next(x for x in PILLARS if x["key"] == key)
        out.append({"day": d + 1, "pillar": p["name"], "topic": topic, "promo": p["promo"],
                    "format": "15 to 30 second vertical video, captions on, AI label on"})
    return out


# --- products and margin math (estimates; each figure has a source) ------------------------

def _margin(price, cost, fee_pct, fee_fixed):
    return round(price - cost - price * fee_pct - fee_fixed, 2)


PRODUCTS = [
    {"rank": 1, "type": "digital", "name": "Printable cleaning schedule bundle (made by Jackson)",
     "where": "Gumroad (or Whop, already connected)",
     "math": {"price": 7.00, "cost": 0.0, "fees": "Gumroad 10% + $0.50, plus card processing "
                                                  "(about 2.9% + $0.30, unconfirmed)",
              "per_sale_usd": _margin(7.00, 0, 0.129, 0.80)},
     "why": "Highest margin, fully original, ties to the Routines pillar.",
     "sources": ["https://gumroad.com/pricing", "https://checkoutpage.com/blog/gumroad-fees"]},
    {"rank": 2, "type": "affiliate", "name": "Amazon kitchen organizers (4.5%)",
     "where": "Amazon Associates",
     "math": {"example_price": 25.00, "rate": 0.045, "per_sale_usd": round(25 * 0.045, 2)},
     "why": "The best Amazon rate in the niche; suits the gadget explainers.",
     "sources": ["https://affiliate-program.amazon.com/help/node/topic/GRXPHT8U84RAYDXZ"]},
    {"rank": 3, "type": "affiliate", "name": "Amazon home storage and bins (3%)",
     "where": "Amazon Associates",
     "math": {"example_price": 30.00, "rate": 0.03, "per_sale_usd": round(30 * 0.03, 2)},
     "why": "Biggest product range for the explainer pillar.",
     "sources": ["https://affiliate-program.amazon.com/help/node/topic/GRXPHT8U84RAYDXZ"]},
    {"rank": 4, "type": "print_on_demand", "name": "\"Reset mode\" mug (Juni artwork)",
     "where": "Printify (sold through Shopify, already connected)",
     "math": {"price": 18.00, "cost": 7.95, "fees": "card about 2.9% + $0.30; buyer pays "
                                                    "shipping",
              "per_sale_usd": _margin(18.00, 7.95, 0.029, 0.30)},
     "why": "No stock; original art; a low-risk test of whether fans buy merch.",
     "sources": ["https://printify.com/pricing-3/", "https://www.ecommerceceo.com/printify-"
                 "pricing/"]},
    {"rank": 5, "type": "print_on_demand", "name": "Juni tee (Bella+Canvas 3001)",
     "where": "Printify (sold through Shopify)",
     "math": {"price": 26.00, "cost": 9.11, "fees": "card about 2.9% + $0.30; buyer pays "
                                                    "shipping",
              "per_sale_usd": _margin(26.00, 9.11, 0.029, 0.30)},
     "why": "Higher ticket POD test once the character has fans.",
     "sources": ["https://www.ecommerceceo.com/printify-pricing/"]},
]
LATER = [
    {"name": "TikTok Shop affiliate (home 8 to 12%, third-party figure)",
     "gate": "Needs 1,000+ followers, US, 18+, and identity verification of a real adult (you). "
             "Under 5,000 followers it's a 30-day pilot program (secondary sources).",
     "sources": ["https://manychat.com/blog/tiktok-shop-affiliate-program/",
                 "https://influencermarketinghub.com/tiktok-shop-affiliate-creator-pilot-"
                 "program/"]},
]

# --- UGC-style scripts (AI-made, disclosed, no ownership claims) --------------------------

DISCLOSE_AI = "I'm Juni, an AI character."
DISCLOSE_AFF = "#ad: affiliate link in bio, I earn a commission if you buy."

SCRIPTS = [
    {"pillar": "reset", "title": "60-second sink reset",
     "body": f"{DISCLOSE_AI} Sixty seconds, one sink. Dishes out. Quick wipe, faucet first, "
             "then the basin. Dry the edge so it stays shiny. Done. What's your next 60 "
             "seconds going to be?",
     "hashtags": ["cleantok", "resetwithme", "aigenerated"], "sponsored": False},
    {"pillar": "explainer", "title": "What an under-sink organizer is for",
     "body": f"{DISCLOSE_AI} {DISCLOSE_AFF} Under-sink organizers are two-level racks that "
             "fit around the pipe, so bottles stop falling over. Before you buy, measure the "
             "width and the pipe gap. The listing tells you both. Link in bio.",
     "hashtags": ["cleantok", "organization", "aigenerated"], "sponsored": True},
    {"pillar": "routine", "title": "The 10-minute daily reset",
     "body": f"{DISCLOSE_AI} Ten minutes a day: two for dishes, two for counters, two for "
             "floors, two for clutter, two for the trash. Want it as a printable? It's in my "
             f"bio. {DISCLOSE_AFF}",
     "hashtags": ["cleaningroutine", "cleantok", "aigenerated"], "sponsored": True},
    {"pillar": "fixit", "title": "The doom pile fix",
     "body": f"{DISCLOSE_AI} The doom pile: didn't organize, only moved. Fix it with three "
             "boxes: keep here, goes elsewhere, donate. Five minutes a night. That's it.",
     "hashtags": ["declutter", "cleantok", "aigenerated"], "sponsored": False},
    {"pillar": "studio", "title": "Why Juni says she's AI",
     "body": f"{DISCLOSE_AI} Every video I make says so, because you deserve to know who's "
             "talking. A real person reviews every post before it goes up.",
     "hashtags": ["aicharacter", "behindthescenes", "aigenerated"], "sponsored": False},
]

# --- video pipeline and costs ------------------------------------------------------------

PIPELINE = [
    {"step": "Script", "provider": "Claude (already connected)",
     "cost": "about $0.01 to $0.05 a script (estimate)"},
    {"step": "Character image", "provider": "fal.ai FLUX schnell",
     "cost": "$0.003 per megapixel (fal.ai/pricing)"},
    {"step": "Video clip", "provider": "fal.ai Veo 3.1 Fast (the connector Jackson has)",
     "cost": "$0.10 a second silent, $0.15 with audio: an 8-second clip is $0.80 to $1.20"},
    {"step": "Voice (optional)", "provider": "ElevenLabs",
     "cost": "Starter $6 a month for about 30k credits (sources conflict, unconfirmed)"},
    {"step": "Post", "provider": "Upload-Post to TikTok, AI label ON, after your Preview tap",
     "cost": "Basic $24 a month ($16 billed yearly); the free plan has no TikTok"},
]
PER_VIDEO_USD = [0.85, 1.30]   # clip + image + script (+ voice share): estimate
MONTHLY_USD = [24 + 26, 24 + 6 + 39 + 5]  # Upload-Post + 30 videos (+ voice + models)


def plan(idea: str) -> dict:
    pick = next(n for n in NICHES if n["picked"])
    return {
        "kind": KIND, "department": "AI Influencers", "researched": RESEARCHED,
        "title": f"AI influencer pilot: {CHARACTER['name']} on TikTok ({pick['name']})",
        "builds": [
            f"An original AI character, {CHARACTER['name']}, with a character bible.",
            "Five content pillars and a 30-day calendar (one video a day).",
            "Five products to test with margin math (affiliate, print-on-demand, digital).",
            "Video scripts that say they're AI-made and never claim the character used a "
            "product.",
            "The video pipeline: script, image, clip, optional voice, then Upload-Post.",
        ],
        "runs": [
            "Each morning: draft today's video from the calendar (script, image, clip).",
            "The draft waits in Preview. Nothing posts until you tap it.",
            "On your tap: Upload-Post posts it to TikTok with the AI label ON.",
            "Each evening: read real views, followers and clicks; adjust tomorrow's topic.",
        ],
        "daily_loop": [
            "07:00 pick today's calendar slot and write the script (cited listing facts only)",
            "07:10 make the image and clip (counted against the daily cap)",
            "07:20 run the guardrail review; send to Preview",
            "You tap Post in Preview (or skip it)",
            "Evening: pull real stats; morning brief tells you what happened",
        ],
        "niches": NICHES, "character": CHARACTER, "pillars": PILLARS,
        "calendar": calendar(), "products": PRODUCTS, "later": LATER,
        "scripts": SCRIPTS, "pipeline": PIPELINE,
        "cost": {"monthly_usd": MONTHLY_USD,
                 "basis": "ESTIMATE: Upload-Post Basic $24 + 30 clips at $0.85 to $1.30 + "
                          "optional ElevenLabs $6 + models about $5. Vendor prices change: "
                          "check before paying.",
                 "per_unit": {"per_video_usd": PER_VIDEO_USD,
                              "basis": "ESTIMATE from fal.ai and ElevenLabs list prices"}},
        "caps": {"daily_usd": 3, "monthly_usd": 75},
        "risks": [
            "Upload-Post's free plan can't post to TikTok: Basic ($24/mo) is needed.",
            "Upload-Post's support for TikTok's AI-label toggle isn't confirmed in their docs: "
            "Jackson also writes 'AI-generated' in every caption and says it in the video.",
            "TikTok Shop affiliate needs a verified adult: an AI character can't pass identity "
            "checks, so you'd be the verified person (later, at 1,000+ followers).",
            "Amazon withdraws an Associates application without 3 qualified sales in 180 "
            "days: apply once the account has some traction, not on day one.",
            "Small accounts often get few views: the kill rule stops the pilot if it doesn't "
            "move.",
            "AI-made product demos are a grey area: Juni explains listings and never shows "
            "herself using a product.",
        ],
        "platform_rules": [
            {"rule": "Label realistic AI content; TikTok may auto-label C2PA content",
             "source": "https://support.tiktok.com/en/using-tiktok/creating-videos/ai-"
                       "generated-content"},
            {"rule": "Undisclosed realistic synthetic media is a violation; no synthetic "
                     "public figures endorsing anything",
             "source": "https://www.tiktok.com/community-guidelines/en/integrity-authenticity/"},
            {"rule": "Turn on the commercial content disclosure for posts that promote a "
                     "product",
             "source": "https://www.tiktok.com/legal/bc-policy"},
            {"rule": "FTC: virtual influencers are endorsers; never imply the character used "
                     "the product",
             "source": "https://www.govinfo.gov/content/pkg/FR-2023-07-26/html/2023-14795.htm"},
            {"rule": "FTC: put the disclosure in the post itself, not only the bio or buried "
                     "in hashtags",
             "source": "https://www.ftc.gov/business-guidance/resources/disclosures-101-"
                       "social-media-influencers"},
            {"rule": "Amazon: disclose near the link (for example #ad or #CommissionsEarned)",
             "source": "https://affiliate-program.amazon.com/help/node/topic/GPXFHVYZMTGPUMPE"},
            {"rule": "No AI voices in TikTok Shop LIVE streams",
             "source": "https://www.socialmediatoday.com/news/tiktok-bans-ai-generated-"
                       "voices-in-shopping-livestreams/822977/"},
        ],
        "kill_rule": {"zero_sales_after_days": 30,
                      "words": "Stop after 30 days if there's no sale, or if spend reaches the "
                               "$75 monthly cap first. Review at day 14: under 1,000 total "
                               "views means change the niche or the format."},
        "scope": [
            "Draft one TikTok video a day for Juni from the 30-day calendar.",
            "Spend on video generation only, inside the daily and monthly caps.",
            "Post only when you tap Post in Preview; AI label on every post.",
        ],
        "first_live": "Day 1: '60-second sink reset' (no product, no link), waiting in "
                      "Preview for your tap.",
        "channels": ["tiktok"],
        "steps": [
            {"kind": "research", "title": "Pick real listings for this week's explainers",
             "params": {"terms": ["under sink organizer", "drawer dividers"]}},
            {"kind": "social_post", "title": "Day 1 video: 60-second sink reset",
             "params": {"channel": "tiktok", "brief": SCRIPTS[0]["body"]}},
        ],
    }


# --- the Needs List ----------------------------------------------------------------------

def needs() -> list[dict]:
    from .idea_launch import RAILWAY_STEPS, need

    return [
        need("tiktok-account", "account", "Create Juni's TikTok account",
             "Juni posts from her own account, not yours.", "TikTok",
             "https://www.tiktok.com/signup", "Free", (0, 0), [
                 "On your phone, sign out of your own TikTok (Profile, menu, Settings, Log "
                 "out) or use Add account.",
                 "Tap Sign up and use a new email you control (not your personal one).",
                 f"Pick the name {CHARACTER['name']} and a handle such as "
                 f"{CHARACTER['handle_ideas'][0]} (any free handle works).",
                 "In the bio write: 'AI-generated character. Tips by an AI, posted by a "
                 "human.'",
                 "Settings, Account: switch to a Business account (it allows a link in bio "
                 "sooner). Keep the password in your own password manager: never send it to "
                 "Jackson.",
                 "Press Done here. Jackson checks it once Upload-Post is linked (next rows).",
             ], check={"kind": "uploadpost_profile", "platform": "tiktok"},
             fix="Link the account in Upload-Post (row 3)."),
        need("uploadpost-plan", "purchase", "Upload-Post Basic plan",
             "The free plan can't post to TikTok.", "Upload-Post",
             "https://www.upload-post.com/pricing/", "Basic", (16, 24), [
                 "Open upload-post.com/pricing and pick Basic ($24 a month, or $16 a month "
                 "billed yearly; prices from their page on 2026-12-10, check before paying).",
                 "Create the account with your email and pay with your card. Jackson never "
                 "sees or handles payment.",
                 "Press Done here. Jackson checks the plan with the key in row 3.",
             ], check={"kind": "connector", "connector": "social"},
             source="https://www.upload-post.com/pricing/"),
        need("uploadpost-key", "key", "Connect Upload-Post and link TikTok",
             "This is how an approved post actually goes out, with the AI label on.",
             "Upload-Post", "https://app.upload-post.com/", "Included in Basic", None, [
                 "Sign in at app.upload-post.com.",
                 "Open API Keys, press Generate New API Key, copy it (keep it secret).",
                 "Open Manage Users, press Create Profile, name it juni.",
                 "Next to TikTok press Connect and sign in with Juni's TikTok (row 1).",
                 "In Railway add UPLOADPOST_API_KEY (the key) and UPLOADPOST_USER (juni).",
                 *RAILWAY_STEPS[1:],
             ], railway=["UPLOADPOST_API_KEY", "UPLOADPOST_USER"],
             check={"kind": "uploadpost_profile", "platform": "tiktok"},
             source="https://docs.upload-post.com/guides/authentication"),
        need("fal-key", "key", "fal.ai key (images and video clips)",
             "Makes Juni's image and the daily clip. Charged per clip; Jackson keeps it "
             "inside the caps you approve.", "fal.ai", "https://fal.ai/dashboard/keys",
             "Pay as you go: add $10 of credit to start", (26, 39), [
                 "Sign in at fal.ai (GitHub or Google sign-in works).",
                 "Open Billing and add $10 of credit (your card; Jackson never pays).",
                 "Open fal.ai/dashboard/keys, press Create Key, copy it (it's shown once).",
                 "In Railway add FAL_KEY with that key.",
                 *RAILWAY_STEPS[1:],
             ], railway=["FAL_KEY"], check={"kind": "connector", "connector": "video"},
             source="https://fal.ai/pricing"),
        need("claude-key", "key", "Claude key (scripts and planning)",
             "Writes the scripts and the plan. You probably have this already.", "Anthropic",
             "https://console.anthropic.com/settings/keys", "Pay as you go", (2, 5), [
                 "If Connections already shows Claude as LIVE, just press Done.",
                 "Otherwise: console.anthropic.com, Settings, API Keys, Create Key, copy it.",
                 "In Railway add ANTHROPIC_API_KEY.", *RAILWAY_STEPS[1:],
             ], railway=["ANTHROPIC_API_KEY"], check={"kind": "connector",
                                                      "connector": "models"}),
        need("link-in-bio", "account", "Link-in-bio page",
             "One page for the printable, the affiliate picks and the disclosure.",
             "Beacons (free) or Linktree (free)", "https://beacons.ai/",
             "Free plan (Beacons takes 9% of sales on free; Linktree free 12% on digital)",
             (0, 0), [
                 "Sign up at beacons.ai (or linktr.ee) with the same email as Juni's TikTok.",
                 "Name the page after Juni. Add the line: 'AI-generated character. Some links "
                 "are affiliate links: I earn a commission.'",
                 "Publish it, copy its public address (https://...).",
                 "Paste the address in the box on this row and press Done. Jackson opens it "
                 "to check it's live.",
                 "Later: add the address to Juni's TikTok bio.",
             ], check={"kind": "url"}, value_label="the page's public address (https://...)",
             source="https://help.beacons.ai/en/articles/4700289"),
        need("elevenlabs", "key", "ElevenLabs voice (optional)",
             "A consistent voice for Juni. Optional: Veo clips can carry audio.",
             "ElevenLabs", "https://elevenlabs.io/app/settings/api-keys", "Starter",
             (5, 6), [
                 "Sign up at elevenlabs.io and choose Starter (about $6 a month; check the "
                 "price on their page).",
                 "Create an original voice from the Voice Library or Voice Design. Never clone "
                 "a real person's voice.",
                 "Developers, API Keys, Create, copy it.",
                 "In Railway add ELEVENLABS_API_KEY.", *RAILWAY_STEPS[1:],
             ], railway=["ELEVENLABS_API_KEY"], check={"kind": "connector",
                                                       "connector": "voice"},
             required=False, source="https://elevenlabs.io/pricing"),
        need("amazon-associates", "account", "Amazon Associates (optional, apply at week 3)",
             "Earns 3 to 4.5% on the gadget explainers.", "Amazon",
             "https://affiliate-program.amazon.com/", "Free", (0, 0), [
                 "Wait until Juni has posted for about 2 to 3 weeks: Amazon withdraws an "
                 "application without 3 qualified sales in 180 days.",
                 "Open affiliate-program.amazon.com and press Sign up.",
                 "Add Juni's TikTok and the link-in-bio page as your websites.",
                 "Copy your tracking ID (it ends in -20).",
                 "Type it on this row and press Done (it's public, not a key). Jackson checks "
                 "only its format: Amazon has no free check.",
             ], check={"kind": "format", "regex": r"[a-z0-9][a-z0-9-]{1,40}-2[0-9]",
                       "what": "an Amazon tracking ID", "example": "for example juni0f-20",
                       "limit": "Format only: Amazon has no public check."},
             value_label="your tracking ID (ends in -20)", required=False,
             source="https://affiliate-program.amazon.com/help/node/topic/G8TW5AE9XL2VX9VM"),
        need("gumroad", "account", "Gumroad for the printable (optional)",
             "Sells the cleaning schedule bundle Jackson makes.", "Gumroad",
             "https://gumroad.com/", "Free (10% + $0.50 per sale)", (0, 0), [
                 "Sign up at gumroad.com.",
                 "Leave the product empty: Jackson drafts the printable and its page for your "
                 "approval first.",
                 "Copy your public profile address (https://yourname.gumroad.com).",
                 "Paste it here and press Done. Jackson opens it to check.",
             ], check={"kind": "url"}, value_label="your Gumroad profile address",
             required=False, source="https://gumroad.com/pricing"),
        need("printify", "account", "Printify for the mug and tee (optional)",
             "Print-on-demand: no stock, the base cost is billed only when someone orders.",
             "Printify", "https://printify.com/", "Free", (0, 0), [
                 "Sign up at printify.com and connect your Shopify store when it asks.",
                 "Don't publish any product: Jackson drafts the designs for your approval.",
                 "Press Done. (Jackson has no Printify connection yet, so this row isn't "
                 "checked automatically.)",
             ], required=False, source="https://printify.com/pricing-3/"),
    ]


# --- on approval: the persona and the first drafts (all waiting for Preview) -------------

def on_approved(db, tenant_id, user_id, kit: dict, business_id) -> dict:
    """Create Juni (a fictional, disclosed persona) and draft the week-1 videos' captions.
    Every draft goes through the content review; none is approved or posted here."""
    from sqlalchemy import select

    from .content import review
    from .models import ContentItem, Persona

    p = db.scalar(select(Persona).where(Persona.tenant_id == tenant_id,
                                        Persona.name == CHARACTER["name"]).limit(1))
    if p is None:
        p = Persona(tenant_id=tenant_id, business_id=business_id, name=CHARACTER["name"],
                    kind="virtual_influencer", fictional=True, bio=CHARACTER["what"],
                    brand_bible={k: v for k, v in CHARACTER.items() if k not in (
                        "disclosure", "do_not_impersonate")} | {"pillars": PILLARS,
                                                                "banned_topics": True},
                    disclosure=CHARACTER["disclosure"], do_not_impersonate=[])
        db.add(p)
        db.flush()
    persona = {"kind": p.kind, "fictional": True, "disclosure": p.disclosure,
               "do_not_impersonate": [], "brand_bible": p.brand_bible}
    ids = []
    for s in SCRIPTS:
        item = {"channel": "tiktok", "title": s["title"], "body": s["body"],
                "hashtags": s["hashtags"], "sponsored": s["sponsored"], "assets": []}
        rv = review(item, persona)
        c = ContentItem(tenant_id=tenant_id, business_id=business_id, persona_id=p.id,
                        launch_id=__import__("uuid").UUID(kit["launch_id"]),
                        channel="tiktok", kind="script", title=s["title"], body=s["body"],
                        hashtags=s["hashtags"], sponsored=s["sponsored"], assets=[],
                        status="in_review" if rv["passed"] else "draft", review=rv)
        db.add(c)
        db.flush()
        ids.append(str(c.id))
    return {"persona_id": str(p.id), "content_ids": ids,
            "note": "Week-1 drafts wait in Preview. The video clip for each is made only "
                    "when you open it there (cost shown first)."}


def week_brief(start_day: int = 1) -> str:
    """The brief for one week of the calendar (the daily loop's input)."""
    days = [d for d in calendar() if start_day <= d["day"] < start_day + 7]
    lines = [f"Day {d['day']}: {d['pillar']}: {d['topic']}"
             + (" (promo: add the affiliate disclosure next to the link)" if d["promo"] else "")
             for d in days]
    return ("Write one 15 to 30 second TikTok video script per line, in Juni's voice. Every "
            f"script starts with '{DISCLOSE_AI}'. Juni never says she owns, used or tried a "
            "product, makes no income claims, no testimonials or ratings, and only states "
            "facts from a product's listing. Promo lines also include: "
            f"'{DISCLOSE_AFF}'.\n" + "\n".join(lines))


def on_ready(db, tenant_id, user_id, kit: dict, business_id) -> str | None:
    """ADR-218: setup is green: the daily loop's first real job drafts the week's videos
    from the calendar (a worker job, inside the launch's caps). The drafts wait in Preview
    and go out in the weekly batch Steady approves in one tap (ADR-219)."""
    import uuid as _u

    from .runs import create_run

    pid = (kit.get("started") or {}).get("persona_id")
    if not pid or not kit.get("launch_id"):
        return None
    run, _ = create_run(db, tenant_id, user_id, {
        "type": "EXECUTE", "business_id": business_id,
        "objective": f"{CHARACTER['name']}: draft week 1 from the calendar",
        "idempotency_key": f"influencer-week-{kit['id']}-1"},
        launch_id=_u.UUID(kit["launch_id"]),
        first_task={"kind": "content_generate", "title": f"Draft {CHARACTER['name']}'s week",
                    "tool_scope": [], "input": {"channel": "tiktok", "persona_id": pid,
                                                "brief": week_brief(1), "count": 7,
                                                "business_id": str(business_id)}})
    return str(run.id)


# --- guardrails used by content.review for virtual influencers ---------------------------

AFFILIATE_DISCLOSURES = ("#ad", "#sponsored", "paid partnership", "advertisement",
                         "#commissionsearned", "affiliate link", "i earn a commission")
OWNERSHIP = re.compile(r"\b(i|i've|i have|i've been|we)\s+(own|owned|use|used|using|tried|"
                       r"bought|buy|love using|swear by)\b|\bmy (favorite|go-to|holy grail)\b"
                       r"|\bchanged my life\b|\bworks for me\b")
INCOME = re.compile(r"\b(make|made|earn|earned|earning|making)\s+\$?\d|\bpassive income\b|"
                    r"\bget rich\b|\bquit your job\b|\bside hustle that pays\b|\$\d[\d,]*\s*"
                    r"(a|per)\s*(day|week|month)")
TESTIMONIAL = re.compile(r"\b(customers? (say|love)|real review|verified buyer|5[- ]stars?|"
                         r"★★★★★)")
TOPICS = re.compile(r"\b(stocks?|crypto|bitcoin|invest(ing|ment)?|trading|cure[sd]?|"
                    r"diagnos\w*|disease|vaccine|weight loss|election|democrat|republican|"
                    r"senator|president)\b")
EXPLICIT = re.compile(r"\b(nsfw|nude|nudity|explicit|onlyfans|xxx|18\+)\b")


def guardrail_problems(full: str, sponsored: bool, banned_topics: bool = False) -> list[str]:
    """Extra checks for AI characters (ADR-216). `full` is lowercased caption + hashtags.
    `banned_topics` (ADR-219): the standing approval's off-limits topics, for characters
    whose brand bible lists them (the pilot's Juni), not every AI character."""
    out = []
    if sponsored and not any(d in full for d in AFFILIATE_DISCLOSURES):
        out.append("promo post needs an affiliate disclosure near the link (e.g. '#ad: "
                   "affiliate link, I earn a commission')")
    if OWNERSHIP.search(full):
        out.append("an AI character can't say it owns, used or tried a product")
    if INCOME.search(full):
        out.append("no income or money-making claims")
    if TESTIMONIAL.search(full):
        out.append("no testimonials, reviews or star ratings")
    if banned_topics and TOPICS.search(full):
        out.append("off-limits topic for this character (finance, medical or politics)")
    if EXPLICIT.search(full):
        out.append("explicit content isn't allowed")
    return out

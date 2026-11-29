# ADR-077: What is LIVE shows on Connections, in the City and on the morning page

## Context
Steady connected Shopify (drafts only), YouTube and Follower analytics. He wants to see them as LIVE wherever he looks.

Two gaps:
- **Follower analytics read LIVE too early.** It showed LIVE as soon as `PLATFORM_ANALYTICS` was set, even when no platform it reads had its keys.
- **Status was missing in two places.** The City and the morning page showed no connection status at all.

## Decision
- **Follower analytics is LIVE only when a platform it reads is really configured.**
  - YouTube needs `YOUTUBE_API_KEY` + `YOUTUBE_CHANNEL_IDS`; Instagram needs `META_ACCESS_TOKEN` + `INSTAGRAM_USER_IDS`; TikTok needs `TIKTOK_DISPLAY_TOKEN`.
  - Its note reads, for example: "reads YouTube; not connected: Instagram (META_ACCESS_TOKEN + INSTAGRAM_USER_IDS); TikTok (TIKTOK_DISPLAY_TOKEN)". It shows names only, never values.
  - With no platform ready it is MOCK, and it lists the first enabled platform's missing variables.
  - Connectors can now carry a `check()` for readiness that is more than "these variables are set".
- **Shopify** says "drafts only: nothing is published without your approval".
- **The City.** The owner's snapshot gains `connected`: the connectors that are LIVE now (configured, and the last test did not fail).
  - The HUD shows them as a small LIVE list under the stats, on desktop and phone.
  - A client share link never gets it.
  - The line panels now use each connector's real last test, so a failed test shows ERROR there too.
- **The morning page and email** start with "CONNECTED (LIVE): …". This covers the console's "This morning's page", the morning email and the email preview.

## Consequences
- Screenshots: `docs/city-shots/23-live/`.

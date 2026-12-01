# ADR-100: Live tile warnings name only what is missing, and never go stale

## Context
Steady asked whether the YOUTUBE_CHANNEL_IDS and RESEND_API_KEY tile warnings were stale.
Two real problems:
- The YouTube tile said "set YOUTUBE_API_KEY and YOUTUBE_CHANNEL_IDS" whenever either was
  missing, so with the API key already set (clip scouting LIVE) it still named the key.
  The Resend tile named RESEND_FROM too, though reading delivery stats needs only the key.
- MOCK and ERROR tiles were cached like LIVE ones (10 minutes), so a passing hiccup or a
  just-fixed setting kept showing the old warning.

## Decision
- The YouTube tile names only the missing variable(s); when only YOUTUBE_CHANNEL_IDS is
  missing it says what the value is (your channel ids, comma-separated). Resend needs only
  RESEND_API_KEY for stats.
- Only LIVE tiles are cached; MOCK and ERROR tiles are re-read on every load.

## Consequences
If YOUTUBE_CHANNEL_IDS and RESEND_API_KEY are set in Railway, the tiles turn LIVE on the
next load after the deploy; if they still say MOCK, that variable truly isn't set.

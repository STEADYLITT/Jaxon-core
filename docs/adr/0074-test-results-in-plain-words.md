# ADR-074: Connection test results in plain words; the phone Replay button clear of the HUD

## Context
- Steady pressed **Test** on Follower analytics and saw "accounts [object Object] · not read [object Object]".
- On a phone, the City's "Replay 24h" button sat on top of the stats strip.

## Decision
- **Readable test results.** The Follower analytics test now returns plain lines:
  - each account it read, for example "YouTube @steady: 1,200 followers";
  - for each platform it did not read, the reason and the exact variables that would connect it, for example "Instagram: not connected (set META_ACCESS_TOKEN + INSTAGRAM_USER_IDS and add instagram to PLATFORM_ANALYTICS)".
  - Counts are only what the platform reported. The test records nothing.
- **No objects shown raw.** The console turns any test value into words: lists are joined, objects become "name value" pairs, and numbers get thousands separators. "[object Object]" cannot appear for any connector.
- **Phone layout.** On a phone, "Replay 24h" sits below the top HUD. A UI test fails if any control overlaps the stats strip or the waiting-on-your-yes ring.

## Consequences
- Screenshots: `docs/city-shots/20-night-fixes/`.

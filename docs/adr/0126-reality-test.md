# ADR-126: the Reality Test

## Status
Accepted

## Context
Steady: "make the whole build center on a REALITY TEST: prove Jackson can find an
opportunity, build it and sell it with real money coming in." No new features outside it.
Nothing goes public, is posted or charges anyone until Steady presses Approve or Post.

## Decision
Two tracks, both from real rows. Starting is idempotent: on deploy (`REALITY_TEST=0` turns
it off) and from Home ("Start the reality test").

**Track A, Steady Trades University.**
- STU is sold on Whop (Steady's second correction). Each of the week's 7 post drafts ends
  with the purchase link of STU's visible Whop plan, read from the Whop plans API. If there
  are several plans, the cheapest paid one is used; the link is never invented (ADR-127).
- If Whop gives no such link, the drafts end with `[CHECKOUT LINK: PLACEHOLDER ...]`. Post
  refuses a draft that still carries the placeholder. Steady can set or override the link
  on Home; setting it replaces the placeholder in the unposted drafts, and each one is
  reviewed again.
- The Whop backfill brings in STU's sales from before the test. The test counts only
  verified sales recorded after the first full Whop sync. Earlier ones are shown apart as
  "before the test".
- Drafts are written for Facebook. Upload-Post posts text there, but Instagram needs an
  image or a video. A draft's channel can be changed before posting.

**Track B, a new business Jackson picks.**
- `reality.rank` scores the sourced ideas on the Opportunity Board. Points come from: a
  digital product or simple offer; a price in its economics; fits the $20 cap; no ad spend;
  the hands it needs are LIVE (Shopify, Netlify, Upload-Post, Claude); cited sources;
  Jackson's odds.
- An idea with a blocker ranks below every idea without one. Ideas shows the top 3 with
  the reasons and blockers.
- The pick becomes a Business (`source_system=reality_test`, autonomy 1), and Jackson
  prepares, as drafts only:
  - landing copy, claim-checked;
  - a Netlify **draft deploy**. It has its own unlisted preview URL and never becomes the
    site's published version. It is a DRAFT action, allowed at autonomy 1;
  - 3 post drafts carrying the checkout placeholder;
  - a one-page plan: why this idea, the checkout path, what to press, the goal (1 real sale
    in 14 days) and the stop rule (no sale in 14 days, or $20 really spent);
  - a Shopify DRAFT product as its own task. At autonomy 1 it waits for Steady's approval:
    a draft, nobody can buy it.

**Scoreboard.** The REALITY TEST card on Home shows, per track: steps done, posted (only
what Upload-Post confirmed), leads (inbound contacts with a source), real sales and real $
in, and real $ out.
- Sales and $ in count only webhook or API rows from Whop, Shopify or Stripe that have a
  reference; manual and estimate rows don't count.
- $ out is committed spend plus live AI cost for that business's runs.

## Not done (and said so on the card)
- Jackson doesn't read Shopify orders yet, so a Shopify sale needs its order webhook or
  Steady's word.
- No ad spend, no publishing, no posting without Steady's press.

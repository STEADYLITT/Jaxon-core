# ADR-165: Reddit, Discord and Telegram posts wait in Preview too

## Context
ADR-163 made the posting job refuse any social post Steady hadn't approved word-for-word in
Preview, even inside a Launch. Four kinds of outward post still skipped Preview because
they didn't go through the content pipeline:

- a plan's **Reddit post** (`community_post`, ADR-065), posted straight after the claims check;
- a plan's **Discord/Telegram announcement** (`announce`);
- the **pinned welcome** from `community_setup` (ADR-064);
- the **promo bot**, which posted on its schedule.

Inside a Launch whose social accounts covered the platform, each went out with no per-post
look. Email lists need nothing: Jackson has no list sender (email drafts are Steady's to
load into Instantly, ADR-162).

## Decision
- Content items gain three channels: `reddit`, `discord`, `telegram` (migration 0040). Each
  has its look and limit in Preview (Reddit 40,000, Discord 2,000, Telegram 4,096).
- **Reddit post, announcement and welcome** become one reviewed draft in Preview (kind
  `community_post`, `announce`, `welcome`). The step finishes as "drafted, waiting for
  Steady's look and yes in Preview, then Post". Rules are still read first, pacing still
  holds, the claims check still runs. Where it goes (subreddit, Discord channel, the plan
  step to track) is kept on the draft and survives edits.
- **Post** on one of these runs the same publish task as every post: Preview yes for the
  exact words, stop rule, then a PUBLIC_POST check, then Jackson's own Reddit/Discord/
  Telegram connector posts it. A welcome is pinned. A Reddit post queues the 1-day and
  7-day tracking reads (ADR-065) from the moment it really went out.
- **Promo bot:** each run looks for a Preview yes on its exact words. With none, it makes
  one draft (the same words never make two) and records "waiting for Steady's yes" instead
  of posting. Once he approves, it posts those words on schedule. New or changed words wait
  again.
- The Post reply never says MOCK for these: the platform's own connector posts, and if
  it isn't connected the job fails with the exact key to add.

## Consequences
- Nothing a venture says in public goes out without Steady's word-for-word yes.
- A Launch's plan still runs on its own (rules, pacing, drafting, tracking). Only the
  moment of posting waits for him.
- The owner-made announcement from the community page (ADR-044) is unchanged: Steady writes
  it and approves it in the approvals inbox.

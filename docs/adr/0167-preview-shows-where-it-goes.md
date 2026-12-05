# ADR-167: Preview shows where a community post goes

## Context
After ADR-165, Reddit, Discord and Telegram posts wait in Preview. A card showed the
platform and the words, but not the destination: which subreddit, which Discord channel,
whether the post gets pinned, whether the promo bot repeats it. Steady should see exactly
where his yes sends the words.

## Decision
- Each Preview item carries `where`, in plain words, built from the target saved on the
  draft:
  - `r/learnprogramming`
  - `#welcome on Discord (pinned)`
  - `the Discord announcements channel`
  - `the Telegram chat (every bot run)`
- Other posts carry no `where`.
- The card shows **Goes to: …** right under its header.

## Consequences
- No change to what posts or when. It only shows more of what Steady approves.
- Screenshots: `docs/console-shots/167-where/`.

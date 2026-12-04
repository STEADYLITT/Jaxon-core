# ADR-163: The Preview yes is checked at the moment of posting

## Context
ADR-161 made **Post now** require the Preview yes for the exact words. Two paths still
skipped that check:
- the **Schedule** endpoint;
- the worker's `content_publish` task. Inside a Launch, it posted reviewed content without
  any per-post look.

## Decision
- `content_publish` refuses to post unless the Preview yes matches the words being posted
  (`review.preview.hash == sha256(body)`). The refusal says: "approve these exact words in
  Preview first". This holds inside a Launch too. The Launch still saves the per-post
  approval, but never the look.
- **Schedule** refuses with `409 preview_first` until previewed. It refuses email drafts
  with `409 email_is_yours`, because Jackson never sends email.

## Left as is (listed for Steady)
These write and post in one step. They only run when Steady ticks them in a Launch (the live
Launch settings can't be read from here):
- Reddit community posts (member growth);
- Discord and Telegram announcements and bot posts;
- Launch email lists.

Moving them to draft-then-Preview is the next change if Steady wants those channels on.

## Tests
- The Launch publish test runs both ways: it posts once previewed and fails with the Preview
  reason without it.
- The Schedule tests preview first.

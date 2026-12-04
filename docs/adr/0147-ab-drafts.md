# ADR-147: Stronger post drafts with an A/B variant per draft

Status: accepted (Dec 5)

## Context
STU's week of posts and Track B's 3 posts were one block of text each from a generic prompt;
Track B posts always carried the PLACEHOLDER even when the business already had a link.
There was no way to test two angles.

## Decision
- `copywriting.py` builds every STU / Track B post from four parts, in two versions (A and B,
  different angles): **hook** (first line, under 90 characters, specific), **body** (one
  useful thing, the offer in plain words, the price if known), one shared **call to action**,
  and the **real checkout link added by code** (the model is told not to write links). No
  real link yet → the marked PLACEHOLDER, which still blocks Post.
- A rule-only quality list (no model cost) per version: hook, offer (+ price), call to
  action, real link, length, claims. Shown on the post card as ✓ / ✗ in plain words.
- `content_items.ab` (migration 0038) keeps version B's full text, both angles and checks.
  **Use B** (`POST /content/{id}/use-variant`) swaps the versions; like any edit it clears
  an approval and re-reviews, so nothing unapproved can go out. Swapping back restores the
  exact words. When the real checkout link arrives, it goes into both versions.
- Weekend posts and offer emails (`drafting.write`): Claude writes A and B in one call; both
  must pass the same quality gate or B isn't offered. B is shown on the approval card and
  saved on the post item.
- Track B uses the idea's own test offer (ADR-146) and the business's real checkout link
  when one exists.

## Consequences
- Same number of model calls for STU and drafting; Track B adds one small call for posts.
- The result of A vs B is read from the posts' real stats; nothing is posted automatically.

# ADR-169: an announcement's approval shows every word

## Context
The Community page's **Announce** (ADR-044) posts one message to Discord or Telegram after
Steady's yes in the approvals inbox. That approval showed only the first 120 characters,
so for a longer announcement Steady said yes to words he hadn't seen.

## Decision
- The approval shows the whole announcement.
- It is `always_ask`.
- The promo bot's policy line also carries the full text. Its words were already approved
  in Preview (ADR-165).

## Consequences
- Every approval for a public post or an email now shows the exact, complete text
  (ADR-163 to ADR-169).

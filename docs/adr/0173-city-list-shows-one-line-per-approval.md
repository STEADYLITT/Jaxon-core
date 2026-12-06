# ADR-173: the City's list and ticker show one line per approval

## Context
ADR-166 to ADR-172 made approvals carry the whole text: full emails, recipient lists,
refund reasons and publish details. Two places in the City printed that text whole:
- the phone list's "Steady's inbox";
- the ticker line "Needs approval: …".
A week-plan email turned one list item into a page of names, and the ticker into a wall.

## Decision
- `headline(text)` takes the first non-empty line, cut to 140 characters, and ends it with
  "…" when anything was left out.
- The phone list and the ticker use it.
- The inbox panel, where Steady approves, still shows every word, as do the console's
  approvals and its "Approve this?" check.

## Tests
- vitest:
  - a one-line approval is unchanged;
  - a long one shows its first line with "…";
  - a very long first line is cut to 140 characters;
  - the ticker line stays one line.
- City browser tests for the inbox and list pass.

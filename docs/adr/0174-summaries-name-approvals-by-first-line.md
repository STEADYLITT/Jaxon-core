# ADR-174: summaries name an approval by its first line

## Context
Two server-side summaries cut an approval's text at a fixed length:
- Jarvis's "waiting on you" list (90 characters);
- a run's "why it was allowed" line (120 characters).
Approvals now carry whole emails and reasons (ADR-166 to ADR-172), so those cuts landed
in the middle of the text and pulled line breaks into one-line summaries.

## Decision
`governance.headline(text, limit)` returns the approval's first line, cut to `limit`, with
"…" when anything was left out. Jarvis and the run summary use it, matching the City
(ADR-173). The approval itself keeps every word.

## Tests
test_governance: a one-line approval is unchanged, a long one shows its first line, and
an over-long first line is cut. The Jarvis, operating and company-day suites pass.

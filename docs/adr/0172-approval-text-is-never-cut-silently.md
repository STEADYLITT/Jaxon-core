# ADR-172: approval text is never cut silently

## Context
`request_approval` stored only the first 5,000 characters of an approval's text. A
week-plan email lists its real recipients before the email itself, so for a large group
the email's words could fall past the cut. Steady would approve an email he couldn't
read in full.

## Decision
- An approval keeps up to 100,000 characters (the column is `text`), so the whole email,
  post or plan is shown.
- Anything longer ends with a plain "[CUT: N more characters are not shown. Reject this
  and ask for a shorter version.]" instead of stopping mid-word.
- The fingerprint was always computed from the full text, so the yes is still bound to
  every word.

## Tests
test_governance:
- a 300-recipient email's approval ends with the email's last line;
- text over the limit says it was cut.

# ADR-149: The nightly self-report on Home

## Context
Steady asked: each morning, Home shows what Jackson did overnight, what it spent, and the
one thing Steady must do.

## Decision
- `jackson_api/overnight.py` `report(db, tenant, tz)` counts real rows in the window
  "8 PM on the day before today" in Steady's own time zone (the Console sends the browser's
  zone; the morning email uses `BRIEF_TZ` if set, else UTC):
  - jobs finished, by kind, in plain words; jobs failed (pointing to More → Safety);
  - new sourced ideas, drafts written, approvals asked;
  - what went out for real (posts, emails) and, separately, MOCK practice runs;
  - AI spend from the model bills (real calls only; MOCK calls are counted, cost $0).
- The one thing: the next step only Steady can do (ADR-140's `next_action`), else the
  approvals waiting on him, else "Nothing. Jackson can carry on by himself today." It links
  straight to where to do it.
- A quiet night says so ("Quiet night: Jackson didn't run anything.") instead of filler.
- Home shows it first (`#night49`), above the Reality card. The morning email starts with an
  OVERNIGHT section with the same words.

## Rule Zero
Nothing estimated, nothing invented: every number is a count or sum of rows in the window.
No new data is stored.

## Tests
`tests/test_overnight.py`: the window across time zones and evenings, quiet night, counts
only rows inside the window (an older job is left out), MOCK labelled, spend from live calls
only, the email lines, Home API with `tz`, and the Console card showing first.
Screenshots: `docs/console-shots/149-overnight/`.

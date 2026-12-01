# ADR-097: QA pass: a crawl of the console and every City panel, and Jarvis-clean fixes

## Context
Steady asked for a QA pass over the whole console and City, desktop and phone, fixing
every bug and clutter issue found.

## Decision
`tests/test_qa_crawl.py` (kept as a regression test) signs in with real seeded rows and:
- loads the console on desktop and an iPhone 15: no page errors, no failed API calls, no
  sideways scrolling;
- opens every City panel (Jaxon, inbox, factory, board, readiness, live data, work
  timeline, safety) on both: same checks. `QA_SHOTS` saves full-page screenshots.

Both pass. Clutter and bugs fixed from the screenshots:
- Approval drafts lost their line breaks (one run-on block with "---" mid-line): they now
  keep paragraphs in the City inbox and the console.
- Sections with nothing in them (alerts, opportunity board, live visual work, artifacts,
  content) step aside instead of showing "No … yet" boxes; Launches stays (it explains
  how to start one).
- The old Activity column repeated the Work timeline (ADR-093) with raw event text: removed;
  Opportunities takes the full width.
- The 7-day plan folds under one line that shows today's contacts and post; Launch
  readiness steps fold under "Every Launch step".
- Big counts in live tiles use the compact form (1.45M) so tiles stay one line (ADR-092).
- A console section id collided with an existing list id ("live") and blanked the
  dashboard: renamed and now covered by the crawl.

The desktop console page went from 12,838 px to 9,019 px tall with the same information.

## Consequences
The crawl adds about four minutes to the suite (City panels on two devices).

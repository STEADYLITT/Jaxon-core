# ADR-091: The opportunity scan runs for real, now and daily

## Context
Steady: "Jackson mostly sends commands and nothing visibly happens." The scan existed, but
when `APIFY_TOKEN` was set its first act was a SPEND approval for the Google search, so
the whole scan (YouTube, Claude, saving ideas) waited behind that one yes. YouTube was a
single "most viewed in 2 days" list, and the daily scan only ran if Steady switched the
morning brief on.

## Decision
- The scan runs the free, LIVE sources at once: links Steady adds, YouTube search per
  business line (last 7 days, most viewed, real views and views/hour) plus the 2-day top
  list, and R&D's cited research. Claude turns that evidence into ideas; every idea must
  cite a URL from it (Rule Zero, unchanged).
- The paid Google search (Apify) is a separate follow-up task that asks Steady's OK with
  its cap named; once approved it runs inside that cap and Claude reads the new evidence.
- Each scan records its sources by kind and its cost (model usage metered on the task,
  plus the Apify cap when used). `GET /ideas/scans` shows the last three; the console
  (Opportunities) and the City board show them, and the board has "Scan now".
- On every deploy `deploy_init` queues one proof-of-life scan if none started in 24 hours,
  and the daily scan (12:00 UTC, no email) if none is on, when Claude or YouTube is LIVE.
  `AUTO_IDEAS=0` turns this off. Switching the morning brief on replaces the email-less
  daily scan with the one that emails Steady.

## Consequences
One Claude call per scan (standard profile), within the monthly cap and the cost guard
(idea scans are non-essential and wait at 80%). About 1,100 YouTube quota units per scan
(the free quota is 10,000 a day). Nothing is spent on Apify without Steady's OK.

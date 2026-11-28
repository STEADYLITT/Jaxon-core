# ADR-061: Jackson's daily ideas and Opportunities home

## Context
Steady wants a home like his CivicBrain Agency Suite app, copying the layout and none of its mock numbers:
- Jackson's messages
- a daily directive
- KPI tiles
- quick buttons
- an activity feed

R&D should scan every line daily and on demand, and email a morning brief. Rule Zero applies: no fake ideas or numbers.

## Decision
- **The scan** is an `idea_scan` task, done by R&D's "Idea Scout" in the City. It gathers evidence only from what is configured, and every piece keeps its URL:
  - links Steady adds (fetched through the tool gateway)
  - Google search via Apify, one query per line (`APIFY_TOKEN`). This is a capped SPEND, authorized by policy first.
  - YouTube's most-viewed videos of the last 2 days (`YOUTUBE_API_KEY`)
  - opportunities R&D already researched in the last 30 days
- **Turning evidence into ideas.** Claude proposes up to 12 ideas across the lines.
  - Each idea's evidence must be one of the gathered URLs. Others are removed, and an idea left with none is dropped.
  - Unit economics: price, unit cost and units per month. Each input names its source URL or says "assumption". **Monthly profit is computed in code, never by the model.**
  - Each idea carries a probability with its reason, and a next step.
  - Real estate is research only and never gets "Propose Launch".
- **No evidence → no ideas.** The output names the missing keys. A MOCK model → no ideas ("set ANTHROPIC_API_KEY").
- **Storage.** Ideas are saved as `opportunities` with `dedupe_key = idea:<line>:<words>` and `category` = the line, so re-scans refresh them instead of duplicating.
- **Daily schedule.** `POST /ideas/daily {enabled}` starts one long-running "Daily ideas" run, so the worker never creates runs itself.
  - Each scan emails the morning brief and queues the next scan for the next morning (default 12:00 UTC) using `next_attempt_at`.
  - Turning it off cancels the run.
  - On demand: `POST /ideas/scan`.
- **Morning email** (Resend), to the owner who turned it on. It contains:
  - the top 3 ideas with probability, profit when sourced, next step and source links
  - what each department did in the last 24 hours, counted from real task rows
  - the keys that are still MOCK

  Without Resend it is MOCK, and the task keeps a preview of the email.
- **Home.** `GET /jackson/home` returns:
  - **feed:** "New opportunity detected: … X% probability, $Y/month profit potential, N source(s)", plus approvals waiting, failures, and MOCK sources with their keys
  - **directive:** the top idea and its next step, otherwise approvals, otherwise the first missing key
  - **tiles:** revenue this month (empty with no source), AI models, properties researched, sourced ideas
  - **ideas** and **activity**, from real events
- **Console.** A Jackson section at the top of the console:
  - Scan now
  - a Morning scan + email switch
  - quick links: Tasks, Calendar (launches), Analytics, Live Data (the City)
  - idea cards with evidence links, Simulate / Plan (real commands, routed) and Propose Launch (the existing Launch approval)
- **City.** A holographic Opportunities board on the plaza shows the top 5 ideas (owner view only; never in a client link). Clicking it opens Jackson's home.

## Proof
`docs/city-shots/8-ideas/`: Jackson's home (desktop and phone) and the plaza board.

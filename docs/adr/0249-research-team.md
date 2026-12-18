# ADR-249: The Research team (the Research leg), switched off

## Context
Steady's plan for Jackson's seven legs (Dec 17-18): build every leg with all its agents,
each switched off, with a card on Home so he can watch it, then turn them on one at a time.
The org chart's Research leg: a Research Lead and four workers (Trend Scout, Competitor
Watcher, Pain-Point Miner, Idea Scorer), run weekly, not daily, to keep scraping costs down.
"Research finds what people want and scores ideas before money goes in."

Most of the research machinery already exists, so this ADR adds a coordinating layer and
no new scraper: opportunities with cited signals and a transparent score (ADR-023), the
daily idea scans that save ideas as opportunities (ADR-061), web research via Apify with a
cost cap that asks first (ADR-043), clip scouting (ADR-052), marketplace research
(ADR-053), and support tickets whose mood is read by plain word rules (ADR-068).

## Decision
- `research_team.py`: the five agents, each with its job, AI or automation, the env var
  names it would use (the board shows set / missing, never a value) and what it does by
  itself when switched on. All five read and score; none scrapes or calls a paid service.
  - Trend Scout: lists what's rising from research already saved (Google Trends and search
    results files, YouTube / Twitch picks, `search_interest` / `trend_growth` signals on
    ideas), each with its link.
  - Competitor Watcher: lists `competitor_count` / `avg_price` signals and Amazon prices
    from saved marketplace research, each with its link.
  - Pain-Point Miner: counts the complaint words customers actually wrote in the week's
    support tickets (the mood rules of ADR-068). No names or addresses in the output.
  - Idea Scorer: scores each open idea (status new, researching or validated) on demand,
    profit, speed to first sale and fit with Make It Command, Steady Trades University and
    the Replay Trainer, from the idea's own saved numbers. Missing numbers stay missing and
    the score shows its coverage; the ranking weighs coverage in. Jackson's rules are in
    constants (`WEIGHTS`, `PROFIT_FULL_USD`, `EVIDENCE_FULL`). The score is kept on the
    idea's own row (`Opportunity.scores["research_team"]`); status is never touched.
  - Research Lead: the week's top three ideas for Jackson with what the other agents
    found, saved in memory as `research_team:report:<week>` (one per week, a re-run
    supersedes it). Read-only: nothing is launched, bought, posted or sent.
- Switches: MemoryRecord `research_team:switch:<key>`, OFF with no row. Only the owner
  switches (`POST /tenants/{t}/app/research/leg/switch/{agent}`, 403 otherwise, 422 for an
  unknown agent).
- The one scrape step, "Weekly trend pull", has its own switch (`trend_pull`), OFF. It runs
  only in the weekly n8n run, and only with the Lead and the Trend Scout on too and
  APIFY_TOKEN set. It files one Google Trends request (the existing `web_research` task,
  three topic terms, 20 results, capped at Apify's $0.50 minimum) under the owner who
  switched it on. That task asks Steady's OK of the cost every time (`always_ask`) before
  Apify is called. Once per week (idempotency key `research-pull-<week>`).
- `POST /tenants/{t}/app/research/leg/run`: the Lead once, on Steady's press, every reading
  piece over the last 30 days of what's saved, whatever the switches say. It never files a
  pull, so a button press never costs Apify money.
- n8n template `research-run` (Monday 7 AM, `reaches_people: false`) -> new event
  `research.run` -> `research_team.weekly()`: nothing unless the Lead is on, then only the
  pieces whose agents are on, over the last 7 days.
- `GET /tenants/{t}/app/research/leg` and the console card "Research team" on Home: the
  agents and the pull with their switches, keys and needs, the latest top three, the whole
  report, and the "Run research once now" button. Text only. The routes live at the end of
  `routes_research_web.py`.

## What is off
Every agent and the trend pull ship switched off. Nothing scrapes, launches, posts, sends,
spends or creates an account.

## What is missing
- A Claude pass. The org chart has the Lead, the Pain-Point Miner and the Idea Scorer as
  AI; today they are fixed, visible rules (Claude already wrote the ideas in the daily
  scan). Their board label says Automation until a Claude step is added.
- Competitor Watcher: a competitor list and a Meta Ad Library scraper (no Apify actor for it
  is wired) to save competitors' new ads and offers each week.
- Pain-Point Miner: comments and reviews from Steady's posts and pages are not collected
  yet; it reads support tickets only.
- Trend pull: needs APIFY_TOKEN and Steady's OK on each request.

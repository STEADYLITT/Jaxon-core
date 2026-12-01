# ADR-106: The pipeline after EXECUTE

## Context
Steady wants EXECUTE to show a visible pipeline: the idea dispatched to each department;
each department's steps with a real progress bar, status (queued, working, waiting on you,
failed, done), who is on it, started time, and an ETA from real past run times
("estimating" until there is history, never a guess); steps that need him show exactly
what to do; failures show the reason and a Retry; when done it shows LIVE with the real
link and the real sales number once sales data exists.

## Decision
`GET /app/launches/{id}/pipeline` (Ops tab, `#ops/launch/<id>`, refreshed every 8 s):
- one card per department (the step kind's department), with progress = done ÷ total of
  its steps and a state (failed > waiting on you > working > done > queued);
- each step: state from the real step row, who (the agent running the venture), started
  (when the step before it finished, or the approval), and ETA = the median of how long
  that kind of step really took in past launches; no history = "estimating"; finished,
  failed or waiting steps show no ETA;
- WAITING ON YOU cards carry the step's exact ask;
- a failed step shows its error and **Retry** (`POST .../steps/{id}/retry`, owner only):
  the step goes back in the queue and the plan continues inside the same approved Launch;
- LIVE when every step is done or the Launch is completed: the real link (the launched
  site's URL, or a step's own URL) and the sales recorded for that business since the
  approval, or "no sales recorded since it went live yet".

## What really runs end to end today
Course and site builds, Shopify drafts (with `shopify.drafts`), drafts of posts and ads,
and community setup (with Discord/Telegram keys) run. Research needs `APIFY_TOKEN`;
publishing a post needs Upload-Post; live ads need Meta/TikTok; going live on a domain is
its own production approval. Those steps wait and say exactly what is missing.

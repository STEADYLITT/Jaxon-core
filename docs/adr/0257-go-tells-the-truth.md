# ADR-257: GO tells the truth, every count opens its list, no webinar

Date: 2026-12-18. Status: proposed (merge waits on Steady's word).

## Why
Steady's screen walk-through (Dec 18): he hit GO, the card said "Queued", then "Done", and
nothing showed what happened. The counts ("missing", "waiting on you", "switched on") could
not be tapped. The class plan still asked him to pick a webinar tool; he does no webinars.
The no-ad-budget audit launch drafted a LinkedIn post and the draft failed three times on
the content channel check, so the step stopped with nothing saved.

## What changes
- A venture step that stops on Steady's part ends its task as succeeded, so the job read
  "done". `jobs.view` now also returns `needs_you`, `launch_id` and `step`. The GO card says
  "Waiting on you: ..." and links the plan; a finished run says "Done: ..." with the real
  summary and links the plan (and Preview when drafts were made).
- While it runs, the GO card lists the plan's real steps from
  `/app/launches/{id}/pipeline`: done, doing, your part, stopped (with the reason).
- Board launch cards carry `launch_id`.
- Every count on the Command and CEO boards opens its list (Preview, Approvals,
  Connections, Real estate, the leg tiles, the agents panel). All missing keys are listed.
- The class plan drops the webinar: a free recorded lesson plus a replay drill. Plan ideas
  Steady has not executed follow the plan as it is now.
- `linkedin` is a draft channel (migration 0046). Drafts still wait in Preview; nothing is
  posted without his press.

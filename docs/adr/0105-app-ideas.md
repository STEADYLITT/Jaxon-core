# ADR-105: The Ideas tab: buckets, honest estimates, and EXECUTE

## Context
Steady wants ideas sorted Pending / Executing / Completed / Rejected, and tapping one to
show Jackson's analysis, the estimated profit as a range with its assumptions and sources
(never a made-up single number), the cost to execute, the risks and the departments, then
one EXECUTE button through approvals and caps, and Reject.

## Decision
- `GET /app/ideas` buckets each sourced idea from its own status and its Launch: no Launch
  or a proposed one = Pending; active/paused = Executing; completed = Completed; the idea
  rejected or its Launch rejected/revoked/killed = Rejected.
- `GET /app/ideas/{id}`:
  - analysis: thesis, the model's probability with its reason, the cited sources;
  - **ESTIMATE profit range**: from the idea's own inputs. Inputs Jackson sourced stay
    fixed; each input marked "assumption" moves ±50%. The card lists both. No inputs = "no
    estimate yet";
  - cost to execute: the plan's proposed cap and days (ESTIMATE), with the note that
    spending stops at the cap and the monthly AI budget;
  - risks: the probability, unsourced inputs, steps blocked on a connection (from Launch
    readiness), steps only Steady can do, research-only lines;
  - departments: each step with its department and readiness (READY / DRAFTS ONLY /
    BLOCKED / YOU).
- **EXECUTE** (`POST /app/ideas/{id}/execute`, owner only) is Steady's one Launch approval:
  the plan becomes a Launch if it isn't one yet, and is approved with the proposed scope and
  cap through the same `approve_proposal` path as the Launch screen. Already executing = 409.
- **Reject** sets the idea to rejected. Fixed on the way: the opportunity status endpoint
  failed for scan-made ideas (their sources are `{url, fact}` evidence, not strings).

## Consequences
The pipeline view after EXECUTE comes in the next PR (ADR-106).

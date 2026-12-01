# ADR-107: The Ops page

## Context
Steady wants one Ops page: every command that went out, what is being worked, what is
built, what is done, what failed, which agents worked on it, and when it started and
finished, filterable.

## Decision
`GET /tenants/{id}/app/ops?status=&q=` (any member; Ops tab when no launch is open):
- one row per real run (newest 60): objective, type, state, created/started/finished,
  error, tasks total/done/failed, the agents that logged events on it, and what it built
  (artifacts by kind, content items by channel and status, Shopify products by status);
- filters: All, Working (queued/running), Waiting on you (waiting_approval), Done
  (succeeded), Failed (failed/canceled), each with its count; free-text search over the
  objective;
- nothing is invented: rows, counts and times come from the run, task, event, artifact,
  content and product tables. Tenant isolation is the same RLS as every other route.

## Consequences
The pipeline view (ADR-106) stays at `#ops/launch/<id>`; `#ops` alone is this list.

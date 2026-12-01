# ADR-093: A live work timeline: what each agent actually did

## Context
Steady: "Jackson mostly sends commands and nothing visibly happens." The City showed
agents moving and the console listed raw event names ("tool.called", "cost.recorded"),
but nowhere said plainly: this agent ran this task, called these tools, spent this, and
here is the result.

## Decision
`GET /activity` builds one row per task from real rows (tasks + City events): the agent,
the task title, start time and duration, each tool call (Claude with its model, LIVE or
MOCK and profile; gateway tools with outcome and time), the cost recorded, the last log
lines (`ctx.log`), and the outcome (the task's own summary, "waiting for your yes", or the
error). Running and waiting work is listed first.

- Console: "Work timeline" on Jackson's home, refreshed every 10 seconds while visible.
- City: "Work timeline →" in the LIVE block opens a panel refreshed every 5 seconds; a
  running task pulses green, a waiting one is gold, a failed one red.
- The old Activity list no longer shows raw `tool.called` / `cost.recorded` lines; they
  live in the timeline with their meaning.

## Consequences
Read-only, no new tables. Gateway-less connector calls (YouTube, Resend) appear through
the agent's log lines, e.g. the scan logs its evidence count by source.

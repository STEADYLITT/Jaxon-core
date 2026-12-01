# ADR-117: Click the monitor; Cancel goes through approvals (City V3, part 6)

## Context
City V3 part 6: click an agent's monitor to see its work up close, and be able to cancel
it, but only through the approvals Steady already uses.

## Decision
- Clicking a monitor on a floor (or "Monitor →" on an agent's panel) opens it big: the
  current task, time on it, the last 12 log lines and recent tool calls, refreshed every 3 s.
- **Cancel this task (asks your approval)** never cancels anything by itself. It files a
  real approval, `production_change`: "Cancel run "<objective>" … every unfinished task in
  it stops", with a red letter flying to the CEO tower. One request per run at a time.
- Approve in the inbox: the run stops the same way a STOP command stops it (every
  unfinished task is canceled, audited as Steady's decision) and the request is marked
  done. Reject: the run carries on untouched.
- No new agent or worker step: the request is a Jaxon Planner task that only ever waits
  for the decision; the worker never runs it. Owner/admin only; viewers get 403.

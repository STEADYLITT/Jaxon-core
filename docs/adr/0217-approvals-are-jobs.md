# ADR-217: Every approval does something

## Context
Steady: "Jackson keeps showing scraped ideas and when I approve, nothing happens." Some
approvals saved a status and stopped there (an agent that had already passed its test, a
pivot pick, a DM's words, a Preview yes); a Launch approval with no pending step queued
nothing. No approval may end in silence.

## Decision
`jackson_api/jobs.py` + `routes_jobs.py` (`GET /tenants/{t}/jobs`, `/jobs/{run_id}`).

1. **Every approval creates a real queued job** (a WorkflowRun with a Task) that the worker
   picks up:
   - work-starting approvals queue their work directly: EXECUTE on an idea and Launch approve
     (`venture_step`; `_run_steps(force=True)` now always queues, even with nothing pending),
     a campaign (`outreach_send`), an agent still to be tested (`agent_eval`), an inbox
     approval (it resumes its own run), a kit approval, a weekly batch (`content_publish` per
     post at its own day);
   - approvals whose effect is immediate queue an `approval_apply` job (agent switched on,
     pivot, say, Preview yes, kit standing approval, weekly batch). The worker reads the
     result back from the database (read-only) and reports what changed, or fails with the
     reason ("the words changed after your yes").
2. **Every answer carries `job`**: `{state queued|running|done|failed|waiting, label, reason}`
   from the run's real task rows. Queued shows "queued for <time>", "paused", or, after 10
   minutes with nobody picking it up, "the worker isn't running: check Health". Failed shows
   the task's error.
3. **Console**: `api()` shows a status chip for any answer with a `job` and follows
   `/jobs/{run_id}` every 3 s until Done or Failed (`console/jobs.js`, `#jobs217`).
4. **Approving an Idea (EXECUTE) also starts its Launch Plan and Needs flow**: the kit is
   created from the idea with the standing approval already given (ADR-219), so the setup
   wizard (ADR-218) appears and the launch's waiting steps resume when setup is green.

## Tests
`tests/test_jobs.py`: approves each type (idea EXECUTE, Launch approve, kit, Preview, weekly
batch, agent) and runs the real worker until the job leaves the queue; every `approval_apply`
kind reports Done or Failed with a reason; a job nobody picks up says so; the jobs API is
tenant-scoped. The pivot, say, campaign and inbox-decision tests assert the `job` too.

## Not changed
Nothing is posted, sent or charged by an approval that wasn't before. Hard stops (global
stop, stop rule, held, PLACEHOLDER, email is Steady's) still refuse first.

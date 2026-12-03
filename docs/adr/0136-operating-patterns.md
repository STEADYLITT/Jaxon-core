# ADR-136: Operating patterns for hands-off work (goal ancestry, wakeups, playbooks)

Date: 2026-12-03. Status: accepted.

## Context
Steady wants Jackson to run without being watched. Two open-source projects show patterns
that help: Paperclip (goal ancestry, atomic task checkout, heartbeat wakeups, revisioned agent
configs with rollback) and Hermes (save a reusable playbook after work that went well). Some
of these already existed in Jackson; this ADR builds the missing ones and records which were
already there.

## Decision
All of this lives in `operating.py`.

- **Goal ancestry.** A run can name a `parent_run_id` (new column, same-tenant check).
  `ancestry(run)` builds the chain mission > Launch > parent runs > this run, using only real
  rows:
  - the business description (first sentence);
  - the approved Launch;
  - parent objectives (up to 5).

  Where it shows up:
  - the planner gets the chain as `why`;
  - Ops cards show "Why: …";
  - `GET /runs/{id}/ancestry` returns it.
- **Atomic task checkout.** Already in place: the worker claims with `SELECT … FOR UPDATE
  SKIP LOCKED` and a lease. The heartbeat extends the lease; an expired lease is reclaimed.
  It is covered by `test_two_workers_never_claim_the_same_task` and the zombie-worker test.
  Nothing changed.
- **Heartbeat wakeups.** Every 15 minutes (`WAKE_SECONDS`) the worker wakes each tenant that
  is not on Global Stop, and does only these things:
  - **Repair:** a run still marked running with no open task, untouched for 10 minutes,
    is closed as its tasks say. It fails if any task failed; otherwise it succeeds.
  - **Nudge:** an approval that has waited over a day gets an `approval.reminder` event on
    Home and in the City, at most once a day per approval.
  - **Wake:** one `agent.wakeup` event per business that has queued work or approvals
    waiting.

  No model calls, no spend, nothing sent. Paused runs and runs waiting on approval are never
  touched.
- **Revisioned agent configs with rollback.** Already in place: every edit to an AgentSpec
  is a new version, activation needs a passing evaluation, and `rollback` goes back one
  version. This PR adds:
  - `GET /agents/{id}/history`: every version and which fields changed;
  - `POST /agents/{id}/restore`: roll back to *any* earlier version that passed its
    evaluation (owner only, audited as `agent.rolled_back`).
- **Playbook memory (Hermes).** When a run finishes, if Steady approved it (an approved
  Launch, or an approval he said yes to inside the run), its successful steps are saved as
  one memory with kind `playbook`:
  - The memory carries the source run, the step kinds and how it was approved.
  - Its key is a hash of the command type and the step kinds, so the same recipe is stored
    once.
  - The worker can only insert memories, so it never overwrites a playbook.

  The planner's normal recall surfaces playbooks for similar commands, and the plan cites
  them. The Brain lists them under "Playbooks", and Ops marks the run "Playbook saved".

## Consequences
- Migration 0036 adds `workflow_runs.parent_run_id` and allows memory kind `playbook`.
- Unapproved runs never become playbooks, so Jackson only reuses what Steady said yes to.
- Saving a playbook runs in a savepoint and cannot fail the run.
- The wakeup reads and repairs only. It never starts paid work by itself.

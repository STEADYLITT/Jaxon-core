# ADR-145: Proposed agents as plain-words cards; one tap approves

Status: accepted (Dec 5)

## Context
The Agent Factory held 15+ proposed agents (the agency-agents import, ADR-137, and Jackson's
own proposals). Approving one meant three steps: open it, run its sandbox test, then activate.
Steady couldn't see what each one would do, what it costs or how risky it is.

## Decision
- `proposals.py` builds a card per proposed agent (newest draft of each name):
  - **What it would do:** its objective, "drafts only", and what it can read (its tools).
  - **Cost:** the account's *real* average model cost per agent run over the last 30 days
    when one exists; otherwise an **ESTIMATE** from the routed model's list price at a
    typical step (3,000 in / 1,500 out tokens). The word ESTIMATE is always shown.
  - **Risk:** low, or medium with the reason (ads, customer email, public posts).
  - **Before it can start:** invalid setup, a tool not granted, or the active-agent cap.
- `POST /agents/{id}/approve` (owner only) is one tap. The gates do not change:
  - blocked → says why, nothing runs;
  - already passed its test → switched on now;
  - otherwise starts the sandbox test (`agent_eval`, carrying `approve_by`) and switches it
    on when the test passes, only if every gate still holds then.
- Settling happens on the **API side** (`settle_approvals`, run when the cards, the City or
  the agents list are read), not in the worker. The worker's database role cannot change
  agents and that boundary stays. Each failed or blocked outcome is audited once per test.
- Shown in Console → More → "Proposed agents" and in the City's Agent Factory panel.
  Activation emits the real `agent.hired` event, so the City's fly-to-floor is from the log.

## Consequences
- An approved agent switches on the next time anyone looks after its test (seconds, in practice).
- Nothing is posted, sent or charged by approving: agents still only make drafts.

# ADR-256: Talking to Jackson gets a real answer to each question

Status: proposed (Dec 18 2026)

## Context

Steady, Dec 18, after using the talk-to-Jackson hologram (ADR-254): "He says the same thing
every time I try to talk to him." The cause: `POST /jarvis/ask` was keyword matching only,
with no model behind it.

- Anything without a keyword ("hey Jackson", "what should I do today") got one fixed
  sentence: "I answer from real data: what's waiting on you, revenue, ...".
- Anything with "doing", "working", "running", "team" or "agents" got the same agent count
  ("7 legs, 47 agents, 0 switched on ...").

So most spoken questions came back with one of two identical lines.

## Decision

- Every question still runs the old keyword lookup first (real rows, board focus, items).
- It then goes to Claude (router profile `fast`) with the facts for that turn: legs and
  agents with what's on, drafts waiting and missing Railway key names (never values), what's
  waiting on Steady, 30-day revenue, active companies, plus the lookup's own result. The
  hologram sends the last 6 turns so Jackson follows the conversation.
- The system prompt keeps him read-only: 1 to 3 spoken sentences, only numbers from FACTS,
  say "I don't know yet" rather than guess, and he can't send, post, spend, switch agents on
  or start anything. Asking still creates no run and no approval.
- Each answer is audited as `jarvis.thought` with model, tokens and USD. Limits:
  `JARVIS_DAILY_ASKS` (default 200 a day) and the monthly AI cap (MODEL_MONTHLY_BUDGET_USD
  or the Safeguards cap). Past either, or with no model connected, he gives the set answer
  and says why in plain words, instead of a canned line that looks like an answer.

## Consequences

- Each spoken answer is one model call. Its cost is in the audit log, not in `model_usage`
  (that table needs a run, and asking must not create one), so the Usage page doesn't show
  it yet.
- Answers need ANTHROPIC_API_KEY (or the router's configured provider) in Railway.
- The look of the board and hologram is unchanged here.

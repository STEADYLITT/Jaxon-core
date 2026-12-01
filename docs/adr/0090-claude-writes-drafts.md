# ADR-090: Claude writes the drafts when Claude is LIVE

## Context
Steady asked why drafts still looked like MOCK with `ANTHROPIC_API_KEY` set. The model
router was already using the key (API and worker share one container and one env), but
the drafts built from real Whop numbers (weekend posts, offer emails, thank-you and
welcome emails) were fixed templates, so they read like placeholders. A Launch post step
that got no item back from a LIVE model was also labelled "[MOCK draft: connect
ANTHROPIC_API_KEY]", which was wrong.

## Decision
- `drafting.write()` asks Claude (profile `fast`) to write the draft from the same facts.
  It keeps the template only when the model is MOCK, the budget is used up, the call
  fails, or Claude's version drops a required fact (codes, dates, names) or makes a
  banned claim. Every approval card says who wrote it.
- The text is recorded once per task (`draft.written` run event) and reused on the re-run
  after Steady's yes, so the approved words are exactly what was approved (the approval
  fingerprint includes the text).
- `/system` adds `claude`: live vs MOCK calls in 24 h, the last live call, cost, drafts by
  Claude vs template, and a plain problem line (key not set, or key set but calls MOCK).
  The console System line shows it.
- Ventures: a LIVE model returning no draft retries instead of writing a MOCK label.

## Consequences
A small model cost per draft (fast profile), inside the existing monthly cap and cost
guard. Nothing is sent or posted: every draft still waits for Steady's yes.

# ADR-124: every click gives visible feedback (no native dialogs)

## Status
Accepted

## Context
Steady clicked APPROVE (Approvals) and EXECUTE (an idea) in the live Console and nothing
happened: no dialog, no change, no error. We reproduced it in a browser that dismisses native
dialogs, as embedded and automated browsers do.

- EXECUTE asked with the browser's `confirm()`. Embedded and automated browsers suppress it,
  so it returns `false` at once and the click silently did nothing.
- Approve had no confirm and no `catch`. Any failed request (409 already decided, 401 expired
  Clerk session, 5xx) was swallowed.
- The City used `window.confirm` too, for Kill agent and for the monitor's cancel request.

## Decision
- Never use `confirm()`, `prompt()` or `alert()`. Use an in-page `<dialog id="ask44">`:
  `ask44()` in the Console and `ask()` from `apps/city/src/lib/ask.ts` in the City.
- After a confirm, the button shows a busy state ("Approving…", "Executing…"), then a toast:
  green with the result, or red with the server's own reason.
- `api()` throws a readable reason (`detail.message`); a 401 says to sign in again.
- An `unhandledrejection` listener shows a red toast, so nothing fails silently.

## Tests
`tests/test_console_actions.py` clicks Approve and EXECUTE end to end at desktop and phone
sizes, with native dialogs dismissed. It asserts the in-page confirm, then "Approved" or the
Ops pipeline, a visible reason on a 409, and that Cancel changes nothing. The City inbox and
monitor tests click the in-page confirm.

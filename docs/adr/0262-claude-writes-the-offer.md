# ADR-262: Claude writes an offer's drafts from the offer's own page

Status: proposed (Dec 31 2026).

## Context

Steady: "Need jackson working on make it command and my entire hub ... It needs to run my
businesses and make money." Adding an offer (ADR-258) filled nine fixed templates with the
few words he typed, so every draft in Preview read like a form. The org-chart workers
(ADR-259) do use Claude, but their pieces stay on the chart and can't be approved or posted.

## Decision

`offer_copy.py`: when Claude is connected, adding or running an offer queues one job.

- It reads the offer's own page (https, public addresses only, text only, 7,000 characters)
  and gives it to Claude as quoted facts, never as instructions.
- One call at the `standard` profile returns the words for all nine pieces, with four
  different angles for the four posts. Code adds the link, the risk line, the email sign-off,
  address and opt-out.
- Fixed checks run on every piece: house rules and claims, no web address, no number that
  isn't in the offer or on its page, no hint at a price that wasn't given, X's length. What
  fails goes back once with the reasons. What fails twice comes from the template, and its
  note says why.
- The job only adds new drafts. The worker still can't change or approve one (ADR-161).
- "Write them again" on the Marketing screen (`POST .../offers/{id}/rewrite`) sets aside the
  drafts he hasn't approved and has new ones written. Approved and posted ones stay.
- Without a key nothing changes: the templates come at once, as before.

Cost: one or two calls an offer, inside the monthly and per-job model caps.

## Not done

- No pictures are made, so Instagram drafts still need one before they can be approved.
- Nothing posts, sends or spends. Steady's approval in Preview stays the gate.

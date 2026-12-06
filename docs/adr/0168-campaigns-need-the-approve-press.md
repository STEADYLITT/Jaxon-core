# ADR-168: a campaign goes out only after Steady's approve press, even in a Launch

## Context
Phase 21 let an active Launch that names an email list send a prepared outreach campaign
(email, SMS or calls) to that list with no per-campaign approval. The send task and the
`campaign_needs_approval` database trigger both accepted the Launch as the yes.

Today the only route that starts a send is Steady's approve press, so nothing used that
path. But it ran against the rule from ADR-163 and ADR-165: nothing goes out without
Steady's yes on the exact words, even inside a Launch.

## Decision
- `crm.send_handler` sends only a campaign that a person approved: status `approved` or
  `sending`, with `approved_by` set. A Launch alone no longer counts.
- Migration 0041 replaces the trigger. A campaign can't become `approved`, `sending` or
  `completed` without `approved_by`, Launch or not.
- A Launch can still own the campaign. Its sends, bounces and complaints still feed the
  Launch's auto-pause and kill rules.

## Consequences
- Every campaign message is seen by Steady, as prepared, before it goes out.
- Nothing changes for campaigns Steady approves today.

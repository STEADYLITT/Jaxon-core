# ADR-157: What to say this week for STU (3 posts, 2 DMs, 1 email, A/B)

## Context
Steady asked for STU conversion help from real Whop and lead data: once a week, a "what to
say today" set of 3 posts, 2 DMs and 1 email, with the real checkout link and A/B
variants, for his approval. The week of 7 STU posts (ADR-126/147) only covered posts, and
nobody was being written to one to one.

## Decision
- New `jackson_api/say_week.py`, task `stu_say_week` ("Conversion Writer", marketing).
  Once a week it writes, in one model call:
  - **3 posts** for today, in 2 days and in 4 days, built like every STU post (ADR-147):
    hook, body, one call to action, and the real checkout link added by code. Version B is
    kept on the post, so **Use B** and **Post now** work as before.
  - **2 DMs** to real groups, picked by rules from real rows, best first: newest leads
    (inbound contacts, last 14 days), lapsed Whop members, members renewing in 7 days, new
    members. With no real person to write to, a DM is for "anyone who replies to a post"
    and says so.
  - **1 email** to leads with an email address. If there are none, it's for past Whop
    buyers, for Steady to send from Whop (Whop gives Jackson no emails). It ends with the
    opt-out line.
  Every DM and email has an A and a B version (different angles), the real link (or the
  marked PLACEHOLDER) and the same rule-only ✓/✗ checks. One claims check covers the
  whole set; if it fails, nothing is saved.
- **Approval:** the posts wait for Post. The DMs and the email wait on Home's new **What to
  say today** card, with **Approve A**, **Approve B** and **Reject** buttons
  (`POST /app/say/decide`, owner only). Approving approves the words only: the decision
  is saved with who and when, plus an audit row, and the text is copied for Steady to
  send. Nothing is sent from Jackson.
  They are deliberately not approval steps of the weekly job: a run waits as a whole for
  a yes, so one unanswered DM would hold next week's set (found by the test).
- **Weekly:** the job queues next week's set 7 days out (13:00 UTC). On deploy it is
  queued once if none was written in the last 6 days. **Write a fresh set now** on the
  card writes one immediately.
- Names (as Whop or the lead form gave them) are shown to the owner only (ADR-098).
- No Claude key: the set is marked MOCK everywhere, with no B versions.

## Not changed
Nothing is posted, sent or charged. No new tables (the set is a `say.week` run event;
decisions are `say.decided` run events). No Railway changes.

## Tests
`tests/test_say_week.py` (9):
- audiences from real rows, including the "no real person" fallback;
- the full set with A/B and the real link, next week queued and nothing held;
- approve B, reject, bad key, audit row, nothing sent;
- a non-owner sees no names and can't approve;
- PLACEHOLDER without a link;
- MOCK without a key;
- no STU means no set;
- queued once on deploy;
- the Home card on desktop and phone, including Approve B from the page.

Screenshots: `docs/console-shots/157-say-today/`.

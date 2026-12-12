# ADR-215: Idea to Launch

> Updated by ADR-217/218/219: the approval is now a standing approval that can be given
> before setup is done (Jackson starts when the last step is green), the Needs List is shown
> one step at a time, and every approval queues a visible job.

## Context
Steady: "I say, Jackson, here's an idea, build it. Jackson comes back and says: create these
five logins, here's each step to get each API key, here's what to purchase. I do what he
needs, I say done, and he gets on it and actually starts doing it. Or Jackson gives me the
idea and tells me what he needs." One loop. Spec: `claude/jackson-idea-to-launch-2026-12-10.md`.

## Decision
`jackson_api/idea_launch.py` + `routes_launchkit.py` (`/tenants/{t}/app/kits`), and the
`IDEAS: GIVE JACKSON AN IDEA` card at the top of "Other businesses" on Home (`console/launch.js`).

1. **Ideas.** A text box ("Build it") and "Jackson, find me an idea", which starts the
   existing Opportunity scan (`POST /ideas/scan`) and lists his sourced ideas with "Plan it"
   (`POST /app/kits/from-idea/{opp_id}`). Real estate ideas stay research only.
2. **Launch Plan** on one page: what he builds and runs, the daily loop, cost a month and
   per unit (ESTIMATES with their basis), risks, platform rules with sources, and a kill rule.
   A specific playbook answers when one matches (ADR-216); otherwise the general plan comes
   from the idea's department and says plainly that step 1 is research.
3. **Needs List.** Each row: kind (account / key / purchase), why, provider, exact URL, plan,
   monthly cost (ESTIMATE), numbered steps in plain words, where it goes (the exact Railway
   variable NAME; there is no in-app key field), required or optional, and status
   Not started / Steady says done / Verified (or Failed with the fix).
4. **Done + verify.** Done runs a read-only check: the connector's existing harmless test
   (ADR-087/151; email uses the read-only Resend check, never the send), the Upload-Post
   profile list to confirm TikTok is linked, a GET of a public page URL, or a format check
   (labelled "format only"). Nothing is spent. Undo and Check again are there.
5. **One approval** appears only when every required row is Verified (409 before): scope,
   daily and monthly caps (editable), what goes live first, kill rule. Approval reuses the
   existing objects, no rewrite: the plan's steps are stored on the Opportunity, `propose`
   creates the Launch, `approve_proposal` activates it with Steady's caps and **no channel
   ticked for auto-posting**, so every post waits for Preview (ADR-161). A business in the
   idea's department is created if there is none.
6. **Loop rules.** Spend is capped by the Launch (ADR-019/105 cost guard). Activity log:
   AuditEvent `launchkit.*` (`GET /{kid}/activity`). Weekly report (`GET /{kid}/report`):
   real numbers only from `launches.metrics` and the posts' real statuses. The morning
   brief lists each kit's next step or how it ran; Home shows the list (`/app/home` `kits`).

### Secrets
Steady creates every account and enters every key himself, into Railway. The app never asks
for, stores or shows a key: rows show `NAME: set / not set`. An idea or a row value that
looks like a key (`looks_like_secret`) is refused (422) and not stored. Check messages are
masked.

### Storage
A kit is a MemoryRecord `launchkit:{opp_id}` (project_state, superseded on every change, like
ADR-214/164). No migration.

## Consequences
- Only the owner acts; viewers read. Every route needs a token (test_security).
- MOCK vs LIVE: a row is Verified only by a live read-only check. Printify has no connector
  yet, so its row is optional and not auto-checked. Amazon has no public check: format only.
- Tests: `tests/test_idea_launch.py` (API loop with fake checks, refusals, gate, approval
  creates an active capped Launch with no auto-post, real checks name missing variables
  without calling anyone, console desktop and phone).

# Jackson OS: status

_Last updated: 30 November 2026, after Steady's A–H queue._

Rules held throughout:
- No Railway changes.
- No spending.
- Nothing sent or published.
- Real data only (Rule Zero).
- Every change went in as its own PR, with tests and desktop and phone screenshots, and merged only when CI was green.

## What merged in this queue

| PR | What Steady gets |
|---|---|
| #86 | **A. Launches build and draft.** Launch plans can include a store (Shopify DRAFT), website (sandbox, not launched) or course (draft) build. Writing steps (posts, ad copy) produce drafts even when the publishing account isn't connected; nothing posts. The self-test now reaches **built** and **drafted** (`docs/SELFTEST.md`). |
| #87 | **B. Launch readiness.** For every Launch step and connection: LIVE or MOCK, the exact variable that unblocks it, and three plain steps. In the console and the City ("Launch readiness →"). |
| #88 | **C. Connector watchdog.** Every LIVE connection is re-tested on each deploy and once a day. One that fails turns ERROR everywhere and raises an alert in the console, the City and the morning page, naming the variable to check. |
| #89 | **D. Health and safe start-up.** A System line shows the last deploy and commit, whether the worker is alive, and whether it restarted unexpectedly. A production API missing a variable now starts "not ready" and names the variable instead of crashing; the worker waits with a clear message. |
| #90 | **E. AI cost guard.** Today's and this month's AI spend against `MODEL_MONTHLY_BUDGET_USD`, in the City HUD and on the morning page. At 80%, non-essential work (scans, content, research, builds) waits, with one alert; money and customer work keeps running. It lifts by itself. |
| #91 | **F. STU Money page.** Steady Trades University: today's and 7 days of real Whop sales, members (active, lapsed, new), the codes and time left, and what to do next. Plus drafts for the next three days of posts (countdown, last day, thank-you), waiting in Approvals. Code usage stays "not read" (as Steady chose). |
| #92 | **G. Company daily page.** Each company in the City opens on Today: what came in, what went out, key numbers, what waits on your yes. MOCK posts and emails are shown apart, never counted. |

Earlier today: #80 agent desks, #81 Whop sales loop, #82 BLACKFRIDAY + REPLAY1 offer push, #83 Launch self-test + Skip, #84 Rule Zero audit, #85 status.
Design notes: `docs/adr/0083`–`0089`. Screenshots: `docs/city-shots/29-launch-builds` to `35-company-today`.

## Waiting on Steady's yes
Nothing is blocked; these only move when you act. **Launch readiness** lists each one with three steps.
1. **Keys.** Each one unblocks a Launch step or a service:
   - Research: `APIFY_TOKEN`.
   - Writing real drafts instead of MOCK placeholders: `ANTHROPIC_API_KEY`.
   - Posting: `UPLOADPOST_API_KEY` + `UPLOADPOST_USER`.
   - Paused ads: `META_ACCESS_TOKEN` + `META_AD_ACCOUNT_ID`.
   - Discord: `DISCORD_BOT_TOKEN` + `DISCORD_GUILD_ID` + `DISCORD_MEMBER_ROLE_ID`.
   - Morning email: `RESEND_API_KEY` + `RESEND_FROM`.
   - Instagram followers: `META_ACCESS_TOKEN` + `INSTAGRAM_USER_IDS`.
2. **Whop sales loop.** Add the webhook URL (shown on Connections) in Whop, then set `WHOP_WEBHOOK_SECRET`.
3. **Store builds.** Grant the `shopify.drafts` tool to the business in the console (Tools). Store builds then make Shopify drafts, never published.
4. **Approvals.** The "waiting on your yes" ring lists them: Whop thank-you and welcome drafts, the BLACKFRIDAY / REPLAY1 drafts, the 3 dated weekend posts, proposed ventures, Agent Factory drafts.
5. **Budget.** If the cost guard pauses non-essential work, raise `MODEL_MONTHLY_BUDGET_USD` or wait for the new month.

## Proposed next, so Jackson runs hands-off safely (not built; nothing here sends, spends or publishes)
1. **Approval expiry and a daily digest.** Approvals older than 72 hours expire (rejected, nothing happens) instead of lingering. One daily summary of what is waiting. Needs your yes on the 72-hour window.
2. **Failed-work inbox.** Tasks that failed 3+ times are grouped by cause, with a one-click "retry" for retryable ones and the exact fix for the rest (often a variable). Today they only appear as an alert count.
3. **Key-age reminders.** Track when each connection first went LIVE and remind you to rotate keys at 90 days. It never shows or reads the values.
4. **Backup check.** A weekly check that the database backup exists and is recent, using Railway's own backups. It needs a read-only token from you, and Jackson would never restore anything by itself.
5. **External uptime ping.** A third-party monitor hits `/health` every few minutes and texts you if the app is down or "not ready". It needs a monitor account (your choice of service).
6. **Weekly safety report.** Every Monday: spend vs budget, everything that went out (real vs MOCK), approvals decided, connections that changed state, unexpected restarts. Read-only.
7. **Draft quality gate.** Before a draft reaches Approvals, a second check for claims, disclosures and brand voice. It needs `ANTHROPIC_API_KEY` and adds a small model cost per draft.

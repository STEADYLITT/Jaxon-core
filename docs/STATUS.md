# Jackson OS: status

_Last updated: 1 December 2026, evening: Whop people, the webhook log, tile warnings, the quality gate and customers. The overnight list is below it._

Rules held throughout:
- No Railway changes.
- No spending beyond the existing caps.
- Nothing published, posted, sent or charged without an approval.
- Real data only (Rule Zero); MOCK is labelled.
- Every change went in as its own PR, with tests and desktop and phone screenshots, and merged only when CI was green.

## What changed this evening

| PR | What Steady gets |
|---|---|
| #103 | **Whop names and purchase history.** The week plan and contact drafts say who each member is (name or @username exactly as Whop sends it) and what they bought: count, total and last purchase. Only you see names; anyone else sees ids. A member Whop sent no name for shows as "member <id> (no name from Whop)". Nothing is invented. |
| #104 | **Whop webhook log and Test event.** Every call to the webhook is logged with "signature OK" or the exact reason it was refused: secret not set, missing headers, stale timestamp, or a secret that doesn't match (re-copy it). A verified sale or join lights up the City and console in the same moment. "Send a test event" proves the secret works and changes nothing. In the console under Live data, and in the City under "Live data →". |
| #105 | **Tile warnings fixed.** They were partly stale. The YouTube tile named the API key even when it was set, and MOCK or ERROR tiles were cached for 10 minutes. Now each tile names only what is actually missing and re-checks on every load. |
| #106 | **Draft quality gate** (a proposal, built as rules at no model cost). Every number and link in a Claude draft must come from the real facts. No shouting, and emails keep the opt-out. A draft that fails falls back to the template, and the card says why. |
| #107 | **Customers (owner only).** Top spenders, the most recent buyers, and lapsed members who spent the most, from real Whop history, on the Money page. |

Design notes: `docs/adr/0098` to `0102`. Screenshots: `docs/city-shots/44-whop-people` to `48-customers`.

**The webhook, once WHOP_WEBHOOK_SECRET is set:** open Live data and press "Send a test event". It should say "signature OK". Then real Whop calls appear in the same list. If one is refused, the line says why.

## Skills added for content work (Claude Code, `.claude/skills/`)
Open-source (MIT) skills, read in full before adding. Licenses and source commits are in `.claude/skills/THIRD_PARTY_LICENSES.md`.
- **Instagram (13):** `ig-audit`, `ig-caption`, `ig-carousel`, `ig-comment`, `ig-dm`, `ig-human`, `ig-plan`, `ig-profile`, `ig-reel`, `ig-reply`, `ig-repurpose`, `ig-story`, `ig-viral`. From Jakeschincariol/instagram-agent-skill.
- **YouTube (11):** `yt-audit`, `yt-chapters`, `yt-comment`, `yt-edit`, `yt-package`, `yt-plan`, `yt-retention`, `yt-script`, `yt-seo`, `yt-shorts`, `yt-viral`. From jakeschincariol/youtube-agent-skill.
- **`watch`** (Claude sees video frames). From bradautomates/claude-video.

Both content packs only write drafts and run local scripts: nothing is posted, uploaded or sent. They say so themselves ("the user posts it").

`watch` can upload video to Google (Gemini) or audio to Groq or OpenAI when their keys exist, and its setup script can install tools. So it was added with a Jackson policy at the top of its SKILL.md:
- the local engine only (`--engine local --no-whisper`);
- no keys, no installs, no sudo;
- no browser cookies unless you ask.

Its startup hook, tests and build script were not copied. It needs `ffmpeg` and `yt-dlp` already on the machine. No API keys were added anywhere.

## What changed overnight

| PR | What Steady gets |
|---|---|
| #94 | **Claude really writes the drafts.** The Claude key was already being used. But the weekend posts, the offer emails and the thank-you and welcome emails were fixed templates, so they read like MOCK. Now Claude writes them from the real Whop numbers whenever Claude is LIVE. Each approval card says "Written by Claude", or why the template was kept. The words you approve are exactly the words kept. The System line proves Claude is live: calls today, cost, last call, and drafts by Claude vs template. |
| #95 | **Proof of life: real opportunity scans.** The scan used to wait for a yes on the paid Google search before doing anything. Now YouTube trends per business line plus Claude produce sourced ideas straight away, each with evidence links. The capped Apify search asks your OK as its own step. Every scan shows its sources and what it cost. A real scan runs on every deploy (if none ran in 24 hours), and a daily scan runs at 12:00 UTC. The City board has "Scan now". |
| #96 | **Live tiles.** Real numbers wherever a connection is LIVE, each with when it was read: YouTube subscribers, views and videos; Shopify products and drafts (read only); Whop members and sales; Resend delivery states; Claude usage; connection health. In the console under "Live data", and in the City under "Live data →". |
| #97 | **Work timeline.** What each agent actually did: the task, every tool call (Claude LIVE or MOCK), cost, the last log lines and the outcome. It refreshes live in the console and the City ("Work timeline →"). Running work pulses, waiting work is gold, failed work is red. |
| #98 | **Shopify drafts ready to approve.** STU's real Whop offers (products with paid sales, at their real price) are staged as one batch. One yes creates them all as verified Shopify DRAFT products; nothing is published or made active. Button: Money page → "Stage Shopify drafts from Whop offers". |
| #99 | **Safety** (the four proposals you approved; all internal). Failed work grouped by cause, with the exact fix and a Retry. Key-age reminders: rotate at 90 days; values are never read. A backup check that the live database still has what a restore needs. A weekly safety report. Approval expiry is not built, as asked. |
| #100 | **STU week plan.** For the next 7 days, from real Whop members: who to contact (renewing, new, lapsed), what to post and what to offer. "Draft today's actions" puts each one in Approvals; nothing is sent. |
| #101 | **QA pass.** A crawl of the console and every City panel on desktop and phone found no errors and no sideways scrolling. Fixes from the screenshots: approval drafts keep their line breaks, empty panels step aside, the duplicate Activity list is gone, and the week plan and readiness steps fold away. The console is about 30% shorter with the same information. |

Design notes: `docs/adr/0090` to `0097`. Screenshots: `docs/city-shots/36-claude-drafts` to `43-qa`.

## Run it once now: what to expect
This environment has no access to the live keys, by design: they live only in Railway. So the first real scan runs on Railway, not here. Now that #95 is merged and deployed, `deploy_init` queues a "Proof of life" scan, and you can also press **Scan now** on the City board.
- **What it produces** shows on the board and in the Work timeline: sourced ideas with YouTube evidence links, the sources by kind, and the cost.
- **Cost:** one Claude call (standard profile, about 16k output tokens at most). YouTube quota is free (about 1,100 of the 10,000 daily units). Apify is $0 until you approve its capped step.

## Waiting on Steady's yes
Nothing is blocked; these only move when you act.
1. **Approvals:**
   - the Claude-written weekend posts and offer emails;
   - today's week-plan actions;
   - the Shopify draft batch (one yes);
   - the Apify search step of each scan (capped).
2. **Live tiles:** each MOCK tile now names exactly the variable it is missing. If `YOUTUBE_CHANNEL_IDS` and `RESEND_API_KEY` are already set in Railway, the tiles turn LIVE on the next load after this deploy.
3. **Whop webhook:** set `WHOP_WEBHOOK_SECRET`, then press "Send a test event" under Live data.
4. **Key ages:** the Safety section lists any key at 90+ days to rotate.
5. **Morning email:** switch "Morning scan + email" on if you want the brief emailed. It replaces the automatic email-less daily scan.

## Proposed next (not built; nothing here sends, spends or publishes)
1. **Approval expiry and a daily digest.** On hold, as you asked.
2. **External uptime ping.** A third-party monitor of `/health` that texts you when the app is down. It needs a monitor account.
3. **Whop promo-code usage.** Read how often BLACKFRIDAY and REPLAY1 were used, if Whop exposes it. You skipped this for now.
4. **Backfill purchase history.** A one-off owner-approved Whop sync that fills every member's history from all past payments. Read-only on Whop; it only reads.
5. **Brand-voice check with Claude.** A second, model-based check on top of the rules gate. It adds a small cost per draft.

Built from the earlier list: the draft quality gate (#106, as rules) and Whop member names (#103).

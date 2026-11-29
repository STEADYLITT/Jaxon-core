# Jackson OS: status

_Last updated: 29 November 2026, after Steady's six-item queue._

Rules held throughout:
- No Railway changes.
- No spending.
- Nothing published or sent.
- Real data only (Rule Zero).
- Every change went in as its own PR, with tests and desktop and phone screenshots, and was merged only when CI was green.

## What merged

| PR | What Steady gets |
|---|---|
| #73 | **Calm JARVIS City.** Labels only on what you're looking at, a holographic glass look, and the Jarvis bar (ask by typing or voice; it reads and proposes only). The "waiting on your yes" counter is always on screen. |
| #74 | **Company districts.** Each company is a CEO tower plus 4 chief towers in one colour; the flow lines light up only while real work runs. |
| #75 | **Fix.** Follower analytics Test shows real account names and follower counts. On the phone, "Replay 24h" no longer covers the stats strip. |
| #76 | **Opportunities v2.** Quick buttons that act, a morning email preview (sends nothing), and a City board with Simulate, Plan and Propose Launch. |
| #77 | **Visible Agent Factory.** An approved agent takes the freest floor in its department tower and a numbered desk. |
| #78 | **LIVE everywhere.** Shopify (drafts only), YouTube and Follower analytics show LIVE on Connections, in the City and on the morning page. |
| #80 | **Agent desks.** Click a chief tower in the City and you see all 48 agents plus the Brain; click any of them for its desk: role, playbook, hands (LIVE / MOCK / INTERNAL), triggers, KPIs from real rows only, its escalation rule and its autonomy. Every field is filled in for every agent. |
| #81 | **Whop sales loop.** A verified Whop sale reaches the City ticker and console within seconds and updates revenue once. The CFO checks the receipt; the CRO drafts a thank-you and a welcome email, and both wait for your yes. It shows MOCK, naming `WHOP_WEBHOOK_SECRET`, until that is set. |
| #82 | **BLACKFRIDAY + REPLAY1 offer push.** A plan built from real Whop sales and members, plus 3 drafts (comeback email, thank-you/gift email, community post) queued in Approvals. Nothing is sent. Code usage says "not read" (see below). |
| #83 | **Launch self-test.** One full Launch was run in the sandbox (report: `docs/SELFTEST.md`). Idea, proposed and approved work. With no keys, nothing gets built or drafted: every step waits for a key. Fixed: a step blocked by a missing key can now be **skipped** (it used to loop on Done). |
| #84 | **Rule Zero audit.** MOCK posts and emails no longer count as real. Idea probability and profit now say "est. … (model estimate)". The client share view no longer claims agents are online. The hardcoded "/48" and "cap 25" are gone. |

Design notes: `docs/adr/0073`–`0082`. Screenshots: `docs/city-shots/19-jarvis` to `28-rule-zero`.

## Waiting on Steady's yes
Nothing is blocked; these only move when you act.

1. **Whop sales loop.** Add the webhook URL shown on Connections in Whop (payment.succeeded, membership.activated), then set `WHOP_WEBHOOK_SECRET` in Railway. Until then the loop is MOCK.
2. **Offer push drafts.** The 3 BLACKFRIDAY / REPLAY1 drafts appear in Approvals once you press **Draft offer push** on Jackson's home. Approving only records the draft: Whop doesn't give Jackson members' emails, so nothing is sent from Jackson.
3. **Launch keys.** Each step that unblocks a Launch needs its key, and each is your call:
   - research: `APIFY_TOKEN`;
   - writing: `ANTHROPIC_API_KEY`;
   - posting: `UPLOADPOST_API_KEY` + `UPLOADPOST_USER`;
   - paused ads: `META_ACCESS_TOKEN` + `META_AD_ACCOUNT_ID`;
   - Discord: `DISCORD_BOT_TOKEN` + `DISCORD_GUILD_ID` + `DISCORD_MEMBER_ROLE_ID`.
4. **Instagram follower counts.** Set `META_ACCESS_TOKEN` + `INSTAGRAM_USER_IDS`, and add `instagram` to `PLATFORM_ANALYTICS`.
5. **Morning email.** Tick **Morning scan + email**. Sending needs `RESEND_API_KEY` + `RESEND_FROM`.
6. **Approvals.** The "waiting on your yes" ring lists everything: thank-you and welcome drafts, offer drafts, proposed ventures, Agent Factory drafts, interrupts.
7. **Shopify** stays drafts only.

## Decisions only Steady can make (proposed next work)
1. **Draft without publishing keys.** Should writing steps (posts, ad copy) produce drafts for you even when the publishing account isn't connected? This needs `ANTHROPIC_API_KEY` live.
2. **Build steps in Launch plans.** Should venture plans be allowed to include a store, site or course build? Shopify builds stay drafts.
3. **Whop promo-code usage.** Should Jackson read code redemptions from Whop? This needs the promo-code read permission on the Whop key. The endpoint gets checked against Whop's docs before it is used.

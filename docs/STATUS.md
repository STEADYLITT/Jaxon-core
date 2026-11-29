# Jackson OS: end-of-night status

_Last updated: 29 November 2026 (overnight build, Steady away)._

Rules held all night:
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
| #75 | **Fix.** Follower analytics Test shows real account names and follower counts, not "[object Object]". Instagram is shown as not connected, with its key names. On the phone, "Replay 24h" no longer covers the stats strip. |
| #76 | **Opportunities v2.** Quick buttons that act (Simulate or Plan the top idea; preview the morning email, which sends nothing). The City's Opportunities board opens a panel with Simulate, Plan and Propose Launch; Propose only proposes. |
| #77 | **Visible Agent Factory.** An approved agent flies from the Factory to its department tower and takes the freest floor and a numbered desk ("→ Cutting & Captions, desk 1"). Agents still only draft, only you approve, and the cap of 25 stays. |
| #78 | **LIVE everywhere.** Shopify (drafts only), YouTube and Follower analytics show LIVE on Connections, in the City (a small LIVE list under the stats) and at the top of the morning page and email. Follower analytics is LIVE only when a platform it reads has its keys. |

Design notes for each change: `docs/adr/0073`–`0077`. Screenshots: `docs/city-shots/19-jarvis` to `23-live`.

## Waiting on Steady's yes
Nothing is blocked. These only move when you act:

1. **Instagram follower counts.** Set `META_ACCESS_TOKEN` and `INSTAGRAM_USER_IDS` in Railway, and add `instagram` to `PLATFORM_ANALYTICS`. Until then Instagram shows "not connected" and is never guessed.
2. **Morning email.** In Jackson's home, tick **Morning scan + email**. If **Preview morning email** says MOCK, `RESEND_API_KEY` and `RESEND_FROM` are needed before anything is sent.
3. **Approvals in the City.** The "waiting on your yes" ring lists them: proposed ventures (approve scope and budget once), Agent Factory drafts (Evaluate, then Approve), and anything an interrupt raised.
4. **Shopify.** It stays drafts only. Publishing a product still needs your approval.

## What's next (proposed order)
1. **Desk view.** Click a hired agent's desk to see its own log and controls inside the floor.
2. **Follower history in the City.** A small chart on the influencer tower from real daily readings (YouTube now, Instagram once connected).
3. **Jarvis spoken replies.** ElevenLabs voice is ready but off. Needs `JARVIS_VOICE_ID` + `ELEVENLABS_API_KEY`, and you turn it on.
4. **Weekly plan.** The Brain's Monday plan needs `ANTHROPIC_API_KEY` to be live; it shows "skipped" until then.

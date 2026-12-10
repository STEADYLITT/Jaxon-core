# Jackson: Idea to Launch, plus the first idea (AI influencer pilot), 10 Dec 2026

Saved from Steady's message (the summary he sent in chat). Built as ADR-215 and ADR-216.

Same rules as always: PR per ADR, commit to the stack branch, push, do not merge or
force-push, Rule Zero (no fake data), everything outward-facing goes through Preview
approval, connectors stay MOCK until verified LIVE.

GOAL (Steady's words): "I say, Jackson, here's an idea, build it. Jackson comes back and says:
create these five logins, here's each step to get each API key, here's what to purchase. I do
what he needs, I say done, and he gets on it and actually starts doing it. Or Jackson gives
me the idea and tells me what he needs." One loop.

1. IDEAS PAGE on Home: a box "Give Jackson an idea" plus a "Jackson, find me an idea" button
   (existing Opportunity engine).
2. LAUNCH PLAN: Jackson's reply on one page: what he builds and runs, the daily loop, cost per
   month and per unit, risks and platform rules, a kill rule. Reuse existing Launch/Approval
   objects, no rewrite.
3. NEEDS LIST: every account to create, key to get, thing to buy, each with why, provider and
   exact URL, plan and monthly cost, numbered click-by-click steps in plain language, where it
   goes (Jackson Settings > Connections secure field, or the exact Railway variable name), and
   status Not started / Steady says done / Verified. Steady creates all accounts and enters
   all keys himself. Never ask for passwords or keys in chat, never display a saved key again.
4. DONE + VERIFY: when Steady taps Done on a row, Jackson runs a read-only live check (spends
   nothing or under a cent) and shows green or a plain-English red with the fix. When every
   REQUIRED row is green, show one approval card (scope, daily and monthly spend cap, what
   goes live first). Steady approves once, then Jackson starts the daily loop and reports in
   the morning brief. Not-required rows can stay open.
5. LOOP RULES: nothing posts, sends, charges or publishes without Steady's Preview approval at
   the moment it goes out; spend caps enforced; activity log; weekly report with real numbers
   only.
6. FIRST IDEA TO SEED through this flow: AI influencer pilot. One AI character with its own
   TikTok account. Jackson proposes 3 niches with evidence and picks one (avoid finance,
   medical, political niches). He produces: character bible; content pillars and 30-day
   calendar; product sourcing for the niche (affiliate, print-on-demand, digital products,
   TikTok Shop if eligible) with margin math and the best 5 to test; UGC-style video scripts;
   the video pipeline with provider choices and cost per video; posting through Upload-Post
   with the AI label ON; analytics. Its Needs List should include a new TikTok account for the
   character (Steady creates), Upload-Post connection, video/image/voice provider keys,
   affiliate or shop signups, a link-in-bio page.
7. GUARDRAILS built into the flow: AI label on every post; no fake customer testimonials and
   no claims the character owns or used a product; UGC-style videos are shown as AI-made; FTC
   affiliate disclosure on every promo post; no income claims; no real people's likeness, no
   copyrighted characters, no explicit content; follow each platform and affiliate program's
   terms; spend and income numbers marked as estimates.
8. REPORT BACK in chat: what was built, ADR numbers, MOCK vs LIVE, and the first Launch Plan
   and Needs List for the AI influencer so Steady can start the steps.

Note: there is no in-app secure key field in Jackson; every key goes into a Railway variable
and the Needs List names it exactly.

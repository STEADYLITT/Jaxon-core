# End-to-end Launch self-test (sandbox)

_Run 29 Nov 2026 by `services/api/tests/test_launch_selftest.py`. It runs in CI on every PR, so this report stays true._

**The run:** one realistic Launch for "Replay Trainer" (Courses line), with no outside keys set, the same as production today for these hands. Its 4-step plan:
1. research
2. write a social post
3. draft a paused Meta ad
4. Discord announcement

| Stage | Result |
|---|---|
| 1. Idea | **Works.** A sourced idea with a step plan sits on the Opportunities board. |
| 2. Proposed | **Works.** "Propose Launch" creates a proposed Launch with 4 steps and a suggested scope ($10 budget, X + Discord, ads on). |
| 3. Approved | **Works.** One approval with the scope; Jackson starts the plan by himself. |
| 4. Built | **Breaks: nothing to build.** Launch plans have no build step. Store, site and course builds exist as their own commands, but a venture plan can't include one. |
| 5. Drafted | **Breaks: nothing is drafted without live keys.** Each step stops before drafting and asks for its connection. |

## Where it breaks, in order

1. **Research waits for `APIFY_TOKEN`.** The step asks "Connect APIFY_TOKEN…". The plan stops there.
2. **Pressing Done on a step blocked by a missing key looped forever.** It retried the same step and asked again.
   - **Fixed in this PR:** a step that waits on Steady can now be **skipped**: `POST /launches/{id}/steps/{step}/skip`, or the new **Skip** button next to Done on Jackson's home. The step is recorded as "skipped by Steady" and the plan moves on.
3. **Social post waits for `ANTHROPIC_API_KEY`, `UPLOADPOST_API_KEY` and `UPLOADPOST_USER`,** even though writing the draft only needs the model.
4. **Paused ad draft waits for `META_ACCESS_TOKEN` and `META_AD_ACCOUNT_ID`.**
5. **Discord announcement waits for `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID` and `DISCORD_MEMBER_ROLE_ID`.**

**End state:** all 4 steps are cleanly "skipped by Steady". Nothing fails silently, nothing is left running, and nothing is posted, spent or sent.

## What would make it reach "built" and "drafted" (proposed next work, not done)

- **A draft-only path for writing steps.** Write the post or ad copy with Claude and store it as a draft for Steady even when the publishing account isn't connected. Only publishing waits for the key. This needs `ANTHROPIC_API_KEY` to be live, or the drafts would be MOCK text and must be labelled so.
- **A build step in venture plans.** Allow `store_build` (Shopify drafts, LIVE now), `site_build` and `course_build` as plan steps, so a Launch can reach "built" in the sandbox.
- **Keys that unblock each step today (Steady's call):** `APIFY_TOKEN`; `ANTHROPIC_API_KEY`; `UPLOADPOST_API_KEY` + `UPLOADPOST_USER`; `META_ACCESS_TOKEN` + `META_AD_ACCOUNT_ID`; `DISCORD_BOT_TOKEN` + `DISCORD_GUILD_ID` + `DISCORD_MEMBER_ROLE_ID`.

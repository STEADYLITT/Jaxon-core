# End-to-end Launch self-test (sandbox)

_Re-run 30 Nov 2026 after Steady's two answers (ADR-083), by `services/api/tests/test_launch_selftest.py`. It runs in CI on every PR, so this report stays true._

**The run:** one realistic Launch for "Replay Trainer" (Courses line), with no outside keys set except Steady granting **shopify.drafts** to the business. Its 7-step plan:
1. research
2. social post
3. paused Meta ad
4. Discord announcement
5. store build
6. website build
7. course build

| Stage | Result |
|---|---|
| 1. Idea | **Works.** A sourced idea with a 7-step plan and unit economics. |
| 2. Proposed | **Works.** "Propose Launch" creates a proposed Launch with 7 steps and a suggested scope. |
| 3. Approved | **Works.** One approval with the scope. Approving also creates the website's draft record (agents can't create sites themselves). |
| 4. Built | **Works.** Store, website and course builds each run as their own task and succeed. The store is a Shopify **DRAFT**; the website is built and tested in the sandbox, not launched or hosted; the course is a draft. |
| 5. Drafted | **Works.** The social post and the ad copy are written and kept as **drafts** even though their accounts aren't connected. Nothing is posted and no ad is created. Each draft records the variables it is waiting for. With no `ANTHROPIC_API_KEY`, the post is a labelled `[MOCK draft …]` placeholder holding the brief. |

## What still waits on Steady (the step pauses with the exact ask; he can do it, or Skip)
1. **Research:** `APIFY_TOKEN`.
2. **Discord announcement:** `DISCORD_BOT_TOKEN` + `DISCORD_GUILD_ID` + `DISCORD_MEMBER_ROLE_ID`.
3. **Store build:** the `shopify.drafts` tool granted to the business. Without it the step asks for exactly that.

**End state:** 5 steps done, 2 skipped by Steady, 3 builds succeeded. Nothing posted, published, spent or sent. Every Shopify product is a DRAFT; every content item is a draft.

## Earlier run (29 Nov), for the record
- With no keys, every step stopped before drafting, and plans had no build step.
- Pressing Done on a step blocked by a key looped forever. That was fixed then with **Skip** (ADR-081).

# ADR-083: Launch plans can build, and writing steps draft without their accounts

## Context
Steady answered two of the decisions left open by the self-test (ADR-081):
1. Launch steps that write posts or ad copy produce **drafts** even when the publishing account isn't connected. They are drafts only; nothing posts.
2. Launch plans may include a **store, site or course build**. Shopify builds stay drafts, and nothing publishes without an approved Launch.

## Decision
- **Draft-only fallback.** When a `social_post` or `ad_draft` step's hands aren't connected, the step no longer waits. It:
  - writes the post (or keeps the plan's ad copy) as a `ContentItem` with status `draft`, reviewed for claims and disclosure;
  - records the variables it is waiting for, sets `published: false`, and calls nothing on any platform.
  - With a MOCK model, the post is a labelled `[MOCK draft …]` placeholder that holds the brief.
  - The planner's step catalog says "drafts only until X is connected".
- **Build steps.** `store_build`, `site_build` and `course_build` each start the existing builder as its own task in the Launch's run:
  - **store:** a Shopify DRAFT, run with `tool_scope=["shopify.drafts"]`. If the tool isn't granted to the business, the step waits with that exact ask.
  - **site:** built and tested in the sandbox, never launched. Agents can't create site records, so approving the Launch creates the draft site record under Steady's approval, linked to its step.
  - **course:** outline, lessons, platform and sales page as drafts.
  - The Launch scope still has `shopify_publish: false`. Publishing and launching keep their own approvals.

## Consequences
- The self-test now reaches **built** and **drafted** in the sandbox (`docs/SELFTEST.md`).
- Screenshots: `docs/city-shots/29-launch-builds/`.

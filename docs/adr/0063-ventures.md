# ADR-063: Ventures — Jackson invents, plans and runs businesses after one approval

## Context
Steady: "I want to be hands-off. Jackson should think of things by himself and build businesses by himself."

Jackson invents ideas across any business, decides the plan, and runs it end to end with whatever connected accounts ("hands") he has. Inside an approved Launch's scope and budget he posts and operates with no per-post approval. Where only a human can act (create an account, verify a phone or ID, add a payment method, log in), he asks for exactly that one thing in the morning report, then continues.

## Decision
- **Proposals.** The daily R&D scan (ADR-061) now proposes two kinds of idea:
  - opportunities (something new)
  - **improvements to Steady's own businesses** (a community, a bot, a feature, a lead magnet, a funnel), named by business

  Each idea comes with a **step plan**, a budget and a duration. Ideas still must cite real evidence, as before.
- **Steps come only from `ventures.STEPS`.** Each kind uses real handlers:

  | Step | What it does | Needs |
  |---|---|---|
  | `research` | Google search | Apify |
  | `social_post` | writes one post with claims and disclosure checked, then publishes it | Upload-Post |
  | `announce` | posts in Steady's community | Discord / Telegram |
  | `ad_draft` | drafts an ad campaign, paused, spends nothing | Meta / TikTok |
  | `human` | one thing only Steady can do | — |

  The model is shown which hands are connected. Unknown step kinds and unknown params are dropped, so the model can't invent hands. The planning prompt forbids fake accounts, fake engagement, spam, impersonation and undisclosed promotion. Real estate never gets a plan (research only).
- **One approval.** In the console, Propose Launch on an idea that has a plan creates a **proposed** Launch plus its `launch_steps` (migration 0029), and opens the approval dialog pre-filled with the suggested scope.
  - Social and community channels come from the steps; ads only if a step needs them.
  - Budget, daily cap and window come from the plan.
  - Steady edits the scope and approves once. Approving starts the `venture_step` runner (City: "Venture Runner").
- **The runner** works through the steps in order with Jackson's real handlers.
  - Every action still goes through the policy engine. Inside the Launch's scope and budget it runs with **no further asks**; outside it, it goes to the approvals inbox as always.
  - Payments, account creation, sensitive data and live trades are never covered by any Launch.
  - A `human` step, or a step whose hand isn't connected, stops the run as **one clear request**, e.g. "Connect DISCORD_BOT_TOKEN … so Jackson can: Welcome post". This request shows:
    - first in the morning email, under "Jackson needs from you"
    - as Jackson's home directive
    - as a feed item with a **Done** button
  - Done marks a human step done, or retries a connection step, and starts a new run. Jackson continues by himself.
  - A failed step records its reason and the plan moves on. Nothing is invented: steps record what really happened.
- **Permissions.**
  - The owner's API inserts a proposal's steps and marks a human step done.
  - The worker can only move statuses and record results. Nobody can edit a step's kind or params after proposal.
  - Only the owner proposes, approves and marks done. RLS is on.

## Next (same direction)
- Community factory: Discord/Telegram admin and scheduled bots.
- Member growth: community posting with each place's rules read first, disclosed affiliation and per-day limits.
- City: proposals on the Opportunities board and a building for each running venture showing its progress.

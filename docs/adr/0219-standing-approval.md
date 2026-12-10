# ADR-219: Approve once per launch, not per action

## Context
Steady wants one approval per launch, not approve-approve-approve. Within the policy and the
caps Jackson runs on his own and only interrupts for exceptions.

## Decision
1. **Standing approval** (`idea_launch.approve`, `POLICY`): one tap records the scope, the
   daily and monthly caps and the policy: AI label on, FTC disclosure on paid links, no
   income claims, no testimonials, no "I own it", banned topics (finance/investing, medical,
   politics, explicit). It can be given before setup is done; Jackson starts when the last
   setup step is green. EXECUTE on an idea records the same standing approval.
2. **Weekly batch in Preview** (`GET /app/week`, `POST /app/week/approve`): one tap approves
   the week. Each draft is re-checked against the exact words Steady saw (hash) and the rules;
   each passing one gets the same Preview yes as a single approve and its publish job is
   queued at its own day (one a day per channel, 17:00 UTC). A post that needs a clip gets
   one made inside the Launch budget and waits for Steady to watch it.
3. **Exceptions** (listed with the reason, left out of the batch): email (Steady sends it
   from Instantly), replies and DMs to real people, held drafts, PLACEHOLDER links, the stop
   rule, a clip not watched, anything that fails the rules (a new kind of claim, income or
   testimonial wording, a banned topic: `ai_influencer.TOPICS`). Spend over a cap and money or
   account changes still go through the existing inbox approval (`policy`, ADR-105).
4. **Morning brief: "WHAT RAN (last 24 hours, real jobs)"** (`jobs.ran_lines`), counted from
   real task rows: posts published, drafts written, clips made, launch steps, approvals
   carried out, each with failures and their reason.

## Hard stops kept
Global stop (423), the stop rule, held drafts, PLACEHOLDER links, Preview before any post,
email never sent by Jackson. Upload-Post missing: the batch says MOCK and nothing goes out.

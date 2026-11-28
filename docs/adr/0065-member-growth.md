# ADR-065: Member growth — rules-first, disclosed community posts inside a Launch

## Context
Steady wants Jackson to grow each venture's audience by himself: genuine posts where the audience already is, inside an approved Launch, with results tracked. The hard limits are no spam, no fake accounts or engagement, read each community's rules first, and always disclose affiliation.

## Decision
- **New venture step `community_post`** (ADR-063). Params: `platform` (reddit), `community`, `brief`. The hand is the new **Reddit** connection: a "script" app on **Steady's own** account (`REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USERNAME`, `REDDIT_PASSWORD`). Jackson never creates accounts and never posts from any other account.
- **Rules first.** Before writing anything, Jackson reads the community's settings and rules. He skips the community, recording the reason, when:
  - it is private or restricted, it only takes links, or the account is banned there;
  - **any** rule mentions self-promotion, promotion, advertising, ads, affiliate or referral links, spam or soliciting. This is conservative on purpose.
- **Pacing.**
  - At most one post per community every 7 days.
  - At most 3 community posts a day per tenant.
  - No links, no cross-posting the same text, no voting, no comments from other accounts.
- **Writing.**
  - The live model writes one value-first post, with the community's rules in its prompt. No ratings, testimonials, income claims or calls to buy.
  - Every post ends with "Disclosure: I run \<business\>."
  - Claims-checked. A MOCK model never posts (Rule Zero).
- **Scope.** A post is a `PUBLIC_POST` to `reddit`.
  - Inside a Launch whose social accounts include `reddit`, it goes out with no per-post ask; the suggested scope adds `reddit` when the plan has posts.
  - Otherwise it waits in the approvals inbox.
- **Tracking.** `growth_track` (City: "Growth Tracker") reads each post back after 1 day and after 7 days and keeps the readings on the step: score, comments, upvote ratio, whether it was removed, and the link, exactly as Reddit reports them.
- **Step status.** A skipped community is a `skipped` step with its reason, not a failure; the plan moves on.

## Consequences
- Growth posts are real, disclosed, rule-respecting and measured.
- Many trading and marketing subs ban promotion outright, so Jackson will skip them. That is intended.
- Reddit requires an approved API app and a non-2FA account for script apps; creating them is Steady's one-time job. When they are missing, it is one exact ask in the morning report.

# ADR-064: Community factory — Jackson builds out a community and runs his own bots

## Context
Steady wants Jackson to run communities hands-off. Steady creates the server once (one per brand) and adds Jackson's bot. Jackson does the rest: channels, roles, a welcome, and scheduled bots. Rule Zero, approvals and no impersonation all still apply.

## Decision
- **Two new venture steps** (ADR-063), so any plan Jackson invents can use them:

  | Step | What it does | Needs |
  |---|---|---|
  | `community_setup` | Discord: creates only the **missing** channels and roles (safe to run again), then posts and pins a welcome in `#welcome` (or the first channel). Telegram: bots can't create groups, so it pins the welcome in the group. | `DISCORD_BOT_TOKEN` + `DISCORD_GUILD_ID` (bot with Manage Channels / Roles / Messages), or `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID` |
  | `community_bot` | schedules one of Jackson's bots at an hour (UTC), weekdays or daily | the same, plus Alpaca keys for the watchlist |

- **Bots** (`community_factory.BOTS`):
  - `watchlist`: last close and change against the prior close, from **real** Alpaca daily bars. A symbol without data is skipped; with no data at all, nothing is posted. Every post ends with a not-financial-advice line and never makes a buy/sell call.
  - `promo`: Steady's own offer text. It is claims-checked and labelled "Promotion from this community's owner."
  - `role_sync`: Whop memberships → Discord/Telegram access (the existing `community_sync`).
- **Scope.**
  - Setting up a server is a `PRODUCTION_CHANGE` on the new Launch channel `community_admin`. Only a Launch that allows it ("Set up my community" in the Launch dialog) covers it; otherwise it waits in the approvals inbox.
  - Every bot post is a `PUBLIC_POST` to its platform. Inside the Launch's social accounts it goes out with no per-post ask; otherwise it waits for approval.
  - The suggested scope turns both on when the plan needs them.
- **Schedule.** A bot is a self-chaining `community_bot` task with `next_attempt_at` set to its next run.
  - While a Launch is paused or revoked, the worker holds its work, as for every Launch run.
  - When the Launch's window ends or it stops, the bot stops itself and queues nothing more.
  - A failed post is recorded, and the bot tries again next time.
- **Missing keys.** A step whose keys aren't set becomes one exact ask in the morning report, naming the variables. For a missing server: "Create a Discord server … and add Jackson's bot" is a `human` step.

## Consequences
- Jackson can stand up and run a community for any brand inside one approval, and every post is real and labelled.
- Creating the server, inviting the bot and setting its permissions stay Steady's one-time job.
- Bot schedules have hour granularity in UTC.

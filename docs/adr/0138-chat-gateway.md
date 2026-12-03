# ADR-138: Chat gateway (Telegram and Discord)

Date: 2026-12-03. Status: accepted.

## Context
To run hands-off, Steady needs to reach Jackson from his phone without opening the Console.
He asked for a real Discord/Telegram gateway.

## Decision
- **One shared handler,** `gateway.handle`. Only the owner is listened to: `OWNER_TELEGRAM_ID`
  on Telegram, `OWNER_DISCORD_ID` on Discord. Anyone else gets one polite line, and nothing
  else happens.
  - **`status`:** waiting approvals, running runs and today's AI spend, all from real rows,
    plus a Console link.
  - **`stop`:** Global Stop. It is the same as the red button and always safe. Resuming is
    only possible in the Console.
  - **Anything else:** a new PLAN command with routing, exactly like the City's command bar
    (`command.issued`). Policy, caps and approvals apply as usual.
  - **Approvals are never given in chat;** the reply links to the Console.
  - **Logging:** every message is a `gateway.message` event and an audit row.
- **Telegram:** the existing webhook (`/webhooks/telegram/{tenant}`, secret header) now also
  takes private messages. **Connect** points the bot's webhook at Jackson with
  `allowed_updates` = join requests + messages, and replies go back with `sendMessage`.
- **Discord:** an Interactions endpoint, `/webhooks/discord/{tenant}`.
  - Each request's Ed25519 signature is checked against `DISCORD_PUBLIC_KEY`, and PING is
    answered.
  - `/jackson text:…` is answered with an ephemeral reply.
  - **Connect** registers the guild slash command and shows the URL to paste into the
    Developer Portal (a human step).
- **Connections:** two rows, "Chat with Jackson on Telegram" and "…on Discord (/jackson)".
  Each has its variables, a Connect button and a read-only Test:
  - **Telegram Test:** the bot answers and its webhook points at Jackson.
  - **Discord Test:** the public key is valid and `/jackson` is registered.

## Consequences
- New variables: `OWNER_TELEGRAM_ID`, `OWNER_DISCORD_ID`, `DISCORD_APPLICATION_ID` and
  `DISCORD_PUBLIC_KEY`. These are names only; no values are stored in code.
- Discord asks for an answer within 3 seconds. The command is only queued, so that holds.
- Not verified live. Telegram and Discord are called through mocks in tests, and the real
  bot needs Steady's ids.

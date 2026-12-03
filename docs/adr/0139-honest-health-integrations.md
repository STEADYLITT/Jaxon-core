# ADR-139: /health counts configured connectors

Date: 2026-12-04. Status: accepted.

## Context
`/health` always said `"integrations": "none (no external connectors are live)"`. That text was
written before any connector was built. Now Claude, Whop, Shopify, YouTube and Resend are live,
so the line was false. Steady reads `/health` to check deploys.

## Decision
- `integrations` is computed on each call. It counts the built connectors whose required Railway
  variables are set: "N of M connectors configured (see Console > Connections)". With none set,
  it says "none (no external connectors are configured)".
- **A count only, never names.** `/health` is public. Names, LIVE/MOCK/ERROR and the Test buttons
  stay behind sign-in on Connections (ADR-135).
- `/health` makes no network calls. "Configured" means the variables are set; whether they work
  is shown by the Test on Connections.

## Consequences
The deploy check tells the truth at a glance. Proving a connector works is still the Connections
Test.

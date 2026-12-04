# ADR-151: Guided setup cards for missing keys

## Context
Steady asked that every "missing key" state for Resend, Upload-Post and Telegram become a
one-tap guided setup: the exact Railway name, where to get it, paste, Deploy, press Test.

## Decision
- `jackson_api/setup_guides.py` holds one guide per connection: Upload-Post (`social`),
  Resend (`email`), Chat with Jackson on Telegram (`gateway_telegram`) and Telegram group
  access (`telegram`). Each variable has: where to get the value (in clicks), a link, and
  what it looks like (for example "starts with re_"). Then the same four Railway steps:
  open Variables, New Variable (paste name and value), Deploy, come back and press Test.
- `GET /admin/connectors` adds `setup` to a connection while any needed name is missing.
  Each name says only set / not set; values are never read into the card or returned.
  Optional names (Resend's webhook secret) don't keep the card open.
- Console → More → Connections shows the card under that connection: ✓ for names already
  set, **Copy name** for each missing one, a **Get it** link, and **Open Railway**. Telegram
  ends with "press Connect", which already points the bot at Jackson.
- A test guards that each card asks for exactly the connection's required names.

## Not changed
Jackson can't set Railway variables (and shouldn't): Steady pastes the values himself.

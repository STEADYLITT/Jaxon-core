# ADR-218: One step at a time setup wizard

## Context
Steady does not want a list. One needs item at a time, with the link, plain steps and where
the key goes; Done; Jackson verifies; next. Six or fewer required steps.

## Decision
- `idea_launch.wizard(kit)`: `{label "Setup 2 of 6", key, done, total}` or, when every
  required step is Verified, `{complete, message: "Building your business now. Check back
  tomorrow."}`. `_cap()` keeps at most `MAX_SETUP = 6` required rows; extras become optional.
- Console (`console/launch.js`): one `.lk-step` card: "Setup n of N", a progress bar, the one
  website, the exact link, numbered steps, and where the key goes. **The key is pasted into
  Railway's variables page (its own secure, secret field), under the exact name shown with a
  Copy button** and a "set / not set yet" pill. Jackson never has an in-app key field: a key
  typed into the app is refused (ADR-215). Non-key values (a page link, a tracking ID) have
  one box. Done → read-only check → the next step. Done steps and optional steps sit folded
  below.
- When the last required step turns green under a standing approval (ADR-219), Jackson starts
  by himself (`_settle` → `_go`): the Launch begins (or its waiting steps resume) and the
  playbook's daily loop queues its first real job (`ai_influencer.on_ready`: a 7-day TikTok
  draft batch, `content_generate`, inside the Launch budget). The card shows the building
  message.

## Security decision for Steady
The spec asked for a secure field in the app. Jackson keeps the existing rule instead: keys
live only in Railway variables, never in Jackson's database, logs or screen. The wizard shows
the variable name and whether it is set, never a value.

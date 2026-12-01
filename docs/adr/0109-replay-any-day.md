# ADR-109: Replay any day in the City

## Context
Steady wants to replay any day in the City from the event log: play/pause, 1x/4x/16x/60x,
a scrub bar, and the agents at their desks doing what they really did.

## Decision
- `GET /city/events` takes `until_ts` next to `since_ts`; the City loads a whole local
  calendar day (or the last 24 hours, the default) page by page, oldest first.
- The replay bar has a day picker (up to today), play/pause, a scrub bar over that day,
  speeds 1×, 4×, 16×, 60× (event time per real time), and **skip quiet** (on by default):
  when the next event is more than 1.5 s of real time away, the clock jumps to just before
  it, so a day with ten events doesn't take 24 minutes at 60×. Turning it off replays
  real time at the chosen speed.
- "At their desks" lists the agents that had done something by the replay clock, with
  their status rebuilt from the events (ADR replay statuses) and their last real action
  (the same wording as the ticker) and its time.
- The banner names the day being replayed. An empty day says "no events this day" and
  nothing moves. Replays are read-only: the command bar is hidden as before.

## Consequences
Every motion during a replay comes from an event row; nothing is staged, so nothing needs
a DEMO label.

# ADR-120: Idle costs nothing (City V3, part 9)

## Context
City V3 part 9: a City left open on a screen or phone should cost nothing while nothing
is happening.

## Decision
- The 3D City (and the Jarvis orb's own canvas) draws frames only while something is
  going on: a real event in the last 20 s, a touch, click, key or scroll in the last
  20 s, an envelope or beam still flying, the camera still moving, a replay playing, or
  walk mode. Otherwise the canvas switches to drawing on demand: zero frames per second.
- The next real event, touch or key switches drawing back on in the same moment; a
  snapshot change, a focus change or a new effect also draws a fresh frame.
- A hidden tab counts as idle, and every poll (snapshot every 15 s, panels, monitors)
  skips its refresh while the tab is hidden; the live event stream keeps the state
  current, and the next visible refresh catches up.
- The clock corner says "idle: drawing paused until something happens" while paused.
The idle orbit drift no longer runs (it was motion with no event behind it).

## Consequences
Lower battery and GPU use on an open City. Ambient motion (breathing orb, window flicker)
holds still while idle; it is decoration, never data.

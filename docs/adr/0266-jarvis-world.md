# ADR-266: Jarvis's 3D world

Date: 2026-12-31. Status: proposed (branch only).

## Context

The owner wants Jarvis to open like an immersive 3D site: something wakes, the camera flies
through it, and the real groups and builds hang around him as screens. It runs all day on a
40-inch TV beside four live browsers, so it has to stay readable and give way when the computer
is busy.

## Decision

- **Our own scene, drawn in code** (`jarvis_page/world.js`, on the three.js already vendored).
  No pictures, models, fonts or code from anyone else. An iris of black metal is touched by a
  light, opens, and the camera goes through it, along a tunnel of light, and out over a sea of
  points where Jarvis is the same iris, lit from inside.
- **It shows the board and decides nothing.** `board()` gets exactly what the plain screens get,
  already without names while filming. Groups are the big screens, open work the small ones, and
  the ring around him has one mark per piece of work in the colour of its state. When something
  starts, light leaves him for its screen; when something finishes, it comes home green.
- **The opening is short and never in the way**: about seven seconds, ended by any key, press or
  spoken word. By default it plays when Jarvis opens after a few hours away. "Wake up" plays it
  any time, and so does "good morning" if it hasn't just played.
- **It listens only for loudness.** The heart moves with the microphone and with his own voice.
  The level is measured in the page and goes nowhere.
- **It steps aside.** No real graphics card, reduced motion or a small window: the plain core, and
  the 3D code isn't fetched. Too slow: fewer pixels, then no smoothing, then no glow, then the
  plain core. A TV on a 30-a-second cable is told apart from a slow computer. While Jackson's
  browsers run it draws half as often, and away from the main screen it stops drawing.

## Consequences

- Settings can turn it off or choose when the opening plays, on that computer only.
- Frames are measured by `tests/jarvis_speed.py` on a shared Mac test machine. That is a floor
  for comparing versions; the owner's own number shows in Settings.

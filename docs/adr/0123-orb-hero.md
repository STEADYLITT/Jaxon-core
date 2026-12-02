# ADR-123: The Jarvis orb as the hero

## Context
On the live /city the orb was small (132 px) and clipped by the bottom edge, and its four
states were hard to tell apart.

## Decision
- The orb is the hero: about 210 px on desktop and 150 px on phones, sitting clear of the
  ticker (a test checks it is never clipped by it).
- One colour per state, used by the core, its glow and its label: idle cyan, listening
  amber, thinking violet, speaking green. A small legend under the orb (IDLE · LISTENING ·
  THINKING · SPEAKING) lights the current one. The states still come only from real
  activity: the mic, a request in flight, a spoken reply.
- On phones the List and Walk toggles move up beside Replay so the orb has the bottom;
  the default camera aims a little nearer so the city sits higher on screen.
- A screenshot-only hook (`window.__cityJarvisState`) shows each state for the shots,
  like `__cityFlyTo`; it is not wired to any control.

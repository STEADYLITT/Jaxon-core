# ADR-112: Neighborhoods and navigation (City V3, part 1)

## Context
City V3 starts with navigation and neighborhoods: a map of neighborhoods with "for lease"
lots, zoom levels with a breadcrumb and Back, and go-to ("take me to marketing").

## Decision
- Four neighborhoods are the quarters of the map around the plaza: Front Street (toward
  the default camera), East Side, Back Bay and West Side. Quarters, not themes, because
  departments' lots never move and same-theme departments sit all round the ring; a
  quarter is one contiguous area you can fly to. Each block is tinted with its quarter's
  colour and the quarter's name sits on the ground past its blocks. The tint never takes a
  click away from a building; the breadcrumb, Jarvis ("take me to Back Bay") and the list's
  "show in City" zoom to a neighborhood.
- Every empty lot (after the Agent Factory, company districts and venture sites) is
  outlined and says FOR LEASE: room for the next department, company or venture.
- Zoom levels: City › Neighborhood › Building › Floor › Agent. While zoomed in, a
  breadcrumb shows where you are; each crumb is clickable; **Back** (or Escape) goes up one
  level, and from an agent back to where you came from.
- Go-to: typing "take me to / go to / fly to …" in Jarvis flies to a neighborhood,
  department, agent, the CEO tower, the Agent Factory, the idea board, Jaxon or the Second
  Brain, matched against the real snapshot. If nothing matches, Jarvis says so; it never
  guesses a place. Other questions still go to Jarvis as before.

## Consequences
The map changes only when the data does (a new department, company or venture takes the
next lot). Nothing here animates by itself.

# ADR-111: HUD style and edge telemetry

## Context
Steady asked for a HUD look: Orbitron / Oxanium style fonts, cyan / amber / green with
red only for failures, clipped corners, edge telemetry gauges and brightness tiers.

## Decision
- Fonts: Orbitron (titles) and Oxanium (labels, numbers), OFL 1.1, self-hosted from
  fontsource (CSP `font-src 'self'`), in a separate `hud.css`.
- Colours: cyan normal, amber attention, green good, red only for failures.
- Clipped corners on panels, the replay bar, the desks list and HUD stats.
- Edge telemetry: thin gauges on the left and right edges, each a real snapshot number:
  agents online, tasks OK today (red only when something failed today), AI budget used
  (amber once the cost guard holds work), and waiting on you. Phones show the bars only.
- Brightness tiers (`tier-1/2/3`) for primary, secondary and tertiary text.

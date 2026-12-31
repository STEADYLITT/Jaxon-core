# ADR-265: Jackson's browsers on the owner's own screens

Date: 2026-12-31. Status: proposed (branch only).

## Context

The owner wants four live browsers, two on each of two monitors, started by saying "go" to
Jarvis on the TV above them, with all three screens recorded for clips. The windows have to
show Jackson at work, on real sites, without ever putting a login or private page on camera.

## Decision

- **A helper on the computer that only calls out** (`services/helper`). It polls Jackson every
  second or two. Nothing on the computer listens for connections. It is linked with a one-use,
  15-minute, 128-bit code that becomes a 256-bit key; Jackson stores only hashes; one computer
  at a time; "Unlink it" ends it at once. The `/helper/*` routes are on the reviewed public list
  because that key is their credential. They read no business data and approve nothing.
- **Looking only.** The helper refuses, by its own rules, any press that reads like sending,
  posting, buying, changing or signing in, any form post, and typing anywhere but a search box.
  It uses the computer's Chrome (or Edge) with a fresh profile per window. Chrome's own
  notice that it is under software control is left as it is.
- **Covered first.** A script that runs before the page draws covers it. The cover lifts only on
  an https site on the safe on camera list with no password, card or code box in the page or in
  a frame. If one appears later the cover drops in the same tick and recording stops. It is
  built without innerHTML or style tags, so strict sites (CSP, Trusted Types) can't break it,
  and a page where it can't be drawn is left.
- **Two kinds of steps.** Saved steps cost nothing. With words for what to look at, Claude picks
  one step at a time (press, point, search, scroll or finish) from the page's visible words;
  the page is data in that prompt, the pick is checked again by the helper, and it can't open
  addresses. Limits: 25 steps a window, `JARVIS_DAILY_STEPS` (300) a day.
- **One budget.** Jarvis's own answers were in the audit log but not in the monthly AI limit.
  Both they and these steps now count toward it.
- **Recording is all or nothing**: OBS over its websocket, one for each screen. Browsers wait
  until recording runs. Names are hidden on Jarvis while the screens are recorded.
- **It doesn't wake up later.** "Go" needs the computer to be answering. A show ends after 4
  hours, or if the computer went quiet for 90 seconds, and never restarts by itself.
- The worker database role has no rights on either new table.

## Consequences

Private words that are plain text on a listed site will show; the list is the control for that,
so it starts empty. A canvas-drawn login box would not be detected. The packed helper isn't
code-signed, so Windows warns the first time it runs.

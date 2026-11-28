# ADR-073: A calm, JARVIS-style City with Jarvis built in

## Context
Steady: the City still looked cluttered. He asked for three things:
- **Cut visual noise.** Labels only for what's in focus or under the cursor, plus the CEO tower. Distant buildings fade, the background is calm, and detail appears on zoom or selection.
- **Make it feel like JARVIS.** Wireframe and glass, thin glowing edges, a clean HUD with arcs, rings and a sweep, soft bloom, faint dust, smooth camera moves. The "waiting on your yes" counter stays always visible.
- **Put Jarvis in the City.** The orb, a command bar and a voice button. Jackson answers in the panel while the camera flies to what he's talking about.

He reads and proposes only. Rule Zero, low-power mode on phones, walk mode and orbit all stay.

## Decision
- **Declutter.**
  - Every sign has an owner. It shows only for the focused or hovered building, the CEO tower (always), or when the camera is close (detail on zoom).
  - Hidden signs collapse but stay in the page, so the list view and tests still read them.
  - Street names show only up close. Road markings (lane dashes, crosswalks, empty-lot outlines) show only in walk mode.
  - The floating Wall St event text is gone; the ticker at the bottom carries the same real events.
  - There are half as many street lamps.
  - Fog starts nearer, so distant buildings fade.
  - The sky has a third of the stars, no chromatic aberration, and a deeper vignette.
- **The JARVIS look.**
  - See-through glass towers whose thin glowing edges carry the shape.
  - Soft bloom on bright edges only.
  - Faint drifting dust, off in low-power mode.
  - Slower, eased camera flights (2.3 s).
  - A HUD of thin corner arcs, a slow scanning sweep (off with reduced motion), small corner readouts and quiet thin stat readouts instead of boxes.
  - The **waiting on your yes** ring is always on screen, top right, and pulses amber when something waits. It comes from real rows (`hud.waiting_on_yes`), and clicking it flies to the CEO tower.
- **Jarvis panel:** a glowing orb, one bar, a mic button, Ask, Send and a voice toggle.
  - **Ask** calls `POST /jarvis/ask`, which is **read-only**. It answers from real rows and returns where to look:
    - "what's waiting on me" lists approvals, venture asks, proposed launches and interrupts, then flies to the CEO tower;
    - "how is revenue" gives the 30-day sales by company (or says none are recorded), then flies to Finance;
    - "show me \<company/department\>" gives that company's numbers, then flies to its building;
    - "run an opportunity scan" **proposes** the scan with a button. Starting it is Steady's click, and paid searches still wait in Approvals;
    - anything else is offered as **Send as a command**, the normal command path with planning, policy and approvals.

    Asking never creates a run, an approval or a spend (tested).
  - **Voice input** uses the browser's speech recognition and nothing is sent anywhere else.
  - **Spoken replies** use ElevenLabs only when Steady turns voice on. They need `ELEVENLABS_API_KEY` and `JARVIS_VOICE_ID`, are owner-only, capped at 320 characters, and audited with characters and estimated cost. Otherwise the reply says the voice is MOCK and names the keys.
- **Unchanged:** low-power mode on phones, walk-the-street, orbit, the list view, and client share links (no Jarvis or yes counter there).

## Consequences
- The City reads at a glance. Detail is one hover, click, zoom or question away, and every number shown is still a real row.
- Before and after screenshots are in `docs/city-shots/19-jarvis/`.

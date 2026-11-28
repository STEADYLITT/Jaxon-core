# ADR-066: Ventures in the City — proposals on the board, build sites that rise with the plan

## Context
Steady asked to see Jackson's ventures in the City: the proposals on the Opportunities board, and each new venture's build progress on its own building.

## Decision
- **Snapshot.** `ventures` lists Jackson's Launches (`proposed_by = jackson`) that are proposed, active or paused, up to 6, oldest first. Each entry gives its real `launch_steps` counts (done / failed / skipped / waiting), the first thing it waits on from Steady, and the next step. Finished, rejected or stopped ventures leave the street. The client share snapshot never includes ventures or ideas.
- **Board.** Under OPPORTUNITIES, a VENTURES section shows each venture as "OK?" while it waits for approval, or as "done/total" steps, flagged "needs you" when one step is waiting on Steady.
- **Build sites.** Each venture gets its own lot: the empty lots after the Agent Factory's (`ventureLots`); the empty-lot outlines skip them.
  - A proposed venture is a blue hologram of the finished building inside its scaffold.
  - An approved one rises with its plan: height = finished steps ÷ all steps, with at least a ground floor.
  - A crane turns while work is underway. An amber beacon pulses while it waits on Steady.
  - Its label shows a progress bar, the step count, and the exact ask.
  - Clicking a site flies the camera across the street to it, looking in from outside the grid.
- Motion is scenery only. Every number is a count of real rows (Rule Zero).

## Consequences
- Steady can see at a glance what Jackson proposed, what is being built, and what is waiting on him.
- Only 6 ventures show at once on the street; the console lists them all.

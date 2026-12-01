# ADR-118: Meetings (City V3, part 7)

## Context
City V3 part 7: show when agents are working together.

## Decision
The snapshot's `meetings` lists runs that two or more department agents really worked on
in the last 15 minutes (each logged an event on that run). Jaxon's own planner and router
take part in every command, so they don't count. Up to four, newest first.

In the City each meeting is a table just outside the plaza ring: the attendees sit round
it in their real status colours, a line runs from each attendee's own floor to the table,
and a tag shows MEETING, the run's objective and who is there. Clicking a table traces the
run back to its command. When no one has touched the run for 15 minutes, the table is gone.
Nothing is staged: no events, no meeting. Hidden in replays and client share views.

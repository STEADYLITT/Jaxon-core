# ADR-113: Building cutaway (City V3, part 2)

## Context
City V3 part 2: zooming into a building should show what is inside without leaving the
street: floors, desks and who is working.

## Decision
When a building is focused, its tower is replaced by a cutaway:
- the shell becomes glass (thin edges, almost transparent);
- every floor is an open slab at its real height;
- one desk per real agent on that floor, lit in the agent's real status colour (the same
  colours as the windows); an agent that is working has a lit figure at its desk;
- a tag beside each floor: its name and a summary from the snapshot ("8 agents · 2
  working · 1 waiting on you", or "all quiet");
- clicking a floor goes inside it (the existing floor view with robots and monitors).
The facade windows of the opened building are hidden so nothing floats in the air. Leaving
the building (Back, or anywhere else) puts the tower back.

## Consequences
The cutaway moves only when a status changes. It costs one small group of meshes for the
one building being looked at.
